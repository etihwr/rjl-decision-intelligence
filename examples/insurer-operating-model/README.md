# Example engagement: insurer data and AI operating model

EXAMPLE MATERIAL. An invented mid-sized property and casualty insurer, Corvane Mutual Insurance. Every figure is an
example figure; nothing here is a client result.

## What is here

| Path | What it is | Made by |
|---|---|---|
| `engagement-brief.md` | Brief, scope, roles, issue tree, hypotheses, source list | written |
| `sources/S01..S09` | Nine example source documents, each starting "EXAMPLE MATERIAL" | written |
| `ws-export/run-1..4.json` | Workflow Studio run evidence exports in Workflow Studio's export shape: two evidence extraction runs (workflow 1, Gate 1), the storyline approval (workflow 2, Gate 2) and the final release with its named second approval (workflow 3, Gate 3). Unsigned and marked "example": the proposals are example entries, no model was called | `ws-export/make_example_exports.py` |
| `engagement-overlay.json` | The approved register the consultant builds in workflow 2: classified claims, calculations, assumptions, hypotheses, recommendations, claim decisions at the storyline gate, conflicts, risks, open questions and the 14-slide storyline | `make_overlay.py` |
| `out/insurer-operating-model-spec.json` | The generator spec the adapter produced (125 claims: 113 approved, 10 draft, 1 challenged, 1 rejected; 2 resolved conflicts; 5 gate approvals) | generator |
| `out/insurer-operating-model.pptx` | 14-slide executive deck on the RJL master layouts, native charts, sources and estimate labels on every slide | generator |
| `out/insurer-operating-model-evidence.xlsx` | Evidence workbook, 11 tabs, 295 live formulas, recalculated with 0 errors | generator |
| `out/check-report.txt` | Checker result: 0 failures, 0 warnings | generator |

## How extracted and approved claims became the generator's input

- Run 1 extracted from S02 to S06 and run 2 from S01, S07, S08, S09. Workflow Studio grounded each value in its quote
  and line. The partner (separate from the preparer) reviewed and accepted both runs: confirmed 81 distributed FTE
  (routed because it appears twice), and corrected four values written as "$31.4M" style text that could not be
  normalized (31.4, 10.2, 3.8 and 1,240).
- The adapter mapped 15 of those values to facts F01 to F26 with status validated, kept their quotes as excerpts and
  their lines as locations, read each document's version and date from the extraction, and raised conflict K01: S02
  says 81 distributed data FTE (contractors included) and S05 says 74 (employees only). The overlay records the
  resolution. Key findings arrived as draft claims E01 to E09 and stay out of the deck.
- At Gate 2 the partner approved the storyline; the claim decisions are recorded per claim (quality reviewer for facts and analyses, partner for assumptions, hypotheses and recommendations). Examples of
  claims that did not pass: F40 (head of claims' leakage estimate) rejected in favour of the audit figure (K02); N51
  challenged; N50 left draft. None of them can reach a slide.
- Gate 3: quality reviewer first approval, then the risk and compliance reviewer's named second approval. Without
  run 4 the same build renders every page with a DRAFT stamp.

## Rebuild

From the repository root:

```bash
python -I examples/insurer-operating-model/ws-export/make_example_exports.py
python -I examples/insurer-operating-model/make_overlay.py
EX=examples/insurer-operating-model
python -I generator/rjl-di.py build --export $EX/ws-export/run-*.json --overlay $EX/engagement-overlay.json \
    --base $EX --out $EX/out --name insurer-operating-model --allow-unsigned
```

The example exports are unsigned (`"integrity": null`), so the build needs `--allow-unsigned` and records each run as
`unsigned` in the spec's `engagement.export_signatures`. After a deliberate rebuild, review the pack and then refresh
the structure goldens with `python -I generator/tests/golden.py --write`.
