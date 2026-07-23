#!/usr/bin/env python3
"""Generate reviewable PLC sequence diagrams and a QElectroTech tag handoff."""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


ID_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]{0,63}$")
VALID_KINDS = {"initial", "action", "fault"}
TAG_FIELDS = ("tag", "description", "io_type", "fail_safe", "notes")


class DiagramError(ValueError):
    """Raised when the input cannot produce an unambiguous diagram."""


def _required_text(value: Any, path: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DiagramError(f"{path} must be a non-empty string")
    return value.strip()


def load_and_validate(path: Path) -> dict[str, Any]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise DiagramError(f"input file not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise DiagramError(f"invalid JSON at line {exc.lineno}, column {exc.colno}") from exc

    if not isinstance(raw, dict):
        raise DiagramError("document root must be an object")

    title = _required_text(raw.get("title"), "title")
    revision = _required_text(raw.get("revision"), "revision")
    steps = raw.get("steps")
    transitions = raw.get("transitions")
    tags = raw.get("tags", [])

    if not isinstance(steps, list) or not steps:
        raise DiagramError("steps must be a non-empty array")
    if not isinstance(transitions, list) or not transitions:
        raise DiagramError("transitions must be a non-empty array")
    if not isinstance(tags, list):
        raise DiagramError("tags must be an array")

    clean_steps: list[dict[str, str]] = []
    step_ids: set[str] = set()
    initial_count = 0
    for index, step in enumerate(steps):
        if not isinstance(step, dict):
            raise DiagramError(f"steps[{index}] must be an object")
        step_id = _required_text(step.get("id"), f"steps[{index}].id")
        if not ID_PATTERN.fullmatch(step_id):
            raise DiagramError(f"steps[{index}].id has an invalid identifier: {step_id!r}")
        if step_id in step_ids:
            raise DiagramError(f"duplicate step id: {step_id}")
        kind = _required_text(step.get("kind"), f"steps[{index}].kind")
        if kind not in VALID_KINDS:
            raise DiagramError(f"steps[{index}].kind must be one of {sorted(VALID_KINDS)}")
        initial_count += kind == "initial"
        step_ids.add(step_id)
        clean_steps.append(
            {"id": step_id, "label": _required_text(step.get("label"), f"steps[{index}].label"), "kind": kind}
        )

    if initial_count != 1:
        raise DiagramError(f"exactly one initial step is required; found {initial_count}")

    clean_transitions: list[dict[str, str]] = []
    for index, transition in enumerate(transitions):
        if not isinstance(transition, dict):
            raise DiagramError(f"transitions[{index}] must be an object")
        source = _required_text(transition.get("from"), f"transitions[{index}].from")
        target = _required_text(transition.get("to"), f"transitions[{index}].to")
        condition = _required_text(transition.get("condition"), f"transitions[{index}].condition")
        if source not in step_ids:
            raise DiagramError(f"transitions[{index}] references unknown source: {source}")
        if target not in step_ids:
            raise DiagramError(f"transitions[{index}] references unknown target: {target}")
        clean_transitions.append({"from": source, "to": target, "condition": condition})

    clean_tags: list[dict[str, str]] = []
    tag_ids: set[str] = set()
    for index, tag in enumerate(tags):
        if not isinstance(tag, dict):
            raise DiagramError(f"tags[{index}] must be an object")
        clean_tag = {field: _required_text(tag.get(field), f"tags[{index}].{field}") for field in TAG_FIELDS}
        if clean_tag["tag"] in tag_ids:
            raise DiagramError(f"duplicate tag: {clean_tag['tag']}")
        tag_ids.add(clean_tag["tag"])
        clean_tags.append(clean_tag)

    return {
        "title": title,
        "revision": revision,
        "steps": clean_steps,
        "transitions": clean_transitions,
        "tags": clean_tags,
    }


def dot_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\r", "").replace("\n", "\\n")


def build_dot(spec: dict[str, Any], commit: str) -> str:
    lines = [
        "digraph PLC {",
        '  graph [rankdir="LR", bgcolor="#07111f", pad="0.35", nodesep="0.65", ranksep="0.9"];',
        '  node [shape="box", style="rounded,filled", fontname="Arial", fontsize="12", color="#5b8cff", fontcolor="#edf6ff", fillcolor="#101d33", margin="0.18,0.11"];',
        '  edge [fontname="Arial", fontsize="10", color="#79d9ff", fontcolor="#c6e9ff", arrowsize="0.75"];',
        f'  label="{dot_escape(spec["title"])}  ·  Rev {dot_escape(spec["revision"])}  ·  {dot_escape(commit)}";',
        '  labelloc="t";',
        '  fontname="Arial";',
        '  fontcolor="#edf6ff";',
        '  fontsize="16";',
    ]

    styles = {
        "initial": 'shape="doublecircle", fillcolor="#132942", color="#39c7ff"',
        "action": 'shape="box", fillcolor="#101d33", color="#5b8cff"',
        "fault": 'shape="octagon", fillcolor="#311a2b", color="#ff5c9a"',
    }
    for step in spec["steps"]:
        label = dot_escape(f'{step["id"]}\n{step["label"]}')
        lines.append(f'  "{step["id"]}" [label="{label}", {styles[step["kind"]]}];')

    for transition in spec["transitions"]:
        condition = dot_escape(transition["condition"])
        lines.append(f'  "{transition["from"]}" -> "{transition["to"]}" [label="{condition}"];')

    lines.extend(
        [
            '  safety [shape="note", label="DOCUMENTATION ONLY\\nVerify wiring, protection and safety logic", fillcolor="#1d2430", color="#8a9bb8", fontcolor="#d7e2f2"];',
            '  safety -> "idle" [style="dashed", arrowhead="none", color="#63728a"];',
            "}",
            "",
        ]
    )
    return "\n".join(lines)


def write_tag_csv(path: Path, tags: list[dict[str, str]]) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=TAG_FIELDS)
        writer.writeheader()
        writer.writerows(tags)


def git_revision() -> str:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        )
        return f"git {result.stdout.strip()}"
    except (OSError, subprocess.CalledProcessError):
        return "git uncommitted"


def render(dot_path: Path) -> list[Path]:
    dot = shutil.which("dot")
    if not dot:
        raise DiagramError("Graphviz 'dot' is not installed; omit --render or install Graphviz")
    outputs = []
    for extension in ("svg", "pdf"):
        target = dot_path.with_suffix(f".{extension}")
        subprocess.run([dot, f"-T{extension}", str(dot_path), "-o", str(target)], check=True)
        outputs.append(target)
    return outputs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="JSON sequence specification")
    parser.add_argument("--out-dir", type=Path, default=Path("output"), help="output directory")
    parser.add_argument("--render", action="store_true", help="render SVG and PDF with Graphviz")
    args = parser.parse_args(argv)

    try:
        spec = load_and_validate(args.input)
        args.out_dir.mkdir(parents=True, exist_ok=True)
        dot_path = args.out_dir / "plc-sequence.dot"
        csv_path = args.out_dir / "plc-tags.csv"
        dot_path.write_text(build_dot(spec, git_revision()), encoding="utf-8")
        write_tag_csv(csv_path, spec["tags"])
        outputs = [dot_path, csv_path]
        if args.render:
            outputs.extend(render(dot_path))
        print(json.dumps({"status": "ok", "outputs": [str(path) for path in outputs]}, indent=2))
        return 0
    except (DiagramError, subprocess.CalledProcessError) as exc:
        print(json.dumps({"status": "error", "message": str(exc)}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
