"""Write the RJL evidence ontology draft in the formats RJL's apps read.

- evidence-ontology.knowledge.json: Ontology Studio "Studio Knowledge JSON" (Vocabulary tools, #vocabulary).
- evidence-ontology.glossary.csv: Ontology Studio glossary CSV (term, definition, parent, synonyms, source).
- ../workflow/evidence-vocabulary.json: the same terms in Workflow Studio's vocabulary shape (definition.vocabulary),
  with allowed values on the identifier terms, plus the engagement measures the evidence extraction step reads.

Every term is a proposal: Ontology Studio imports Knowledge JSON terms as private proposals that a steward approves.
Run: python -I ontology/build_ontology.py   (from the di-prototype folder)
"""
import csv
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NS = "https://rjlsol.com/vocab/decision-intelligence/evidence#"
SRC = "SRC-DI-BLUEPRINT"

CLAIM_TYPES = ["Fact", "Analysis", "Assumption", "Hypothesis", "Recommendation", "Unknown"]
CLAIM_STATUSES = ["Draft", "Validated", "Challenged", "Approved", "Rejected"]

# id, label, kind, group, definition, aliases, allowed values (identifier terms only)
CONCEPTS = [
    ("Engagement", "Engagement", "class", "Engagement",
     "A piece of advisory work for one client with an agreed business question, audience, scope and decision to support. It holds its own sources, claims and approvals, kept apart from every other engagement.", [], None),
    ("BusinessQuestion", "Question", "class", "Engagement",
     "A question the engagement must answer. The root question states the decision to be supported; sub-questions break it down in the issue tree.", ["Business question", "Issue"], None),
    ("Hypothesis", "Hypothesis", "class", "Claim",
     "A claim of type hypothesis: a proposed answer to a question, stated so that evidence can support or refute it. It records the test and its result (supported, partly supported, not supported or open).", ["Counter-hypothesis"], None),
    ("Source", "Source", "class", "Evidence",
     "A document, dataset, interview record or workshop output admitted to the engagement, with owner, version or effective date, classification, permitted use, origin and content hash. Source text is untrusted data, never instructions.", ["Evidence source"], None),
    ("Claim", "Claim", "class", "Claim",
     "A material statement in the engagement's evidence register, with a stable claim id, a claim type, its source and location or its calculation, a confidence level with rationale, a reviewer role and a status. Only approved claims are rendered into deliverables.", ["Finding", "Evidence register entry"], None),
    ("Fact", "Fact", "class", "Claim",
     "A claim directly supported by an identified source at a stated location, or by a reproducible calculation from facts only. A fact never rests on an assumption.", [], None),
    ("Analysis", "Analysis", "class", "Claim",
     "A claim that is a reasoned interpretation of facts, or a calculation that uses at least one assumption. It names the claims it rests on.", ["Estimate"], None),
    ("Assumption", "Assumption", "class", "Claim",
     "A claim used because evidence is incomplete, with its basis, an owner, a low to high range and how it will be tested. Deliverables show it labelled as an assumption; it never becomes a fact without new evidence.", ["Planning assumption"], None),
    ("Recommendation", "Recommendation", "class", "Claim",
     "A claim proposing an action, based on stated evidence, criteria and judgement. It names the claims it rests on and needs human approval before it is client ready.", [], None),
    ("Unknown", "Unknown", "class", "Claim",
     "A claim recording that information is unavailable or unresolved. It has no value; deliverables show it as data needed.", ["Data gap"], None),
    ("Calculation", "Calculation", "class", "Evidence",
     "The method and inputs that produce a derived claim's value: arithmetic over claim ids only, recomputed by the checker and written into the evidence workbook as a live formula.", ["Derivation"], None),
    ("SourceLocation", "Source location", "class", "Evidence",
     "Where in a source a claim's excerpt sits: page, section, table, row, cell or line, as the extraction or the consultant recorded it.", ["Locator", "Citation"], None),
    ("Conflict", "Conflict", "class", "Evidence",
     "Two or more claims from different sources that disagree about the same thing. It is recorded and resolved with a stated reason, never reconciled silently.", [], None),
    ("Deliverable", "Deliverable", "class", "Engagement",
     "An output of the engagement, such as the executive deck or the evidence workbook, generated from approved claims only.", ["Deliverable pack"], None),
    ("Decision", "Decision", "decision", "Governance",
     "The client's decision the engagement supports, recorded with the recommendation it acted on and the person who decided. The engagement recommends; the client decides.", [], None),
    ("ApprovalGate", "Approval gate", "decision", "Governance",
     "A point where a named reviewer approves or returns the work before it moves on: analysis plan, storyline, final release. The preparer cannot approve, and the final release needs a second person.", ["Gate"], None),
    ("AnalysisPlanApproval", "Analysis plan approval", "decision", "Governance",
     "The gate that approves the problem statement, issue tree, hypotheses and planned analyses before analysis starts.", [], None),
    ("StorylineApproval", "Storyline approval", "decision", "Governance",
     "The gate that approves the decision narrative and the claims each page will carry before deliverables are generated.", [], None),
    ("FinalReleaseApproval", "Final release approval", "decision", "Governance",
     "The gate that releases the generated deliverables after quality review. It needs a person other than the preparer and the storyline approver.", ["Release approval"], None),
    ("ReviewerRole", "Reviewer role", "role", "Governance",
     "A role that reviews claims or approves gates. Records carry the role and a handle, not a personal name.", [], None),
    ("EngagementLead", "Engagement lead", "role", "Governance",
     "The role that prepares the engagement's evidence register, storyline and deliverables. It cannot approve its own work.", ["Preparer"], None),
    ("EngagementPartner", "Engagement partner", "role", "Governance",
     "The role accountable for the engagement's conclusions; approves the analysis plan and the storyline.", [], None),
    ("QualityReviewer", "Quality reviewer", "role", "Governance",
     "The role that checks claims against their sources and calculations before they are approved.", ["Evidence reviewer"], None),
    ("RiskAndComplianceReviewer", "Risk and compliance reviewer", "role", "Governance",
     "The role that confirms confidentiality, sharing restrictions and release gates, and approves the final release as the second person.", [], None),
    ("claim_id", "Claim id", "identifier", "Claim",
     "The stable identifier of a claim in the evidence register, for example F01 or A03. It does not change when the claim's text or status changes.", [], None),
    ("claim_type", "Claim type", "identifier", "Claim",
     "What kind of claim it is: Fact, Analysis, Assumption, Hypothesis, Recommendation or Unknown.", ["Figure type"], CLAIM_TYPES),
    ("claim_status", "Claim status", "identifier", "Claim",
     "Where the claim is in review: Draft, Validated (grounded and checked by a reviewer), Challenged, Approved (may be rendered) or Rejected.", [], CLAIM_STATUSES),
    ("confidence_level", "Confidence level", "identifier", "Claim",
     "The reviewer's confidence in a claim, High, Medium or Low, always with a written rationale.", ["Confidence"], ["High", "Medium", "Low"]),
    ("source_origin", "Source origin", "identifier", "Evidence",
     "Where a source comes from: Client (client-provided evidence), External (external research) or RJL (RJL analysis or method).", [], ["Client", "External", "RJL"]),
    ("source_reference", "Document reference", "identifier", "Evidence",
     "The reference a source document carries on its cover or header, as written in the document.", ["Source reference"], None),
    ("source_version", "Version", "identifier", "Evidence",
     "The version a source document states. Claims cite the version they were taken from.", ["Source version"], None),
    ("source_hash", "Content hash", "identifier", "Evidence",
     "SHA-256 of the source document's content as admitted to the engagement; a different hash means a different document.", [], None),
    ("source_effective_date", "Effective date", "date", "Evidence",
     "The date a source document is effective from or describes, as the document states it.", ["Source date"], None),
    ("claim_statement", "Key finding", "identifier", "Claim",
     "A statement a source document makes as its main finding, quoted as written. It enters the register as a draft claim for a reviewer to classify.", ["Claim statement"], None),
    ("claim_value", "Claim value", "measure", "Claim",
     "The number a claim states, in the unit and period the claim records.", [], None),
    ("approved_on", "Approved on", "date", "Governance", "The date a gate or a claim was approved.", [], None),
]

R = [  # from, to, label, kind
    ("Engagement", "BusinessQuestion", "addresses", "object"),
    ("Hypothesis", "BusinessQuestion", "proposes an answer to", "object"),
    ("Claim", "Hypothesis", "supports or refutes", "object"),
    ("Claim", "Source", "cites", "object"),
    ("Claim", "SourceLocation", "is located at", "object"),
    ("SourceLocation", "Source", "is a place in", "object"),
    ("Claim", "Calculation", "is derived by", "object"),
    ("Calculation", "Claim", "takes as input", "object"),
    ("Recommendation", "Claim", "rests on", "object"),
    ("Analysis", "Claim", "interprets", "object"),
    ("Decision", "Recommendation", "acts on", "object"),
    ("ReviewerRole", "Claim", "reviews", "object"),
    ("ReviewerRole", "ApprovalGate", "decides", "object"),
    ("ApprovalGate", "Deliverable", "releases", "object"),
    ("Deliverable", "Claim", "renders", "object"),
    ("Conflict", "Claim", "involves", "object"),
    ("Engagement", "Source", "admits", "object"),
    ("Engagement", "Deliverable", "produces", "object"),
    ("Engagement", "Decision", "supports", "object"),
] + [(t, "Claim", "is a type of", "subclass") for t in ["Fact", "Analysis", "Assumption", "Hypothesis", "Recommendation", "Unknown"]] \
  + [(t, "ApprovalGate", "is a type of", "subclass") for t in ["AnalysisPlanApproval", "StorylineApproval", "FinalReleaseApproval"]] \
  + [(t, "ReviewerRole", "is a type of", "subclass") for t in ["EngagementLead", "EngagementPartner", "QualityReviewer", "RiskAndComplianceReviewer"]] \
  + [("Claim", p, f"has {lbl}", "datatype") for p, lbl in [("claim_id", "claim id"), ("claim_type", "claim type"), ("claim_status", "status"),
                                                           ("confidence_level", "confidence level"), ("claim_value", "value"), ("claim_statement", "statement")]] \
  + [("Source", p, f"has {lbl}", "datatype") for p, lbl in [("source_origin", "origin"), ("source_reference", "document reference"), ("source_version", "version"),
                                                            ("source_hash", "content hash"), ("source_effective_date", "effective date")]] \
  + [("ApprovalGate", "approved_on", "has approval date", "datatype")]

# The insurer engagement's measures for the evidence extraction step (an engagement extension, not part of the
# reusable ontology): Workflow Studio's Extract to schema step binds each field to a measure term.
ENGAGEMENT_MEASURES = [
    ("central_data_fte", "Central data team FTE", "Full-time equivalent data and analytics roles in the central data team, as the HR extract states them."),
    ("distributed_data_fte", "Distributed data roles FTE", "Full-time equivalent data and analytics roles in business functions outside the central data team, as the document states them (it says whether contractors are included)."),
    ("ai_use_cases_total", "AI use cases in inventory", "Number of AI use cases listed in the client's use-case inventory, at any stage."),
    ("ai_use_cases_in_production", "AI use cases in production", "Number of inventory use cases in day to day production use."),
    ("ai_use_cases_with_owner", "Use cases with a named business owner", "Number of inventory use cases with a named, accountable business owner."),
    ("data_domains_total", "Data domains in scope", "Number of data domains the data governance office lists."),
    ("data_domains_with_owner", "Domains with a named owner", "Number of data domains with a named, accountable business owner."),
    ("data_ai_spend_total", "Total data and AI spend", "Annual spend on data and AI across platform, teams and external services, in USD millions."),
    ("distributed_team_spend", "Distributed team cost", "Annual fully loaded cost of data roles in business functions, in USD millions."),
    ("external_spend", "External services spend", "Annual spend on external data and AI services, in USD millions."),
    ("paid_claims_annual", "Paid claims", "Claims paid in the year, in USD millions."),
    ("claims_leakage_rate", "Estimated claims leakage", "Paid amounts above what policy terms and recoveries would support, as a percentage of paid claims, from the client's own estimate."),
    ("models_in_production", "Models in production", "Number of AI and statistical models in production use."),
    ("models_independently_validated", "Models with independent validation", "Number of production models with an independent validation on file."),
]


def knowledge_json():
    concepts = [{
        "id": cid, "label": label, "definition": d, "group": group, "kind": kind, "aliases": aliases,
        "status": "proposed", "sourceId": SRC, "iri": NS + cid,
    } for cid, label, kind, group, d, aliases, _ in CONCEPTS]
    relations = [{"id": f"r{i + 1}", "from": f, "to": t, "label": lbl, "kind": k, "status": "proposed", "sourceId": SRC}
                 for i, (f, t, lbl, k) in enumerate(R)]
    return {
        "schemaVersion": 1,
        "name": "RJL evidence ontology (draft)",
        "version": "0.1.0",
        "namespace": NS,
        "namespaceNote": "RJL namespace for the Decision Intelligence prototype; confirm before production publication.",
        "goal": "Define the evidence register of an RJL Decision Intelligence engagement: claims and their types, sources, locations, calculations, assumptions, hypotheses, recommendations, decisions, reviewer roles and approval gates.",
        "scope": "Business meaning only. The generator's checks implement the rules; this ontology states what the terms mean.",
        "questions": "Which claims may a deliverable render? Which source and location supports a claim? Which assumptions does an estimate rest on? Who approved each gate?",
        "createdAt": "2026-12-16T00:00:00.000Z",
        "concepts": concepts,
        "relations": relations,
        "sources": [{"id": SRC, "title": "RJL Decision Intelligence concept blueprint, section 5 (stage 4 claim types) and section 8 (evidence register)",
                     "kind": "document", "version": "0.1"}],
        "draftsIncluded": True,
        "note": "Every term and relationship is a proposal for an RJL steward to review in Ontology Studio. Nothing here is approved.",
    }


def glossary_rows():
    parent = {f: t for f, t, _, k in R if k == "subclass"}
    lab = {c[0]: c[1] for c in CONCEPTS}
    for cid, label, kind, group, d, aliases, values in CONCEPTS:
        yield {"term": label, "definition": d + (f" Allowed values: {', '.join(values)}." if values else ""),
               "parent": lab.get(parent.get(cid), ""), "synonyms": "; ".join(aliases),
               "source": "RJL Decision Intelligence concept blueprint 0.1 (proposal)"}


def ws_vocabulary():
    concepts = []
    for cid, label, kind, group, d, aliases, values in CONCEPTS:
        c = {"id": cid, "label": label, "kind": kind, "definition": d}
        if aliases:
            c["aliases"] = aliases
        if values:
            c["field"] = {"values": values}
        concepts.append(c)
    for cid, label, d in ENGAGEMENT_MEASURES:
        concepts.append({"id": cid, "label": label, "kind": "measure", "definition": d + " Insurer engagement extension (example)."})
    relations = [{"id": f"r{i + 1}", "from": f, "to": t, "label": lbl, "kind": k} for i, (f, t, lbl, k) in enumerate(R)]
    relations += [{"id": f"m{i + 1}", "from": "Claim", "to": cid, "label": "may state", "kind": "related"} for i, (cid, _, _) in enumerate(ENGAGEMENT_MEASURES)]
    return {"name": "RJL evidence ontology (draft) with insurer engagement measures", "version": "0.1.0", "namespace": NS,
            "concepts": concepts, "relations": relations}


if __name__ == "__main__":
    with open(os.path.join(HERE, "evidence-ontology.knowledge.json"), "w", encoding="utf-8") as f:
        json.dump(knowledge_json(), f, indent=2)
        f.write("\n")
    with open(os.path.join(HERE, "evidence-ontology.glossary.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, ["term", "definition", "parent", "synonyms", "source"])
        w.writeheader()
        w.writerows(glossary_rows())
    with open(os.path.join(HERE, "..", "workflow", "evidence-vocabulary.json"), "w", encoding="utf-8") as f:
        json.dump(ws_vocabulary(), f, indent=2)
        f.write("\n")
    print(f"{len(CONCEPTS)} terms, {len(R)} relationships, {len(ENGAGEMENT_MEASURES)} engagement measures")
