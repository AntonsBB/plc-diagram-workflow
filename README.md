# PLC diagram workflow

A small, dependency-free workflow for turning a reviewable PLC sequence spec
into:

- Graphviz DOT source;
- readable SVG and PDF sequence diagrams when Graphviz is installed; and
- a CSV tag handoff for the matching QElectroTech single-line project.

The aim is not to replace electrical CAD. It keeps control-sequence changes
diffable in Git while QElectroTech remains the source of truth for protection,
cable sizing, terminal numbering, conductor data, and issued drawings.

## Quick start

Python 3.10+ is the only requirement for DOT and CSV generation. Install
[Graphviz](https://graphviz.org/download/) to render SVG/PDF.

```sh
python src/plc_sequence.py --input example/sequence.json --out-dir output --render
python -m unittest discover -s tests -v
```

The example produces:

- `output/plc-sequence.dot`
- `output/plc-sequence.svg`
- `output/plc-sequence.pdf`
- `output/plc-tags.csv`

The repository includes the generated DOT and CSV so the workflow can be
reviewed without installing anything. CI installs Graphviz and verifies that
the same input also renders valid SVG/PDF output.

## Input contract

The JSON spec contains one initial step, additional action/fault steps,
condition-labelled transitions, and an optional I/O tag list. IDs are validated
before any output is written; duplicate steps, unknown transition targets,
empty conditions, and duplicate tags fail closed.

See [`example/sequence.json`](example/sequence.json) for a complete example.

## QElectroTech handoff

1. Create one multi-folio `.qet` project for the installation.
2. Import or reconcile `output/plc-tags.csv` with the I/O and terminal schedule.
3. Draw the single-line conductors with device, terminal, cable, and protection
   data in QElectroTech.
4. Add the Git revision shown in the generated sequence diagram to the drawing
   revision block.
5. Review the `.qet`, JSON spec, DOT source, and tag CSV together before issue.

## Safety boundary

This repository creates documentation, not executable PLC logic or an
electrical design. It deliberately does **not** calculate protection settings,
cable sizes, terminal assignments, safety interlocks, or wiring. A qualified
engineer must review the issued drawings and the implemented control program.

## Context

Built as a runnable follow-up to the Stacker News question
[“Best script/tool for PLC sequence & single-line diagrams?”](https://stacker.news/items/1530073).

## License

MIT. See [`LICENSE`](LICENSE).
