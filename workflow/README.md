# Workflow Studio engagement template (prototype)

Files here are in Workflow Studio's own definition format (`src/lib/workflow-contract.ts`, read only). They pass its
zod contract with nothing dropped, and Workflow Studio branch `di-template-1217` (WS-251) bundles copies of them as three
built-in templates under "Decision Intelligence engagement (three linked workflows)", tested there in
`tests/decision-intelligence-templates.test.ts`. After rebuilding, copy the three files to Workflow Studio's
`src/lib/decision-intelligence/` unchanged and keep the titles (the adapter finds each gate by the title prefix).
Nothing has been loaded into a live workspace. Rebuild with `python -I build_definitions.py` (it also writes
`evidence-vocabulary.json` usage into each definition; the vocabulary itself is built by `../ontology/build_ontology.py`).

## Why three workflows

A Workflow Studio definition holds 2 to 8 steps and ends in one review. The eight engagement stages with three
approval gates therefore run as three linked workflows, one per gate (`engagement-template.json` maps every stage to
its workflow and step):

| Workflow | Steps | Gate |
|---|---|---|
| `definitions/1-intake-evidence-analysis-plan.json` | Stage 1 brief; Stage 2 evidence extraction; Stage 2 source inventory and conflicts; Stage 3 problem structure and analysis plan | Gate 1: analysis plan approval |
| `definitions/2-analysis-and-storyline.json` | Stage 4 classify findings and calculations; Stage 4 assumptions and open questions; Stage 5 options and recommendation; Stage 5 storyline | Gate 2: storyline approval, with each claim decision |
| `definitions/3-deliverables-release-handoff.json` | Stage 6 release scope; Stage 6 generate the deliverable pack; Stage 7 quality review; Stage 8 execution handoff | Gate 3: final release, first approval plus a named second approval by the risk and compliance reviewer |

All three: risk tier high, `reviewerPolicy: named`, exceptions held, common rules (business meaning only, no personal
data, the model never produces figures). Workflow Studio itself enforces that the starter and the first reviewer
cannot give the second approval; the generator checks the same separation again (SOD-01 to SOD-03).

## Evidence extraction configuration (Stage 2)

The `extract_schema` step "Stage 2: evidence extraction (claim proposals)" uses the field specs Workflow Studio's
Extract to schema step expects (`extraction.fields[]` of `{id, conceptId, required, hint}`, at most 20, threshold
0.9). The concepts come from the evidence ontology's Workflow Studio vocabulary:

| Register field | How it is captured |
|---|---|
| Claim | `claim_statement` ("Key finding"): the document's own stated finding, quoted; plus one measure field per engagement figure (FTE, use cases, domains, spend, claims, models), so each number is its own grounded value |
| Claim type | `claim_type` ("Figure type", an identifier with the six allowed values), filled only when the document labels it (for example a planning-assumptions paper) |
| Source | `source_reference`, `source_version`, `source_effective_date` (required): the document's own reference, version and date |
| Location or quote | Not asked of the model: Workflow Studio grounds every proposal's quote in the document text and records the located line, page or box, and refuses a value it cannot find in its quote |
| Confidence | Not asked of the model either: Workflow Studio computes it from match quality, value-in-quote, normalization, repetition and the model's certainty, and routes anything below 0.9 to the reviewer |

One value per field per document is Workflow Studio's rule, which is why the measures are separate fields. With
19 fields and at most 5 documents per run, a run stays under the 200-value limit; larger evidence sets run in
batches (the example uses two runs).

## How extracted and approved claims become the generator's input

1. Gate 1 accepts the extraction runs with a reviewer separate from the preparer. The reviewer confirms, corrects
   or marks each routed value; the corrected value is kept (`finalNormalizedValue`).
2. The adapter (`../generator/rjl_di/ws_adapter.py`) turns each mapped value into a claim with the grounded quote as
   its excerpt, Workflow Studio's location, the document's stated version, and status `validated`. Key findings
   arrive as `draft` claims for classification. Values that disagree across documents become conflicts.
3. Workflow 2 classifies findings, builds calculations, assumptions and recommendations; Gate 2 approves the
   storyline and records each claim decision. Only validated extracted claims can be approved.
4. Stage 6 ("generate the deliverable pack", a `template_fill` step holding the approved generator run sheet) runs
   `python -I generator/rjl-di.py build` with the run evidence exports and the approved register. The pack is
   stamped DRAFT until Gate 3 and the second approval are recorded; then it is rebuilt with workflow 3's export.

## Wiring

Today: export path. Each run's evidence export (Workflow Studio's signed `rjl-workflow-evidence` JSON) is downloaded
and passed to the generator on RJL's approved machine; the outputs and their SHA-256 are attached to the Stage 6
run as case documents. Later (backlog): a server step kind in Workflow Studio that calls the generator directly and
attaches the outputs, which needs a change to Workflow Studio and is not part of this prototype.
