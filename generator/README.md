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
   calculations recomputed, no fact resting on an assumption, every rendered claim approved (with its whole
   calculation chain), every number on a slide tied to a claim, units ($M never shown as a percentage, one unit per
   chart), waterfalls reconcile, conflicts resolved or shown, separation of duties, example labelling.
3. **Render** (`rjl_di/pptx_render.py`, `rjl_di/xlsx_render.py`): only if the check has no failures. Deck on the RJL
   layouts with titles in title placeholders, editable native charts, sources and estimate labels on every slide,
   speaker notes listing every claim, its source, location and reviewer; DRAFT stamp until the final release is
   approved. Workbook with live formulas for every calculation and a slide trace back to the register.

## Commands

Run from this folder with Python 3.13 (the tested version) and the dependencies installed: `requirements.txt` holds the
direct pins; `requirements.lock` holds every package with its SHA-256 hashes for Python 3.13 on Linux, and CI installs
it with `pip install --require-hashes -r requirements.lock`. After changing a pin in `requirements.txt`, regenerate the
lock with pip-tools (`pip-compile --generate-hashes --allow-unsafe --strip-extras --no-emit-index-url
--output-file requirements.lock requirements.txt`) and keep its two header lines. `rjl-di.py` lets the package run
under `python -I` (isolated mode).

```bash
python -I rjl-di.py build --export RUN1.json RUN2.json ... --overlay engagement-overlay.json \
    --base <engagement folder> --out <output folder> --name <name> [--trusted-keys KEYS.json] [--allow-unsigned]
python -I rjl-di.py check SPEC.json --base <engagement folder>
python -I rjl-di.py render SPEC.json --out <folder> --base <engagement folder>
python -I rjl-di.py recheck SPEC.json          # public https sources only
python -I rjl-di.py template RJL-Master-Deck-v7.3.pptx rjl_di/templates/rjl-di-template.pptx
```

## Export signatures

Workflow Studio signs each run evidence export (`src/lib/evidence-signing.ts`): the export without its `integrity`
block is written as canonical JSON (keys sorted, no spaces), hashed with SHA-256, and the line
`rjl-workflow-evidence@1\n<signedAt>\n<sha256>` is signed with Ed25519. The key id is the first 16 hex characters of
the SHA-256 of the raw public key, and the public key is published at `/workflow/api/evidence-key`.

With `--trusted-keys KEYS.json`, the adapter (`ws_adapter.verify_export`) recomputes the digest, checks that the key
id is in the trusted set and that the export carries that key, and verifies the signature with the trusted key, not
the one embedded in the file. `KEYS.json` holds public keys only, in any of these shapes: the evidence-key endpoint's
response (`{"keyId", "publicKey"}`), `{"keys": [{"key_id", "public_key"}]}` (the Context Engine's
`workflow_evidence_keys` entries as JSON), or a list of such entries; an entry whose key id does not match its public key
is refused.

| Export | `--trusted-keys` given | Result |
|---|---|---|
| Signed, verifies | yes | accepted; spec records `verified` and the key id |
| Signed, content changed, untrusted key or bad signature | yes | always refused, even with `--allow-unsigned` |
| Signed | no | refused; with `--allow-unsigned` accepted as `not_verified` |
| Unsigned (`"integrity": null`) | either | refused; with `--allow-unsigned` accepted as `unsigned` |

Each run's status is in the spec's `engagement.export_signatures` and in the command's notes. `--allow-unsigned` is
example mode: the example exports in `examples/` are unsigned. A valid signature shows the export is unchanged since
Workflow Studio exported it; it does not show the recorded work was correct. Verification uses the `cryptography`
package, imported only when a signed export is verified (Pyodide also ships a build of it).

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

134 tests: checks (50: at least one negative test for each of the 30 rule ids, NUM-02 exemptions, and a meta-test that
fails if a rule id in `checks.py` has no negative test), security (30), Workflow Studio export signatures (19), rendering
and traceability (11), golden-file structure (9), Workflow Studio adapter (9), workflow definitions and ontology
structure (6).

Golden files: `tests/golden/` holds JSON structure summaries of the approved example pack (slide layouts, titles,
placeholders, shapes, chart types and series, tables; tab names, ranges, headers and every formula with its cell).
`python -I tests/golden.py --check` renders the example and compares; after a deliberate, reviewed change to the
example pack, `python -I tests/golden.py --write` rewrites them from `examples/insurer-operating-model/out/`.
