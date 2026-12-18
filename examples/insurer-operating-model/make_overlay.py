"""Write engagement-overlay.json: the consultant-authored part of the example engagement's evidence register.

EXAMPLE MATERIAL. Corvane Mutual Insurance is an invented company; every figure is an example figure.

In a real engagement these records come out of Workflow Studio: the analysis and storyline workflow (workflow 2)
holds the classified claims, calculations, assumptions, recommendations and storyline, and its storyline gate
records each claim decision. The adapter (rjl_di.ws_adapter) joins this overlay with the evidence extraction
exports of workflow 1 to make the generator's spec. Values of calculated claims are written here as computed;
the checker recomputes every one from its inputs.

Run from the example folder: python -I make_overlay.py
"""
import json
import os

EX = os.path.dirname(os.path.abspath(__file__))
LEAD = {"role": "Engagement lead", "handle": "ex-lead-01"}
PARTNER = {"role": "Engagement partner", "handle": "ex-partner-01"}
QUALITY = {"role": "Quality reviewer", "handle": "ex-quality-01"}


def line(fn, starts):
    """The exact line of a source document that starts with `starts` (excerpts are verbatim)."""
    for ln in open(os.path.join(EX, "sources", fn), encoding="utf-8"):
        if ln.startswith(starts):
            return ln.rstrip("\n")
    raise KeyError(f"{fn}: no line starts with {starts!r}")


def conf(level, why):
    return {"level": level, "rationale": why}


SRC = {
    "S01": "S01-sponsor-interview-notes.md", "S02": "S02-data-roles-headcount.md", "S03": "S03-ai-use-case-inventory.md",
    "S04": "S04-data-domain-ownership-and-quality.md", "S05": "S05-data-and-ai-spend-2026.md", "S06": "S06-claims-operations-kpis.md",
    "S07": "S07-model-risk-memo.md", "S08": "S08-operating-model-options-workshop.md", "S09": "S09-planning-assumptions.md",
}
SOURCES = [
    ("S01", "Sponsor interview notes", "client", "Interview notes", "Engagement lead (RJL), reviewed by interviewees"),
    ("S02", "Data and analytics roles by function (HR extract)", "client", "HR extract", "HR business partner, Corporate Functions"),
    ("S03", "AI use-case inventory", "client", "Inventory", "Office of the Chief Data Officer"),
    ("S04", "Data domain ownership and quality report", "client", "Governance report", "Data governance office"),
    ("S05", "Data and AI spend, 2026 forecast (finance extract)", "client", "Finance extract", "Finance business partner, Technology"),
    ("S06", "Claims operations KPI report, 2026", "client", "KPI report", "Claims performance office"),
    ("S07", "Memo: governance of AI and statistical models", "client", "Memo", "Chief Risk Officer"),
    ("S08", "Workshop output: operating model options", "rjl", "Workshop output", "Engagement lead (RJL)"),
    ("S09", "Value model planning assumptions", "rjl", "Planning assumptions", "Engagement lead (RJL)"),
]

# Measures the evidence extraction step reads: concept + document -> claim id and how the claim reads.
EXTRACTED = [
    ("F01", "central_data_fte", "S02", "Central data team: {F01} FTE", "int", "FTE", "30 September 2026"),
    ("F02", "distributed_data_fte", "S02", "Data roles in business functions (HR count, contractors included): {F02} FTE", "int", "FTE", "30 September 2026"),
    ("F03", None, "S02", "", "", "", ""),  # placeholder removed below (total roles is consultant-entered)
    ("F04", "distributed_data_fte", "S05", "Data roles in business functions (finance count, employees only): {F04} FTE", "int", "FTE", "2026 forecast"),
    ("F05", "ai_use_cases_total", "S03", "AI use cases in the inventory: {F05}", "int", "use cases", "31 October 2026"),
    ("F06", "ai_use_cases_in_production", "S03", "AI use cases in production: {F06}", "int", "use cases", "31 October 2026"),
    ("F07", "ai_use_cases_with_owner", "S03", "AI use cases with a named business owner: {F07}", "int", "use cases", "31 October 2026"),
    ("F08", "data_domains_total", "S04", "Data domains in scope: {F08}", "int", "domains", "Q3 2026"),
    ("F09", "data_domains_with_owner", "S04", "Data domains with a named owner: {F09}", "int", "domains", "Q3 2026"),
    ("F20", "distributed_team_spend", "S05", "Distributed data team cost: {F20}", "usd_m1", "$M", "2026 forecast"),
    ("F21", "external_spend", "S05", "External services spend: {F21}", "usd_m1", "$M", "2026 forecast"),
    ("F22", "data_ai_spend_total", "S05", "Total data and AI spend: {F22}", "usd_m1", "$M", "2026 forecast"),
    ("F23", "paid_claims_annual", "S06", "Paid claims: {F23}", "usd_m0", "$M", "2026 forecast"),
    ("F24", "claims_leakage_rate", "S06", "Estimated claims leakage: {F24} of paid claims", "pct1", "%", "2026"),
    ("F25", "models_in_production", "S07", "Models in production: {F25}", "int", "models", "November 2026"),
    ("F26", "models_independently_validated", "S07", "Production models with an independent validation: {F26}", "int", "models", "November 2026"),
]
EXTRACTED = [e for e in EXTRACTED if e[1]]


def fact(cid, src, starts, text, value, fmt, unit, location, period="", level="high", why=None):
    return {"id": cid, "type": "fact", "text": text, "value": value, "format": fmt, "unit": unit, "period": period,
            "source_id": src, "location": location, "excerpt": line(SRC[src], starts),
            "confidence": conf(level, why or "Stated in the client document at the location given; checked by the quality reviewer.")}


def calc(cid, type_, text, value, fmt, unit, calc_, method, basis=None, level="high", why=None):
    c = {"id": cid, "type": type_, "text": text, "value": round(value, 6), "format": fmt, "unit": unit,
         "calculation": {"calc": calc_, "method": method},
         "confidence": conf(level, why or "Reproducible calculation from approved facts; recomputed by the checker.")}
    if basis:
        c["basis"] = basis
    return c


def stmt(cid, type_, text, basis, level="medium", why="Interpretation of the approved evidence it rests on.", **kw):
    return {"id": cid, "type": type_, "text": text, "basis": basis, "confidence": conf(level, why), **kw}


V = {}  # values for the calculations below (from the example documents)
V.update(F01=38, F02=81, F03=119, F04=74, F05=24, F06=3, F08=12, F09=5, F10=.94, F11=.91, F12=.92, F13=.88, F14=.90,
         F15=.63, F16=.58, F17=.71, F18=9.8, F19=7.6, F20=10.2, F21=3.8, F22=31.4, F23=1240, F24=.03, F25=3, F26=0,
         A01=.25, A02=.10, A03=.40, A04=4.5, A05=2.0, A06=9, A07=.15, A08=1.85)
V["N01"] = V["F02"] / V["F03"]
V["N04"] = (V["F10"] + V["F11"] + V["F12"] + V["F13"] + V["F14"]) / 5
V["N05"] = (V["F15"] + V["F16"] + V["F17"]) / 3
V["N07"] = V["F20"] / V["F22"]
V["N09"] = V["F20"] / V["F04"]
V["N10"] = V["F04"] * V["A01"] * V["N09"]
V["N11"] = V["F23"] * V["F24"] * V["A02"]
V["N12"] = V["F21"] * V["A03"]
V["N13"] = V["N10"] + V["N11"] + V["N12"]
V["N14"] = V["N13"] * V["A08"]
V["N15"] = V["A04"] + V["A05"]
V["N16"] = V["A06"] * V["A07"] * 3
V["N17"] = V["N14"] - V["N15"] - V["N16"]
V["N20"] = V["N10"] * V["A08"]
V["N21"] = V["N11"] * V["A08"]
V["N22"] = V["N12"] * V["A08"]

T1 = "Table 1, row "
T2 = "Table 2, row "
CLAIMS = [
    fact("F03", "S02", "Total data roles FTE", "Total data and analytics roles: {F03} FTE", 119, "int", "FTE", "Summary, total line", "30 September 2026"),
    fact("F27", "S02", "| Claims |", "Claims data roles: {F27} FTE", 22, "int", "FTE", T1 + "Claims", "30 September 2026"),
    fact("F28", "S02", "| Underwriting |", "Underwriting data roles: {F28} FTE", 17, "int", "FTE", T1 + "Underwriting", "30 September 2026"),
    fact("F29", "S02", "| Actuarial |", "Actuarial data roles: {F29} FTE", 19, "int", "FTE", T1 + "Actuarial", "30 September 2026"),
    fact("F30", "S02", "| Finance |", "Finance data roles: {F30} FTE", 14, "int", "FTE", T1 + "Finance", "30 September 2026"),
    fact("F31", "S02", "| Distribution |", "Distribution data roles: {F31} FTE", 9, "int", "FTE", T1 + "Distribution", "30 September 2026"),
    fact("F10", "S04", "| Policy |", "Policy domain (owned): {F10} of quality targets met", .94, "pct0", "%", T2 + "Policy", "Q3 2026"),
    fact("F11", "S04", "| Claims |", "Claims domain (owned): {F11} of quality targets met", .91, "pct0", "%", T2 + "Claims", "Q3 2026"),
    fact("F12", "S04", "| Billing |", "Billing domain (owned): {F12} of quality targets met", .92, "pct0", "%", T2 + "Billing", "Q3 2026"),
    fact("F13", "S04", "| Underwriting risk |", "Underwriting risk domain (owned): {F13} of quality targets met", .88, "pct0", "%", T2 + "Underwriting risk", "Q3 2026"),
    fact("F14", "S04", "| Product |", "Product domain (owned): {F14} of quality targets met", .90, "pct0", "%", T2 + "Product", "Q3 2026"),
    fact("F15", "S04", "| Customer |", "Customer domain (no owner): {F15} of quality targets met", .63, "pct0", "%", T2 + "Customer", "Q3 2026"),
    fact("F16", "S04", "| Agent and broker |", "Agent and broker domain (no owner): {F16} of quality targets met", .58, "pct0", "%", T2 + "Agent and broker", "Q3 2026"),
    fact("F17", "S04", "| Reinsurance |", "Reinsurance domain (no owner): {F17} of quality targets met", .71, "pct0", "%", T2 + "Reinsurance", "Q3 2026"),
    fact("F18", "S05", "| Data platform and licences |", "Data platform and licences: {F18}", 9.8, "usd_m1", "$M", "Table 3, row Data platform and licences", "2026 forecast"),
    fact("F19", "S05", "| Central data team |", "Central data team cost: {F19}", 7.6, "usd_m1", "$M", "Table 3, row Central data team", "2026 forecast"),
    fact("F32", "S08", "| Centralized center of excellence |", "Centralized center of excellence: speed to value score {F32}", 2.4, "dec1", "score", "Table 4, row Centralized, speed", "26 November 2026",
         why="Average of participants' scores in the RJL-run workshop; a record of opinion, not a measurement."),
    fact("F33", "S08", "| Hybrid hub and spoke |", "Hybrid hub and spoke: speed to value score {F33}", 3.9, "dec1", "score", "Table 4, row Hybrid, speed", level="high",
         why="Average of participants' scores in the RJL-run workshop; a record of opinion, not a measurement."),
    fact("F34", "S08", "| Federated (current model, extended) |", "Federated: speed to value score {F34}", 3.2, "dec1", "score", "Table 4, row Federated, speed",
         why="Average of participants' scores in the RJL-run workshop; a record of opinion, not a measurement."),
    fact("F35", "S08", "| Managed service |", "Managed service: speed to value score {F35}", 2.9, "dec1", "score", "Table 4, row Managed service, speed",
         why="Average of participants' scores in the RJL-run workshop; a record of opinion, not a measurement."),
    fact("F36", "S08", "| Centralized center of excellence |", "Centralized center of excellence: control and risk score {F36}", 4.1, "dec1", "score", "Table 4, row Centralized, control",
         why="Average of participants' scores in the RJL-run workshop; a record of opinion, not a measurement."),
    fact("F37", "S08", "| Hybrid hub and spoke |", "Hybrid hub and spoke: control and risk score {F37}", 3.8, "dec1", "score", "Table 4, row Hybrid, control",
         why="Average of participants' scores in the RJL-run workshop; a record of opinion, not a measurement."),
    fact("F38", "S08", "| Federated (current model, extended) |", "Federated: control and risk score {F38}", 1.9, "dec1", "score", "Table 4, row Federated, control",
         why="Average of participants' scores in the RJL-run workshop; a record of opinion, not a measurement."),
    fact("F39", "S08", "| Managed service |", "Managed service: control and risk score {F39}", 2.6, "dec1", "score", "Table 4, row Managed service, control",
         why="Average of participants' scores in the RJL-run workshop; a record of opinion, not a measurement."),
    # rejected: an interview estimate that conflicts with the internal audit figure
    {**fact("F40", "S01", "- Leakage is the biggest prize", "Claims leakage is about {F40} of paid claims (head of claims, interview)", .05, "pct0", "%",
            "Interview 3, first point", level="low", why="Interviewee's estimate from experience, not a study."),
     "status": "rejected", "review_note": "Rejected: unstudied estimate; the internal audit estimate in S06 is used (conflict K02)."},
    # calculations from facts only: facts
    calc("N01", "fact", "{N01} of data roles sit in business functions", V["N01"], "pct0", "%", "F02 / F03", "Distributed roles divided by all data roles (HR counts)"),
    calc("N04", "fact", "Owned domains meet {N04} of quality targets on average", V["N04"], "pct0", "%", "(F10 + F11 + F12 + F13 + F14) / 5", "Simple average of the owned critical domains"),
    calc("N05", "fact", "Domains without an owner meet {N05} of quality targets on average", V["N05"], "pct0", "%", "(F15 + F16 + F17) / 3", "Simple average of the critical domains with no owner"),
    calc("N07", "fact", "{N07} of data and AI spend sits in distributed teams", V["N07"], "pct0", "%", "F20 / F22", "Distributed team cost divided by total spend"),
    calc("N09", "fact", "Loaded cost per distributed data employee: {N09} a year", V["N09"], "usd_m2", "$M", "F20 / F04", "Distributed team cost divided by the finance headcount (employees only, matching the cost base)"),
    # estimates built on assumptions: analysis
    calc("N10", "analysis", "Duplicate preparation work removed: {N10} a year at run rate", V["N10"], "usd_m2", "$M", "F04 * A01 * N09", "Employees times the duplicate share of their time times loaded cost", level="medium",
         why="Rests on assumption A01, an interview estimate not yet measured."),
    calc("N11", "analysis", "Claims leakage reduced: {N11} a year at run rate", V["N11"], "usd_m2", "$M", "F23 * F24 * A02", "Paid claims times the leakage rate times the share removed", level="medium",
         why="Rests on assumption A02, a planning judgement."),
    calc("N12", "analysis", "External services spend reduced: {N12} a year at run rate", V["N12"], "usd_m2", "$M", "F21 * A03", "External spend times the reduction share", level="medium",
         why="Rests on assumption A03."),
    calc("N13", "analysis", "Annual benefit at run rate: {N13}", V["N13"], "usd_m2", "$M", "N10 + N11 + N12", "Sum of the three benefit lines", level="medium", why="Sum of estimates built on assumptions."),
    calc("N14", "analysis", "Benefit over three years: {N14}", V["N14"], "usd_m1", "$M", "N13 * A08", "Run-rate benefit times the ramp factor", level="medium", why="Rests on the ramp assumption A08."),
    calc("N15", "analysis", "One-time change cost: {N15}", V["N15"], "usd_m1", "$M", "A04 + A05", "Platform consolidation plus operating model change", level="medium", why="Planning estimates, not quotes."),
    calc("N16", "analysis", "New hub roles over three years: {N16}", V["N16"], "usd_m1", "$M", "A06 * A07 * 3", "Roles times loaded cost times years", level="medium", why="Planning estimates."),
    calc("N17", "analysis", "Net value over three years: {N17}", V["N17"], "usd_m1", "$M", "N14 - N15 - N16", "Benefits less one-time and role costs", level="low",
         why="Net of several assumptions; the range in the workbook scenarios is wide."),
    calc("N20", "analysis", "Duplicate work removed over three years: {N20}", V["N20"], "usd_m1", "$M", "N10 * A08", "Run-rate benefit times the ramp factor", level="medium", why="Rests on A01 and A08."),
    calc("N21", "analysis", "Claims leakage reduced over three years: {N21}", V["N21"], "usd_m1", "$M", "N11 * A08", "Run-rate benefit times the ramp factor", level="medium", why="Rests on A02 and A08."),
    calc("N22", "analysis", "External spend reduced over three years: {N22}", V["N22"], "usd_m1", "$M", "N12 * A08", "Run-rate benefit times the ramp factor", level="medium", why="Rests on A03 and A08."),
]

ASSUMPTIONS = [
    ("A01", "Share of distributed analyst time spent on duplicate data preparation: {A01}", .25, "pct0", .15, .35, "| A01 |",
     "Midpoint of the analysts' own estimate in the sponsor interviews", "Time study in claims and underwriting in wave 1"),
    ("A02", "Share of claims leakage removed by leakage analytics: {A02}", .10, "pct0", .05, .15, "| A02 |",
     "RJL planning judgement for a first program", "Track leakage against the internal audit baseline after go-live"),
    ("A03", "Reduction in external services spend: {A03}", .40, "pct0", .25, .50, "| A03 |",
     "Work brought into the hub and the spokes", "Contract review with procurement in wave 1"),
    ("A04", "One-time platform consolidation cost: {A04}", 4.5, "usd_m1", 3.5, 6.0, "| A04 |", "Planning estimate, not a vendor quote", "Vendor quotes before wave 2 funding"),
    ("A05", "One-time operating model change cost: {A05}", 2.0, "usd_m1", 1.5, 2.8, "| A05 |", "Planning estimate for design, hiring and training", "Hiring plan and training budget in wave 1"),
    ("A06", "New hub roles: {A06}", 9, "int", 7, 12, "| A06 |", "Hub lead, platform owner, standards and a model validation team", "Hub design approved by the executive committee"),
    ("A07", "Loaded cost per new hub role, per year: {A07}", .15, "usd_m2", .13, .18, "| A07 |", "Planning estimate", "Salary benchmarks from HR"),
    ("A08", "Benefit ramp factor over three years: {A08}", 1.85, "dec2", 1.5, 2.2, "| A08 |", "Planning judgement for a phased ramp to full run rate", "Review the ramp at the end of wave 1"),
]
for cid, text, val, fmt, lo, hi, starts, basis, test in ASSUMPTIONS:
    CLAIMS.append({"id": cid, "type": "assumption", "text": text, "value": val, "format": fmt, "source_id": "S09", "location": f"Assumptions table, row {cid}",
                   "excerpt": line(SRC["S09"], starts), "assumption": {"basis": basis, "owner": "Engagement lead", "test": test, "low": lo, "high": hi},
                   "confidence": conf("low" if cid in ("A01", "A02") else "medium", "Planning assumption with a stated basis and range; to be tested in wave 1.")})

HYP = [
    ("H01", "Unclear data ownership, not platform capability, is the main barrier to scaling AI", "Compare quality attainment of owned and unowned domains; review pilot blockers in interviews", "supported", ["N04", "N05", "F09"]),
    ("H02", "A fully centralized model would deliver value faster than a hybrid model", "Options workshop scores on speed to value", "not_supported", ["F32", "F33"]),
    ("H03", "Duplicate data preparation takes a material share of distributed analysts' time", "Interview estimates now; a time study in wave 1", "partly_supported", ["A01"]),
    ("H04", "Gaps in model validation block AI from reaching production", "Risk function memo on validation of production models", "supported", ["F25", "F26"]),
]
for cid, text, test, result, ev in HYP:
    CLAIMS.append({"id": cid, "type": "hypothesis", "text": text, "hypothesis": {"test": test, "result": result, "evidence": ev},
                   "confidence": conf("medium" if result == "partly_supported" else "high", "Result judged against the evidence listed.")})

CLAIMS += [
    stmt("U01", "unknown", "Time analysts actually spend on duplicate data preparation has not been measured", [], level="low", why="No measurement exists; assumption A01 stands in until the wave 1 time study."),
    stmt("N31", "analysis", "AI is not scaling: {F06} of {F05} use cases are in production, and only {F09} of {F08} data domains have a named owner", ["F05", "F06", "F08", "F09"], level="high"),
    stmt("N32", "analysis", "Ownership matters: domains with a named owner meet {N04} of their quality targets on average, against {N05} for domains without one", ["N04", "N05"], level="high"),
    stmt("N33", "analysis", "{N01} of data roles sit in business functions, where analysts report repeating each other's data preparation", ["N01", "H03"]),
    stmt("N34", "analysis", "No production model has an independent validation ({F26} of {F25}), so validation has to come before scale", ["F25", "F26"], level="high"),
    stmt("N35", "analysis", "The example value model returns a net {N17} over three years; it is an estimate built on stated assumptions", ["N17"], level="low", why="Net of several assumptions."),
    stmt("N40", "analysis", "We tested the main hypotheses against Corvane's own records before recommending a model", ["H01", "H02", "H03", "H04"], level="high"),
    stmt("N41", "analysis", "AI is not scaling at Corvane: few use cases reach production and most data domains have no owner", ["F05", "F06", "F08", "F09"], level="high"),
    stmt("N43", "analysis", "Pilots stall on data ownership and model validation, not on platform capability", ["H01", "H04"]),
    stmt("N44", "analysis", "{N01} of Corvane's data roles sit in business functions, outside the central data team", ["N01"], level="high"),
    stmt("N45", "analysis", "Each business function hires its own analysts, so the same data is prepared more than once", ["F27", "F28", "F29", "F30", "F31", "H03"]),
    stmt("N46", "analysis", "Domains with a named owner meet {N04} of their quality targets on average, against {N05} without one", ["N04", "N05"], level="high"),
    stmt("N47", "analysis", "Naming owners for the unowned domains is the first fix the evidence supports", ["N04", "N05", "H01"]),
    stmt("N48", "analysis", "Corvane spends {F22} a year on data and AI, and {N07} of it sits in distributed teams", ["F22", "N07"], level="high"),
    stmt("N49", "analysis", "External services and duplicated team effort are where a hub can save money first", ["F21", "N07", "H03"]),
    stmt("N52", "analysis", "The hybrid hub and spoke model scored best on both speed to value and control in the options workshop", ["F33", "F37"], level="high",
         why="Workshop scores record participants' views; the result is consistent with the evidence on ownership and validation."),
    stmt("N53", "analysis", "The example value model returns a net {N17} over three years, mostly from lower claims leakage", ["N17", "N21"], level="low", why="Net of several assumptions."),
    stmt("N54", "analysis", "The value model rests on stated assumptions, each with an owner and a test in wave 1", ["A01", "A02", "A03", "A04", "A05", "A06", "A07", "A08"], level="high"),
    stmt("N55", "analysis", "What could change the answer: data conflicts, the main risks and the open questions", ["F02", "F04"], level="high"),
    # draft and challenged entries: in the register, never on a page
    {**stmt("N50", "analysis", "A shared feature store would cut duplicate preparation further", ["H03"], level="low", why="Idea from a workshop discussion; no evidence yet."), "status": "draft"},
    {**stmt("N51", "analysis", "Distributed teams cost more than the central team", ["F19", "F20"], level="medium", why="Finance cost excludes contractors booked as external services."),
     "status": "challenged", "review_note": "Challenged: contractor cost sits in external services, so the comparison is not like for like."},
]

REC = [
    ("R00", "Corvane should move to a hybrid hub and spoke data and AI operating model, starting with data ownership and model validation", ["N31", "N32", "N34", "R01"]),
    ("R01", "Recommended: a hybrid hub and spoke model, where the hub owns shared foundations and the spokes own delivery", ["N52", "H01", "H04", "N01"]),
    ("R10", "Runs the data platform, tooling and shared data products", ["R01"]), ("R11", "Use the shared platform; no separate tooling", ["R01"]),
    ("R12", "Sets ownership standards and tracks quality targets", ["R01", "N46"]), ("R13", "Each domain has a named business owner accountable for quality", ["R01", "N46"]),
    ("R14", "Provides delivery patterns and engineering for shared use cases", ["R01"]), ("R15", "Own their use cases, each with a named business owner and a value case", ["R01", "F07"]),
    ("R16", "Independent model validation, separate from the people who build models", ["R01", "N34"]), ("R17", "Submit every model for validation before production", ["R01", "N34"]),
    ("R18", "Data, AI and risk standards, approved by a governance council", ["R01"]), ("R19", "Apply the standards; propose changes through the council", ["R01"]),
    ("R20", "Name owners for all {F08} data domains and set quality targets for their critical data elements", ["N47"]),
    ("R21", "Stand up the hub and the independent model validation team; validate the {F25} production models", ["N34"]),
    ("R22", "Measure duplicate preparation time in claims and underwriting to test assumption A01", ["A01", "U01"]),
    ("R23", "Move pilots that have a named owner and a value case into production through the spokes", ["N31"]),
    ("R24", "Consolidate data platforms and bring external services work into the hub", ["N49", "A03"]),
    ("R25", "Run leakage analytics in claims and track leakage against the internal audit baseline", ["N21", "F24"]),
    ("R26", "Review the operating model against its KPIs and adjust the spoke boundaries", ["R01"]),
    ("R30", "Approve the hybrid hub and spoke model as Corvane's target data and AI operating model", ["R01"]),
    ("R31", "Release wave 1 funding of {N15} one-time, an example estimate to confirm in the business case", ["N15"]),
    ("R32", "Name the hub lead and the independent model validation lead", ["R21"]),
    ("R33", "First 30 days: appoint the hub lead and confirm the list of domain owners", ["R20"]),
    ("R34", "By day 60: start the duplicate preparation time study and complete the model inventory", ["R22", "R21"]),
    ("R35", "By day 90: the validation process is approved by the risk and compliance reviewer, and the first owned domains report quality", ["R21", "R20"]),
    ("R40", "Start with ownership and model validation in wave 1, then scale delivery through the spokes", ["R20", "R21", "N43"]),
    ("R41", "Decisions requested from the executive committee, and the first 90 days", ["R30", "R31", "R32"]),
]
for cid, text, basis in REC:
    CLAIMS.append(stmt(cid, "recommendation", text, basis, level="medium", why="RJL judgement on the approved evidence it rests on; the client decides."))

# claim decisions at the storyline gate (workflow 2): approved unless stated otherwise above
REVIEWS = {}
for c in CLAIMS:
    status = c.pop("status", "approved")
    note = c.pop("review_note", "")
    who = PARTNER if c["type"] in ("recommendation", "assumption", "hypothesis") or c["id"] in ("N40", "N52", "N54", "N55") else QUALITY
    REVIEWS[c["id"]] = {"status": status, "reviewer": who["handle"], "on": "2026-12-07", **({"note": note} if note else {})}
for cid, *_ in EXTRACTED:
    REVIEWS[cid] = {"status": "approved", "reviewer": QUALITY["handle"], "on": "2026-12-05"}

OVERLAY = {
    "overlay_version": "rjl-di-overlay/0.1",
    "note": "EXAMPLE MATERIAL. Consultant-authored register records approved at the storyline gate; joined with the Workflow Studio extraction exports by rjl_di.ws_adapter.",
    "engagement": {
        "id": "ENG-EX-CMI-01",
        "client": "Corvane Mutual Insurance (example company)",
        "industry": "Property and casualty insurance, mid-sized mutual (example)",
        "question": "Where should Corvane start its data and AI operating-model change, and what will it cost and return over three years?",
        "decision": "Approve a target data and AI operating model and wave 1 funding",
        "audience": "Executive committee",
        "scope": ["Data and AI organization, roles and decision rights", "Data ownership and quality", "Model governance and validation", "Three-year value model and roadmap"],
        "exclusions": ["Vendor selection", "Individual role or staffing decisions", "Legal or regulatory advice"],
        "horizon": "Three years from January 2027",
        "example": True,
        "classification": "Example material: invented company, example figures",
        "prepared_by": LEAD,
        "ontology_release": {"name": "RJL evidence ontology (draft)", "version": "0.1.0"},
    },
    "deck": {
        "title": "Data and AI operating model: where to start",
        "subtitle": "Executive committee decision pack for Corvane Mutual Insurance, an example engagement",
        "date": "December 2026",
        "footer": "RJL Decision Intelligence  |  Example engagement: invented company, example figures, not client results",
    },
    "people": {
        "ex-lead-01@example.org": LEAD, "ex-partner-01@example.org": PARTNER, "ex-quality-01@example.org": QUALITY,
        "ex-riskcomp-01@example.org": {"role": "Risk and compliance reviewer", "handle": "ex-riskcomp-01"},
    },
    "sources": [{"id": i, "title": t, "origin": o, "kind": k, "owner": w, "path": "sources/" + SRC[i], "classification": "Example material",
                 "permitted_use": "Prototype demonstration only",
                 **({"assumptions_only": True} if k == "Planning assumptions" else {})} for i, t, o, k, w in SOURCES],
    "extracted_claims": [{"claim": c, "concept": k, "source": s, "text": t, "format": f, "unit": u, "period": p,
                          **({"scale": 0.01} if f.startswith("pct") else {})} for c, k, s, t, f, u, p in EXTRACTED],
    "claims": CLAIMS,
    "claim_reviews": REVIEWS,
    "conflicts": [{"id": "K02", "claims": ["F40", "F24"], "description": "The head of claims' interview estimate of leakage differs from the internal audit estimate.",
                   "resolution": "The internal audit estimate (S06) is used; the interview figure is rejected as unstudied.", "status": "resolved", "owner": "Engagement lead"}],
    "conflict_resolutions": {"distributed_data_fte": {"id": "K01", "owner": "Engagement lead",
                             "resolution": "HR counts contractors as data roles and finance books them under external services. The HR count is used for capacity and the finance count for cost per employee."}},
    "issue_tree": {"question": "Where should Corvane start its data and AI operating-model change, and what will it cost and return?",
                   "branches": [
                       {"id": "B1", "text": "What stops data and AI from scaling today?", "hypotheses": ["H01", "H04"]},
                       {"id": "B2", "text": "Where is capacity lost today?", "hypotheses": ["H03"]},
                       {"id": "B3", "text": "Which operating model fits Corvane?", "hypotheses": ["H02"]},
                       {"id": "B4", "text": "What will the change cost and return?", "hypotheses": []}]},
    "risks": [
        {"id": "RK1", "text": "Domain owners are named but not given time or authority", "owner": "Chief Operating Officer",
         "mitigation": "Ownership written into role objectives; the hub reports quality targets monthly", "claims": ["R20"]},
        {"id": "RK2", "text": "Hub hiring is slower than planned, which delays model validation", "owner": "Chief Data Officer",
         "mitigation": "Interim independent validation under the risk function", "claims": ["R21"]},
        {"id": "RK3", "text": "Benefits rest on assumptions not yet measured", "owner": "Engagement partner",
         "mitigation": "Wave 1 tests the assumptions that move the result most before wave 2 funding", "dependency": "Time study and leakage baseline", "claims": ["N17"]},
    ],
    "open_questions": [
        {"id": "Q1", "text": "Which unowned domain comes first: customer, or agent and broker?", "owner": "Chief Operating Officer", "due": "January 2027"},
        {"id": "Q2", "text": "Does finance book contractor cost under external services in every function?", "owner": "Finance business partner", "due": "January 2027"},
    ],
    "allowed_literals": ["0", "1", "2", "3", "6", "18", "30", "36", "60", "90"],
    "slides": [
        {"id": "s1", "archetype": "cover"},
        {"id": "s2", "archetype": "exec_summary", "eyebrow": "THE ANSWER FIRST", "title": "R00", "points": ["N31", "N32", "N33", "N34", "N35"]},
        {"id": "s3", "archetype": "issue_tree", "eyebrow": "HOW WE APPROACHED THE QUESTION", "title": "N40"},
        {"id": "s4", "archetype": "kpi", "eyebrow": "WHERE CORVANE STANDS", "title": "N41",
         "tiles": [{"claim": "F06", "label": "AI use cases in production, of {F05} in the inventory"},
                   {"claim": "F09", "label": "data domains with a named owner, of {F08}"},
                   {"claim": "F26", "label": "production models with an independent validation, of {F25}"},
                   {"claim": "F22", "label": "annual data and AI spend, 2026 forecast"}],
         "takeaways": ["N43"]},
        {"id": "s5", "archetype": "column", "eyebrow": "WHERE THE DATA PEOPLE ARE", "title": "N44", "series_name": "Data and analytics FTE",
         "unit_label": "Data and analytics FTE by function, 30 September 2026",
         "points": [{"label": "Central data team", "claim": "F01"}, {"label": "Claims", "claim": "F27"}, {"label": "Actuarial", "claim": "F29"},
                    {"label": "Underwriting", "claim": "F28"}, {"label": "Finance", "claim": "F30"}, {"label": "Distribution", "claim": "F31"}],
         "highlight": ["Central data team"], "takeaways": ["N45"], "conflicts": ["K01"]},
        {"id": "s6", "archetype": "bar", "eyebrow": "OWNERSHIP AND QUALITY", "title": "N46", "series_name": "Quality targets met",
         "unit_label": "Share of critical data element checks meeting target, third quarter 2026",
         "points": [{"label": "Policy", "claim": "F10"}, {"label": "Billing", "claim": "F12"}, {"label": "Claims", "claim": "F11"}, {"label": "Product", "claim": "F14"},
                    {"label": "Underwriting risk", "claim": "F13"}, {"label": "Reinsurance", "claim": "F17"}, {"label": "Customer", "claim": "F15"}, {"label": "Agent and broker", "claim": "F16"}],
         "highlight": ["Policy", "Billing", "Claims", "Product", "Underwriting risk"], "legend": ["Named owner", "No named owner"], "takeaways": ["N47", "H01"]},
        {"id": "s7", "archetype": "waterfall", "eyebrow": "WHAT IT COSTS TODAY", "title": "N48", "unit_label": "Data and AI spend by category, 2026 forecast, $M",
         "steps": [{"label": "Platform and licences", "claim": "F18"}, {"label": "Central data team", "claim": "F19"}, {"label": "Distributed teams", "claim": "F20"},
                   {"label": "External services", "claim": "F21"}, {"label": "Total", "claim": "F22", "total": True}],
         "highlight": ["Distributed teams"], "takeaways": ["N49"]},
        {"id": "s8", "archetype": "matrix", "eyebrow": "OPTIONS", "title": "N52", "x_label": "Speed to value (average workshop score)", "y_label": "Control and risk (average workshop score)",
         "items": [{"label": "Centralized center of excellence", "x": "F32", "y": "F36"}, {"label": "Hybrid hub and spoke", "x": "F33", "y": "F37", "highlight": True},
                   {"label": "Federated (extended)", "x": "F34", "y": "F38"}, {"label": "Managed service", "x": "F35", "y": "F39"}],
         "takeaways": ["H02"]},
        {"id": "s9", "archetype": "table", "eyebrow": "RECOMMENDATION", "title": "R01",
         "columns": ["Capability", "Hub (central)", "Spokes (claims, underwriting, actuarial, finance)"],
         "rows": [{"label": "Data platform", "cells": ["R10", "R11"]}, {"label": "Data ownership", "cells": ["R12", "R13"]},
                  {"label": "Use-case delivery", "cells": ["R14", "R15"]}, {"label": "Model validation", "cells": ["R16", "R17"]},
                  {"label": "Standards", "cells": ["R18", "R19"]}]},
        {"id": "s10", "archetype": "waterfall", "eyebrow": "VALUE MODEL (EXAMPLE ESTIMATE)", "title": "N53", "unit_label": "Three-year value, example estimate, $M", "range_claim": "N17",
         "steps": [{"label": "Duplicate work removed", "claim": "N20"}, {"label": "Claims leakage reduced", "claim": "N21"}, {"label": "External spend reduced", "claim": "N22"},
                   {"label": "One-time change cost", "claim": "N15", "negate": True}, {"label": "New hub roles", "claim": "N16", "negate": True},
                   {"label": "Net value", "claim": "N17", "total": True}],
         "highlight": ["Claims leakage reduced"], "takeaways": ["N35"]},
        {"id": "s11", "archetype": "assumptions", "eyebrow": "ASSUMPTIONS", "title": "N54", "items": ["A01", "A02", "A03", "A04", "A05", "A06", "A07", "A08"]},
        {"id": "s12", "archetype": "roadmap", "eyebrow": "ROADMAP", "title": "R40",
         "waves": [{"name": "Wave 1", "timing": "Months 0 to 6", "items": ["R20", "R21", "R22"]},
                   {"name": "Wave 2", "timing": "Months 6 to 18", "items": ["R23", "R24"]},
                   {"name": "Wave 3", "timing": "Months 18 to 36", "items": ["R25", "R26"]}]},
        {"id": "s13", "archetype": "risks", "eyebrow": "WHAT COULD CHANGE THE ANSWER", "title": "N55",
         "conflicts": ["K01", "K02"], "risks": ["RK1", "RK2", "RK3"], "questions": ["Q1", "Q2"], "unknowns": ["U01"]},
        {"id": "s14", "archetype": "next_steps", "eyebrow": "DECISIONS AND NEXT STEPS", "title": "R41",
         "decisions": ["R30", "R31", "R32"], "actions": ["R33", "R34", "R35"]},
    ],
}

if __name__ == "__main__":
    with open(os.path.join(EX, "engagement-overlay.json"), "w", encoding="utf-8") as f:
        json.dump(OVERLAY, f, indent=1)
        f.write("\n")
    print(f"{len(CLAIMS)} consultant claims, {len(EXTRACTED)} extracted claim mappings, {len(OVERLAY['slides'])} slides")
