import json
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from plc_sequence import DiagramError, build_dot, load_and_validate, main  # noqa: E402


def valid_spec() -> dict:
    return {
        "title": "Test sequence",
        "revision": "A",
        "steps": [
            {"id": "idle", "label": "Idle", "kind": "initial"},
            {"id": "run", "label": "Run", "kind": "action"},
            {"id": "fault", "label": "Fault", "kind": "fault"},
        ],
        "transitions": [
            {"from": "idle", "to": "run", "condition": "start"},
            {"from": "run", "to": "fault", "condition": "trip"},
            {"from": "fault", "to": "idle", "condition": "reset"},
        ],
        "tags": [
            {
                "tag": "START",
                "description": "Start request",
                "io_type": "DI",
                "fail_safe": "OFF",
                "notes": "Review in E-CAE",
            }
        ],
    }


class DiagramTests(unittest.TestCase):
    def load(self, spec: dict) -> dict:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sequence.json"
            path.write_text(json.dumps(spec), encoding="utf-8")
            return load_and_validate(path)

    def test_valid_spec_generates_safe_dot(self) -> None:
        dot = build_dot(self.load(valid_spec()), "git test")
        self.assertIn('"idle" -> "run" [label="start"]', dot)
        self.assertIn('label="idle\\nIdle"', dot)
        self.assertIn("DOCUMENTATION ONLY", dot)
        self.assertIn("git test", dot)

    def test_duplicate_step_fails(self) -> None:
        spec = valid_spec()
        spec["steps"].append({"id": "run", "label": "Duplicate", "kind": "action"})
        with self.assertRaisesRegex(DiagramError, "duplicate step id"):
            self.load(spec)

    def test_unknown_transition_target_fails(self) -> None:
        spec = valid_spec()
        spec["transitions"][0]["to"] = "missing"
        with self.assertRaisesRegex(DiagramError, "unknown target"):
            self.load(spec)

    def test_empty_condition_fails(self) -> None:
        spec = valid_spec()
        spec["transitions"][0]["condition"] = " "
        with self.assertRaisesRegex(DiagramError, "must be a non-empty string"):
            self.load(spec)

    def test_requires_exactly_one_initial_step(self) -> None:
        spec = valid_spec()
        spec["steps"][1]["kind"] = "initial"
        with self.assertRaisesRegex(DiagramError, "exactly one initial step"):
            self.load(spec)

    def test_cli_writes_dot_and_csv_without_graphviz(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "sequence.json"
            output = root / "output"
            source.write_text(json.dumps(valid_spec()), encoding="utf-8")
            self.assertEqual(main(["--input", str(source), "--out-dir", str(output)]), 0)
            self.assertTrue((output / "plc-sequence.dot").is_file())
            self.assertIn("START", (output / "plc-tags.csv").read_text(encoding="utf-8-sig"))


if __name__ == "__main__":
    unittest.main()
