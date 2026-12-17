# Evidence ontology (draft, every term a proposal)

The business meaning of an RJL Decision Intelligence engagement's evidence register, in Ontology Studio's import
formats. Nothing has been imported into a live project or released.

- `evidence-ontology.knowledge.json`: Knowledge JSON (schemaVersion 1) with 36 terms and 44 relations, namespace
  `https://rjlsol.com/vocab/decision-intelligence/evidence#` (to confirm before publication). Classes: Engagement,
  Business question, Hypothesis, Source, Source location, Claim with its types (Fact, Analysis, Assumption,
  Recommendation, Unknown, plus Hypothesis), Calculation, Conflict, Deliverable, Decision, Approval gate (analysis
  plan, storyline, final release), Reviewer role (engagement lead, engagement partner, quality reviewer, risk and
  compliance reviewer), and identifier and date terms for claim type, status, confidence, source origin, reference,
  version and effective date.
- `evidence-ontology.glossary.csv`: the same terms as a glossary CSV (term, definition, parent, synonyms, source).
- `../workflow/evidence-vocabulary.json`: the Workflow Studio vocabulary built from the same terms plus the 14
  engagement measures used by the example's extraction step.

Every concept and relation carries `"status": "proposed"` and the source reference of the concept blueprint.
Checked with Ontology Studio's own import preview (`dist/vocabulary.js`, read only, run locally): Knowledge JSON
36 terms with no issues; glossary CSV 36 terms and 13 parent relations with no issues.

Rebuild: `python -I build_ontology.py`.
