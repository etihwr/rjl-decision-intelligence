"""Write example Workflow Studio evidence exports for the insurer example.

EXAMPLE, NOT A LIVE RUN. No Workflow Studio instance and no model was used. This script writes files in the shape
of Workflow Studio's run evidence export (type "rjl-workflow-evidence", with the "rjl.document-extraction.v1"
extraction block, src/lib/document-extraction.ts extractionOutput) so the generator's adapter can be built and
tested against that shape. The value proposals are what a model would be expected to return (the "Label: value"
lines of each example document); grounding, normalization, confidence and routing follow Workflow Studio's rules
(src/lib/document-extraction.ts: locateQuote, locateValue, normalizeDecimal, confidenceOf, routeOf) as ported
below, and the reviewer actions are example entries.

Run from the example folder: python -I ws-export/make_example_exports.py
"""
import json
import os
import re
import uuid

EX = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(os.path.dirname(EX))
DEF1 = json.load(open(os.path.join(ROOT, "workflow", "definitions", "1-intake-evidence-analysis-plan.json"), encoding="utf-8"))
DEF2 = json.load(open(os.path.join(ROOT, "workflow", "definitions", "2-analysis-and-storyline.json"), encoding="utf-8"))
DEF3 = json.load(open(os.path.join(ROOT, "workflow", "definitions", "3-deliverables-release-handoff.json"), encoding="utf-8"))
NSU = uuid.UUID("0e1f2a3b-4c5d-4e6f-8a9b-0c1d2e3f4a5b")
uid = lambda s: str(uuid.uuid5(NSU, s))

PEOPLE = {"lead": "ex-lead-01@example.org", "partner": "ex-partner-01@example.org",
          "quality": "ex-quality-01@example.org", "riskcomp": "ex-riskcomp-01@example.org"}


# ---------- Workflow Studio's grounding rules, ported ----------
def normalize(type_, raw, values):
    t = raw.strip()
    if type_ == "date":
        m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", t)
        return {"ok": True, "value": t} if m else {"ok": False, "note": "Not a recognizable date."}
    if type_ == "decimal":
        percent = "%" in t
        currency = "USD" if "$" in t else None
        t2 = re.sub(r"USD|US\$|[$€£¥%()]", "", t).strip()
        m = re.fullmatch(r"(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?", t2)
        if not m:
            return {"ok": False, "note": "Not a recognizable number."}
        out = {"ok": True, "value": m.group(1).replace(",", "") + (m.group(2) or "")}
        if currency:
            out["currency"] = currency
        if percent:
            out["unit"] = "percent"
        return out
    if type_ == "enum":
        hit = next((v for v in values if re.sub(r"[^a-z0-9]", "", v.lower()) == re.sub(r"[^a-z0-9]", "", t.lower())), None)
        return {"ok": True, "value": hit} if hit else {"ok": False, "note": "Not one of the release's allowed values."}
    return {"ok": True, "value": re.sub(r"\s+", " ", t)}


def type_of(concept):
    k = concept.get("kind")
    if k == "identifier":
        return "enum" if (concept.get("field") or {}).get("values") else "identifier"
    return {"measure": "decimal", "date": "date"}.get(k)


def confidence(repeated, normalization, certainty=0.95):
    norm = 1 if normalization == "ok" else 0.8 if normalization == "ambiguous" else 0.4
    return round(1 * 1 * 1 * norm * (0.9 if repeated else 1) * 1 * (0.8 + 0.2 * certainty), 3)


def propose(text, label, aliases, type_):
    """The value a model is expected to propose: the text after 'Label:' on its line, as written."""
    for name in sorted([label] + aliases, key=len, reverse=True):
        m = re.search(r"(^|\n)(" + re.escape(name) + r")\s*:\s*([^\n]+)", text, re.I)
        if not m:
            continue
        rest = m.group(3).strip()
        if type_ == "decimal":
            v = re.match(r"\(?[-]?\s?\$?\d[\d,]*(?:\.\d+)?%?M?", rest)
            value = v.group(0) if v else rest
        else:
            value = rest
        quote = (m.group(2) + text[m.end(2):m.start(3)] + value).strip()
        return value, quote
    return None


def extraction_block(definition, sources, actions, at):
    step = next(s for s in definition["steps"] if s["kind"] == "extract_schema")
    vocab = {c["id"]: c for c in definition["vocabulary"]["concepts"]}
    docs = []
    for s in sources:
        fields = {}
        for f in step["extraction"]["fields"]:
            c = vocab[f["conceptId"]]
            t = type_of(c)
            p = propose(s["text"], c["label"], c.get("aliases", []), t)
            entry = {"label": c["label"], "type": t, "status": "not_found", "value": None, "normalizedValue": None, "normalization": None,
                     "page": None, "boundingBox": None, "location": None, "confidence": None, "signals": None, "sourceQuote": None,
                     "route": "review" if f["required"] else "auto", "routeReason": "Required field not found in this document." if f["required"] else "Not found; optional field.",
                     "reviewerAction": None, "finalValue": None, "finalNormalizedValue": None}
            if p:
                value, quote = p
                q0 = s["text"].index(quote)
                occurrences = s["text"].count(quote)
                v0 = s["text"].index(value, q0)
                norm = normalize(t, value, (c.get("field") or {}).get("values", []))
                nstate = "ok" if norm["ok"] else "failed"
                conf = confidence(occurrences > 1, nstate)
                route, reason = "auto", None
                if not norm["ok"]:
                    route, reason = "review", norm["note"]
                elif conf < step["extraction"]["threshold"]:
                    route, reason = "review", f"Confidence {conf:.2f} is under the step's threshold of {step['extraction']['threshold']:.2f}."
                entry.update({
                    "status": "found", "value": value,
                    "normalizedValue": {k: norm[k] for k in ("value", "currency", "unit") if k in norm} if norm["ok"] else None,
                    "normalization": norm.get("note"),
                    "location": f"Line {s['text'][:v0].count(chr(10)) + 1}", "confidence": conf,
                    "signals": {"method": "model", "match": "exact", "similarity": 1, "valueInQuote": "exact", "ocr": None,
                                "normalization": nstate, "repeated": occurrences > 1, "crossCheck": None, "model": 0.95},
                    "sourceQuote": quote, "route": route, "routeReason": reason,
                })
            a = actions.get((s["title"], f["conceptId"]))
            if a:
                entry["reviewerAction"] = {"action": a[0], "value": a[1], "note": a[2], "at": at}
            elif entry["status"] == "found" and entry["route"] == "auto":
                entry["reviewerAction"] = {"action": "accepted_with_packet", "value": None, "note": "", "at": at}
            final = a[1] if a and a[0] == "corrected" else (None if a and a[0] == "not_present" else entry["value"])
            entry["finalValue"] = final
            entry["finalNormalizedValue"] = normalize(t, final, (c.get("field") or {}).get("values", [])).get("value") if final else None
            fields[f["conceptId"]] = entry
        docs.append({"sourceId": s["id"], "title": s["title"], "format": "text", "checks": [], "fields": fields})
    return {"type": "rjl.document-extraction.v1",
            "note": "Values are grounded in the frozen document text; page and bounding box come from the document layout (PDF text layer or OCR word boxes) and are fractions of the page from the top left. Confidence is measured, not the model's self-report alone. Restricted terms are never extracted.",
            "steps": [{"step": definition["steps"].index(step) + 1, "title": step["title"],
                       "release": {"name": definition["vocabulary"]["name"], "version": definition["vocabulary"]["version"]},
                       "threshold": step["extraction"]["threshold"], "method": "live (example proposals, no model called)",
                       "documents": docs, "refused": []}]}


def export(name, definition, files, review, actions=None, second=None):
    sources = []
    for fn in files:
        text = open(os.path.join(EX, "sources", fn), encoding="utf-8").read()
        sources.append({"id": uid(name + fn), "title": fn, "text": text})
    run = {"id": uid("run:" + name), "workflow_id": uid("wf:" + definition["title"]), "workspace_id": uid("workspace:example"),
           "user_id": PEOPLE["lead"], "mode": "live", "status": "accepted", "cursor": len(definition["steps"]),
           "sources": sources, "review": {**review, "separate": True, **({"second": second} if second else {})},
           "created_at": review["at"], "updated_at": review["at"]}
    doc = {"type": "rjl-workflow-evidence", "schemaVersion": 1,
           "example": "EXAMPLE export written for the RJL Decision Intelligence prototype in the shape of a Workflow Studio run evidence export. Not produced by a live run; no model was called.",
           "independentApproval": True, "externalWrites": False,
           "recordAuthority": "Workspace record exported and signed by RJL Workflow Studio. The signature shows the file is unchanged since export; it does not attest that the recorded work was correct.",
           "workflow": {"id": run["workflow_id"], "version": 1, "definition": definition},
           "run": run,
           "extraction": extraction_block(definition, sources, actions or {}, review["at"]) if files and actions is not None else {"type": "rjl.document-extraction.v1", "note": "", "steps": []},
           "integrity": None}
    with open(os.path.join(EX, "ws-export", name + ".json"), "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
        f.write("\n")
    return doc


if __name__ == "__main__":
    at1, at2 = "2026-11-23T16:10:00Z", "2026-11-27T11:30:00Z"
    millions = "Table heading states USD millions; the number of millions is recorded."
    export("run-1-evidence-extraction-a", DEF1,
           ["S02-data-roles-headcount.md", "S03-ai-use-case-inventory.md", "S04-data-domain-ownership-and-quality.md",
            "S05-data-and-ai-spend-2026.md", "S06-claims-operations-kpis.md"],
           {"decision": "accepted", "note": "Analysis plan approved. Conflict on distributed FTE recorded (HR includes contractors, finance does not).",
            "reviewer": PEOPLE["partner"], "at": at1},
           actions={
               ("S02-data-roles-headcount.md", "distributed_data_fte"): ("confirmed", None, "Stated twice in the document with the same value."),
               ("S05-data-and-ai-spend-2026.md", "data_ai_spend_total"): ("corrected", "31.4", millions),
               ("S05-data-and-ai-spend-2026.md", "distributed_team_spend"): ("corrected", "10.2", millions),
               ("S05-data-and-ai-spend-2026.md", "external_spend"): ("corrected", "3.8", millions),
               ("S06-claims-operations-kpis.md", "paid_claims_annual"): ("corrected", "1240", "Stated as $1,240M; the number of millions is recorded."),
           })
    export("run-2-evidence-extraction-b", DEF1,
           ["S01-sponsor-interview-notes.md", "S07-model-risk-memo.md", "S08-operating-model-options-workshop.md", "S09-planning-assumptions.md"],
           {"decision": "accepted", "note": "Interview notes, risk memo, workshop output and planning assumptions admitted.", "reviewer": PEOPLE["partner"], "at": at2},
           actions={})
    export("run-3-storyline-approval", DEF2, [],
           {"decision": "accepted", "note": "Storyline approved with the claim decisions recorded in the approved register.", "reviewer": PEOPLE["partner"], "at": "2026-12-07T17:00:00Z"})
    export("run-4-final-release", DEF3, [],
           {"decision": "accepted", "note": "Quality review complete; check report has no failures.", "reviewer": PEOPLE["quality"], "at": "2026-12-14T10:00:00Z"},
           second={"decision": "approve", "approver": PEOPLE["riskcomp"], "role": "Risk and compliance reviewer",
                   "note": "Example labelling and sharing restrictions verified.", "at": "2026-12-14T15:20:00Z"})
    print("wrote 4 example exports")
