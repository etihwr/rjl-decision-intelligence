# Notice: third-party code in the RJL Decision Intelligence generator

The generator adapts parts of an MIT-licensed open-source deck generator (copyright 2026 Brian Lee). The full
licence text and copyright line are in `LICENSES/upstream-deck-generator-MIT.txt` and must stay with any copy of this code.
Reference checkout used: upstream commit 2b393bc. Nothing was sent upstream.

| Upstream file | What RJL did | Where it lives here |
|---|---|---|
| `renderer/measure.py` | Modified: kept the measured word wrap and fit search; added Carlito and Caladea as metric-compatible stand-ins for Calibri and Cambria | `rjl_di/measure.py` |
| `tools/spec/check.py` | Modified: rule ideas kept (value in its excerpt, calcs recompute, numbers in titles tied to data, number words) and rewritten as an importable library with typed results; the evidence register rules (claim types, statuses, approvals, conflicts, source hashes and versions, assumptions never becoming facts, separation of duties, example labelling, waterfall reconciliation) are new | `rjl_di/checks.py` |
| `tools/spec/check.py` `_eval` and `renderer/pptx_render.py` `_safe_eval` | Modified: arithmetic only (+ - * / and parentheses over claim ids), AST-checked | `rjl_di/core.py` `safe_eval` |
| `renderer/xlsx_render.py` | Modified: the idea of live formulas for calculated claims (`excel_formula`) kept; the workbook itself is new (RJL tabs, register, scenarios, approval log, slide trace) and every text cell is written as a string | `rjl_di/core.py` `excel_formula`, `rjl_di/xlsx_render.py` |
| `renderer/pptx_render.py` | Modified technique only: native charts bound to claim values and the waterfall as a stacked column with a hidden base series. The renderer is new and runs on the RJL master deck's layouts and title placeholders | `rjl_di/pptx_render.py` |
| `renderer/tokens.py` | Replaced by the RJL design tokens from the RJL master deck | `rjl_di/core.py` `RJL` |
| `tools/spec` schema | Replaced by the RJL deliverable spec with the evidence register | `rjl_di/schema/deliverable-spec.schema.json` |
| `grade.py` | Replaced: explicit confidence level and rationale per claim, set by a named reviewer | spec field `confidence` |
| `verify.py` | Replaced: `rjl_di/recheck.py` opens only https on public hosts; client documents are checked by SHA-256, never fetched | `rjl_di/recheck.py` |
| `src/` (legacy model client) | Excluded: sends full text to an external model and reads a key from a file | not used |
| research folder, skill and plugin files | Excluded | not used |
| PyMuPDF dependency | Excluded (AGPL licence) | not used |

Everything else in this folder is RJL-owned.
