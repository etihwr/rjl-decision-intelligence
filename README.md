# RJL Decision Intelligence

[![tests](https://github.com/etihwr/rjl-decision-intelligence/actions/workflows/tests.yml/badge.svg)](https://github.com/etihwr/rjl-decision-intelligence/actions/workflows/tests.yml)
[![licence: Apache 2.0](https://img.shields.io/badge/licence-Apache%202.0-blue.svg)](LICENSE)

An open-source generator that turns approved evidence into an executive deck and an evidence workbook.

![The example engagement's 14-slide deck, each slide traced to its claims, workbook rows and quotes](docs/deck-view.png)

*The example engagement's deck as shown at [rjlsol.com/decision-intelligence](https://rjlsol.com/decision-intelligence).*

An engagement starts from a brief, an issue tree and a small set of hypotheses. Evidence is extracted from the source
documents, each figure grounded in its quote and confirmed by a reviewer. Findings are classified (fact, analysis,
assumption, hypothesis, recommendation, unknown), calculations are recomputed, and assumptions carry an owner and a
test. Only then does the generator turn the approved register into an executive deck and an evidence workbook in which
every number on a slide traces to a workbook row and a source.

It runs on RJL Studio (Workflow Studio for the stages and approval gates, Ontology Studio for the evidence
vocabulary), and the generator also runs on its own from the command line on the example below.

**Version 0.1.** The example engagement is an invented insurer, Corvane Mutual Insurance, with example
documents and example figures; nothing here is a client result. Workflow Studio exports in the example are unsigned
example exports. See `backlog.md` for what is done and what remains.

**How it was built:** with AI coding assistance, under fixed rules: a 31-rule checker that the renderers cannot
bypass, approved claims only, a named second approval before a final release, and tests for each rule. The tests and
the evidence rules are the point.

## How it works

```mermaid
flowchart LR
  A[Brief and hypotheses] --> C[Evidence register]
  B[Source documents] --> C
  C --> D{31-rule checker}
  D -->|every check passes| E[Renderers]
  E --> F[Executive deck and evidence workbook]
```

Only claims a person has approved reach the deck, and the renderers refuse to run if any check fails.

## Try it

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r generator/requirements.txt
python -m pytest generator/tests
python -I generator/rjl-di.py build --export examples/insurer-operating-model/ws-export/run-*.json \
  --overlay examples/insurer-operating-model/engagement-overlay.json \
  --base examples/insurer-operating-model --out out --allow-unsigned
```

For the exact versions CI tests, with every package checked against its SHA-256 hash, install with
`pip install --require-hashes -r generator/requirements.lock` instead (Python 3.13 on Linux).

`--allow-unsigned` is needed only because the example exports are unsigned. Real Workflow Studio exports are signed
with Ed25519; pass `--trusted-keys KEYS.json` instead and the adapter verifies each export's signature and key id
(see `generator/README.md`).

The finished example pack (deck, PDF, workbook and check report) is in `examples/insurer-operating-model/out/`.

## Licence

Apache License 2.0 (`LICENSE`), copyright 2026 RJL Solutions LLC. Parts of the generator are adapted from an
MIT-licensed open-source deck generator; its licence and what was reused are in `generator/LICENSES/` and
`generator/NOTICE.md`.

## How a consultant uses it

1. **Set up the engagement as a Workflow Studio workspace.** Load the three definitions in `workflow/definitions/`
   (intake and evidence, analysis and storyline, deliverables and release). Name the reviewers: engagement partner
   for Gates 1 and 2, quality reviewer and risk and compliance reviewer for Gate 3.
2. **Bring in sources.** Client documents go into the engagement's Context Engine collection, or are attached as case
   documents to the workflow 1 run (Workflow Studio's library takes up to 5 documents per run). Each source gets a
   register entry with origin, version, effective date and permitted use.
3. **Import the evidence ontology into Ontology Studio** (`ontology/evidence-ontology.knowledge.json`), review the
   proposals and release it. The spec records which release it was checked against.
4. **Extract evidence.** Workflow 1's "Extract to schema" step proposes claims; Workflow Studio grounds each value in
   its quote and locates it; the reviewer confirms or corrects anything routed. Gate 1 approves the analysis plan.
5. **Build the storyline** in workflow 2: classify findings (fact, analysis, assumption, hypothesis, recommendation,
   unknown), add calculations and assumptions with owners and tests, and get Gate 2 approval of the storyline and
   each claim decision.
6. **Generate the deliverable pack** from workflow 3's step, or from the command line:
   `python -I generator/rjl-di.py build --export <run exports> --overlay <approved register> --base <engagement folder> --out <folder>`.
   The generator refuses to render if any check fails, renders approved claims only and stamps DRAFT until Gate 3 and
   the named second approval are recorded. Attach the outputs and their SHA-256 to the run.

## What is reusable and what is example

| Reusable | Example only |
|---|---|
| `generator/` (adapter, checker, renderers, RJL template, tests) | `examples/insurer-operating-model/` (brief, nine example sources, Workflow Studio exports with example reviewer entries, approved register overlay, generated pack) |
| `ontology/` evidence ontology draft | The 14 engagement measures in `workflow/evidence-vocabulary.json` are specific to the insurer example |
| `workflow/` engagement template and evidence extraction configuration | |

## Folders

- `generator/`: Python generator. See `generator/README.md` and `generator/NOTICE.md` (MIT attribution).
- `ontology/`: evidence ontology in Ontology Studio import formats; every term a proposal.
- `workflow/`: Workflow Studio definitions, engagement template, evidence extraction configuration and wiring.
- `examples/insurer-operating-model/`: one complete example engagement and its generated pack.
- `shots/`: three slides at scale 1.
- `docs/`: the screenshot on this page.
- `backlog.md`: what is done, what remains and acceptance criteria.
