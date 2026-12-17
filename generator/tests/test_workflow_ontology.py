"""Structural checks of the engagement template and the evidence ontology against the formats they target.

Mirrors the main constraints of Workflow Studio's definition contract (src/lib/workflow-contract.ts, read only) and
Ontology Studio's Knowledge JSON import (dist/vocabulary.js). The real zod validation runs in Workflow Studio's own
tests (tests/decision-intelligence-templates.test.ts there), on copies of these files bundled as built-in templates.
"""
import glob
import json
import os
import re

import pytest

from conftest import ROOT

KINDS = {"extract", "draft", "review", "engine_tool", "policy_decision", "extract_schema", "compare", "template_fill", "model_call", "redact", "privilege"}
TERM_KINDS = {"class", "policy", "identifier", "measure", "date", "role", "activity", "event", "decision", "codelist"}
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
DEFS = sorted(glob.glob(os.path.join(ROOT, "workflow", "definitions", "*.json")))


def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


@pytest.mark.parametrize("path", DEFS)
def test_definition_contract(path):
    d = load(path)
    assert len(d["title"]) <= 140 and len(d["purpose"]) <= 2000 and len(d["output"]) <= 1000 and len(d["rules"]) <= 3000
    assert 2 <= len(d["steps"]) <= 8
    assert d["reviewerPolicy"] == "named"  # high risk requires a named reviewer
    assert d["light"]["riskTier"] == "high" and len(d["light"]["evidence"]) <= 12 and len(d["light"]["requirements"]) <= 8
    concepts = {c["id"]: c for c in d["vocabulary"]["concepts"]}
    assert len(concepts) <= 100 and len(d["vocabulary"]["relations"]) <= 300
    ids = [s["id"] for s in d["steps"]]
    assert len(set(ids)) == len(ids)
    for s in d["steps"]:
        assert UUID.match(s["id"]) and s["kind"] in KINDS
        assert len(s["title"]) <= 100 and len(s["instruction"]) <= 2000
        if s["kind"] == "extract_schema":
            fields = s["extraction"]["fields"]
            assert 1 <= len(fields) <= 20 and 0.5 <= s["extraction"]["threshold"] <= 0.99
            for f in fields:
                assert UUID.match(f["id"]) and f["conceptId"] in concepts and len(f.get("hint", "")) <= 300
        if s["kind"] == "template_fill":
            t = s["template"]
            assert len(t["text"]) <= 12000 and t["approvedBy"] and t["approvedOn"]
            for slot in t["slots"]:
                assert "{{%d}}" % slot["n"] in t["text"] and 1 <= slot["step"] <= 7
    assert d["steps"][-1]["kind"] == "review"


def test_the_three_workflows_name_their_links_and_keep_their_title_prefixes():
    # The adapter finds each gate by title prefix (GATE_BY_WORKFLOW), and each purpose says which workflow follows.
    titles = [load(p)["title"] for p in DEFS]
    assert [t.split(":")[0] for t in titles] == ["Decision Intelligence 1", "Decision Intelligence 2", "Decision Intelligence 3"]
    purposes = [load(p)["purpose"] for p in DEFS]
    assert "First of three linked workflows" in purposes[0] and "Decision Intelligence 2" in purposes[0]
    assert "Second of three linked workflows" in purposes[1] and "Decision Intelligence 1" in purposes[1] and "Decision Intelligence 3" in purposes[1]
    assert "Third of three linked workflows" in purposes[2] and "Decision Intelligence 2" in purposes[2]


def test_extraction_covers_the_evidence_register_fields():
    d = load(DEFS[0])
    step = next(s for s in d["steps"] if s["kind"] == "extract_schema")
    concepts = {f["conceptId"] for f in step["extraction"]["fields"]}
    assert {"claim_statement", "claim_type", "source_reference", "source_version", "source_effective_date"} <= concepts
    # extracted values x documents stay inside Workflow Studio's limit
    assert len(step["extraction"]["fields"]) * 5 <= 200


def test_final_release_has_a_named_second_approval():
    d = load(DEFS[-1])
    assert d["secondApproval"]["role"] == "Risk and compliance reviewer" and d["secondApproval"]["when"] == "always"
    assert any(s["kind"] == "template_fill" and "generate the deliverable pack" in s["title"] for s in d["steps"])


def test_ontology_knowledge_json_is_importable_shape():
    k = load(os.path.join(ROOT, "ontology", "evidence-ontology.knowledge.json"))
    assert k["schemaVersion"] == 1 and "type" not in k and k["namespace"].endswith(("#", "/"))
    ids = {c["id"] for c in k["concepts"]}
    assert {"Engagement", "BusinessQuestion", "Hypothesis", "Source", "Claim", "Assumption", "Calculation", "Recommendation", "Decision", "ReviewerRole"} <= ids
    for c in k["concepts"]:
        assert c["status"] == "proposed" and c["kind"] in TERM_KINDS and c["definition"]
    for r in k["relations"]:
        assert r["status"] == "proposed" and r["from"] in ids and r["to"] in ids and r["from"] != r["to"]
