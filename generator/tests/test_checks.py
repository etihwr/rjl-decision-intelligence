"""Checker rules: evidence, calculations, claim types, approved-only, numbers, separation of duties."""
from conftest import EX, claim
from rjl_di import checks


def rules(spec):
    return {f.rule for f in checks.check(spec, EX).failures}


def test_example_passes_with_no_findings(spec):
    r = checks.check(spec, EX)
    assert r.ok and not r.findings


def test_calculation_must_recompute(spec):
    claim(spec, "N17")["value"] = 9.9
    assert "CALC-01" in rules(spec)


def test_method_text_holds_no_numbers(spec):
    claim(spec, "N15")["calculation"]["method"] = "Platform 4.5 plus change 2.0"
    assert "CALC-02" in rules(spec)


def test_fact_cannot_rest_on_assumption(spec):
    claim(spec, "N15")["type"] = "fact"
    assert "CALC-03" in rules(spec)


def test_excerpt_must_be_in_the_source(spec):
    claim(spec, "F10")["excerpt"] = "| Policy | Yes | 99% |"
    assert {"EV-02", "V-01"} & rules(spec)


def test_changed_source_file_is_caught(spec):
    spec["sources"][0]["sha256"] = "0" * 64
    assert "EV-02" in rules(spec)


def test_claim_version_must_match_register(spec):
    claim(spec, "F10")["version"] = "2.9"
    assert "EV-03" in rules(spec)


def test_only_approved_claims_render(spec):
    claim(spec, "A01")["status"] = "validated"  # input to the value model on several slides
    assert "ST-01" in rules(spec)


def test_number_in_slide_text_must_be_a_claim(spec):
    claim(spec, "N44")["text"] = "68% of Corvane's data roles sit in business functions"
    assert "NUM-01" in rules(spec)


def test_preparer_cannot_approve(spec):
    claim(spec, "F10")["reviewer"] = dict(spec["engagement"]["prepared_by"])
    assert "SOD-01" in rules(spec)


def test_final_release_needs_other_people_than_storyline(spec):
    story = next(a for a in spec["approvals"] if a["gate"] == "storyline")
    for a in spec["approvals"]:
        if a["gate"] == "final_release":
            a["reviewer"] = dict(story["reviewer"])
    assert {"SOD-02", "SOD-03"} <= rules(spec)


def test_waterfall_must_reconcile(spec):
    s = next(s for s in spec["slides"] if s["id"] == "s10")
    s["steps"] = [x for x in s["steps"] if x["label"] != "New hub roles"]
    assert "WF-01" in rules(spec)


def test_assumption_needs_owner_and_test(spec):
    del claim(spec, "A03")["assumption"]
    assert "AS-01" in rules(spec)


def test_example_must_say_example(spec):
    spec["deck"]["footer"] = "RJL Decision Intelligence"
    assert "EX-01" in rules(spec)


def test_schema_rejects_unknown_claim_type(spec):
    claim(spec, "F10")["type"] = "opinion"
    assert "SCHEMA" in rules(spec)
