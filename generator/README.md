# RJL Decision Intelligence generator (prototype)

Turns an approved evidence register into an executive deck on the RJL master deck and an evidence workbook. It is
an accelerator that sits behind Workflow Studio's "Generate the deliverable pack" step; it is not a
separate application and has no user interface, network access or model calls.

Attribution: parts of this code are adapted from an MIT-licensed open-source deck generator. See
`LICENSES/upstream-deck-generator-MIT.txt` and `NOTICE.md` for what was reused, modified, replaced or excluded.

## What it does

1. **Adapt** (`rjl_di/ws_adapter.py`): reads Workflow Studio run evidence exports (the extraction step's grounded
   values with quotes, locations, confidence and reviewer actions, plus each run's review and named second approval)
   and the engagement's approved register overlay, and writes the deliverable spec.
2. **Check** (`rjl_di/checks.py`): schema, source hashes and versions, verbatim excerpts, values inside excerpts,
   calculations recomputed, no fact resting on an assumption, every rendered claim approved (with its whole calculation
   chain), every number on a slide tied to a claim, waterfalls reconcile, conflicts resolved or shown, separation of
   duties, example labelling.
3. **Render** (`rjl_di/pptx_render.py`, `rjl_di/xlsx_render.py`): only if the check has no failures. Deck on the RJL
   layouts with titles in title placeholders, editable native charts, sources and estimate labels on every slide,
   speaker notes listing every claim, its source, location and reviewer; DRAFT stamp until the final release is
   approved. Workbook with live formulas for every calculation and a slide trace back to the register.

## Commands

Run from this folder with Python 3.13 (the tested version) and `requirements.txt` installed. `rjl-di.py` lets the package run
under `python -I` (isolated mode).

```bash
python -I rjl-di.py build --export RUN1.json RUN2.json ... --overlay engagement-overlay.json \
    --base <engagement folder> --out <output folder> --name <name> [--allow-unsigned]
python -I rjl-di.py check SPEC.json --base <engagement folder>
python -I rjl-di.py render SPEC.json --out <folder> --base <engagement folder>
python -I rjl-di.py recheck SPEC.json          # public https sources only
python -I rjl-di.py template RJL-Master-Deck-v7.3.pptx rjl_di/templates/rjl-di-template.pptx
```

`--allow-unsigned` accepts exports without Workflow Studio's Ed25519 signature; use it only for example material.

## Security fixes (each tested in `tests/test_security.py`)

- Text cells that start with `=`, `+`, `-`, `@`, a tab or a carriage return are stored as strings with the quote
  prefix; only calcs that pass the arithmetic evaluator become formulas.
- The renderers refuse a spec that fails the checker (`RenderRefused`), and the deck renderer refuses any claim that
  is not approved even if called directly.
- Source re-checks open only `https` on public hosts: no `file://`, local paths, `http`, localhost, private,
  loopback or link-local addresses, also after DNS resolution and on every redirect.

## Tests

```bash
TMPDIR=/dev/shm/di-tmp python -I -m pytest tests -p no:cacheprovider
```

71 tests: security (30), checks (15), rendering and traceability (11), Workflow Studio adapter (9), workflow
definitions and ontology structure (6).
