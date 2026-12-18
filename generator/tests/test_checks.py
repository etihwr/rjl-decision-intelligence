"""Checker rules: one or more negative tests per rule id, and a meta-test that every rule id in checks.py has one.

Each test marked with @triggers changes one thing in a copy of the clean example spec; the decorator then runs the
checker and asserts that the named rule fires with the expected severity. The meta-test reads the rule ids from
checks.py's source, so a new rule without a negative test fails the suite.
"""
import ast
import copy
import functools
import inspect
import os
import re

from conftest import EX, ROOT, claim
from rjl_di import checks

NEGATIVE = {}  # rule id -> names of the tests that make it fire


def triggers(rule, severity="fail"):
    def deco(fn):
        @functools.wraps(fn)
        def test(spec):
            fn(spec)
            hits = [f for f in checks.check(spec, EX).findings if f.rule == rule]
            assert hits, f"{rule} did not fire"
            assert any(f.severity == severity for f in hits), f"{rule} fired as {[f.severity for f in hits]}, expected {severity}"
        test.__signature__ = inspect.Signature([inspect.Parameter("spec", inspect.Parameter.POSITIONAL_OR_KEYWORD)])
        NEGATIVE.setdefault(rule, []).append(fn.__name__)
        return test
    return deco


def rule_ids():
    """Every rule id the checker can report: the first argument of each r.add(...) call in checks.py."""
    with open(checks.__file__, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    return {n.args[0].value for n in ast.walk(tree)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "add"
            and n.args and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str)}


def findings(spec):
    return {f.rule for f in checks.check(spec, EX).findings}


def slide(spec, sid):
    return next(s for s in spec["slides"] if s["id"] == sid)


def approval(spec, gate):
    return next(a for a in spec["approvals"] if a["gate"] == gate)


# ---------- the clean example ----------
def test_example_passes_with_no_findings(spec):
    r = checks.check(spec, EX)
    assert r.ok and not r.findings


# ---------- schema and identity ----------
@triggers("SCHEMA")
def test_schema_rejects_unknown_claim_type(spec):
    claim(spec, "F10")["type"] = "opinion"


@triggers("ID-01")
def test_duplicate_claim_id(spec):
    spec["claims"].append(copy.deepcopy(claim(spec, "F10")))


@triggers("ID-01")
def test_duplicate_slide_id(spec):
    spec["slides"][2]["id"] = spec["slides"][1]["id"]


@triggers("REF-01")
def test_text_names_unknown_claim(spec):
    claim(spec, "N44")["text"] += " {Z99}"


@triggers("REF-01")
def test_basis_names_unknown_claim(spec):
    claim(spec, "R10")["basis"].append("Z98")


@triggers("REF-01")
def test_slide_names_unknown_risk(spec):
    slide(spec, "s13")["risks"].append("X99")


@triggers("TOK-01")
def test_token_without_a_value(spec):
    claim(spec, "N44")["text"] += " ({E01})"  # E01 is an unclassified key finding with no value


# ---------- evidence ----------
@triggers("EV-01")
def test_sourced_fact_needs_its_location(spec):
    claim(spec, "F10")["location"] = ""


@triggers("EV-01")
def test_fact_needs_a_source_or_a_calculation(spec):
    del claim(spec, "F10")["source_id"]


@triggers("EV-02")
def test_changed_source_file_is_caught(spec):
    spec["sources"][0]["sha256"] = "0" * 64


@triggers("EV-02")
def test_excerpt_must_be_in_the_source(spec):
    claim(spec, "F10")["excerpt"] = "| Policy | Yes | 99% |"


def test_source_path_cannot_leave_the_engagement_folder(spec, tmp_path):
    src = spec["sources"][0]
    original = src["path"]
    src["path"] = "../../README.md"
    assert "SCHEMA" in findings(spec)  # the schema refuses ".." outright
    src["path"] = "link/" + os.path.basename(original)
    (tmp_path / "link").symlink_to(os.path.join(EX, "sources"))  # a link that leads out of the folder
    hits = [f for f in checks.check(spec, str(tmp_path)).findings if f.rule == "EV-02" and f.where == src["id"]]
    assert any("leaves the engagement folder" in f.message for f in hits)


@triggers("EV-02", severity="warn")
def test_client_source_without_a_file_is_flagged(spec):
    s = spec["sources"][0]
    s.pop("path", None)
    s["origin"] = "client"


@triggers("EV-03")
def test_claim_version_must_match_register(spec):
    claim(spec, "F10")["version"] = "2.9"


@triggers("V-01")
def test_value_must_be_in_its_excerpt(spec):
    claim(spec, "F10")["value"] = 0.123


# ---------- calculations ----------
@triggers("CALC-01")
def test_calculation_must_recompute(spec):
    claim(spec, "N17")["value"] = 9.9


@triggers("CALC-01")
def test_calculation_must_be_arithmetic(spec):
    claim(spec, "N17")["calculation"]["calc"] = "__import__('os')"


@triggers("CALC-02")
def test_method_text_holds_no_numbers(spec):
    claim(spec, "N15")["calculation"]["method"] = "Platform 4.5 plus change 2.0"


@triggers("CALC-03")
def test_fact_cannot_rest_on_assumption(spec):
    claim(spec, "N15")["type"] = "fact"



@triggers("AS-02")
def test_assumption_relabelled_as_fact_with_its_block(spec):
    claim(spec, "A01")["type"] = "fact"


@triggers("AS-02")
def test_assumption_relabelled_as_fact_without_its_block(spec):
    a = claim(spec, "A01")
    a["type"] = "fact"
    del a["assumption"]


@triggers("AS-02", "warn")
def test_fact_from_unmarked_assumptions_source_warns(spec):
    next(s for s in spec["sources"] if s["id"] == "S09").pop("assumptions_only", None)
    a = claim(spec, "A01")
    a["type"] = "fact"
    del a["assumption"]

# ---------- claim types ----------
@triggers("AS-01")
def test_assumption_needs_owner_and_test(spec):
    del claim(spec, "A03")["assumption"]


@triggers("AS-01")
def test_assumption_value_inside_its_range(spec):
    a = claim(spec, "A03")
    a["assumption"]["high"] = a["value"] - 0.0001
    a["assumption"]["low"] = a["value"] - 0.0002


@triggers("HY-01")
def test_hypothesis_needs_its_test_and_result(spec):
    del claim(spec, "H01")["hypothesis"]


@triggers("RC-01")
def test_recommendation_needs_a_basis(spec):
    claim(spec, "R10")["basis"] = []


@triggers("UK-01")
def test_unknown_has_no_value(spec):
    claim(spec, "U01")["value"] = 3.0


@triggers("TT-01")
def test_action_title_cannot_be_an_assumption(spec):
    slide(spec, "s5")["title"] = "A01"


# ---------- approved only ----------
@triggers("ST-01")
def test_only_approved_claims_render(spec):
    claim(spec, "A01")["status"] = "validated"  # input to the value model on several slides


@triggers("ST-03", severity="warn")
def test_resting_on_a_rejected_claim_is_flagged(spec):
    claim(spec, "R25")["basis"].append("F40")  # F40 is the rejected interview estimate


# ---------- numbers ----------
@triggers("NUM-01")
def test_number_in_slide_text_must_be_a_claim(spec):
    claim(spec, "N44")["text"] = "68% of Corvane's data roles sit in business functions"


@triggers("NUM-02", severity="warn")
def test_number_word_on_a_slide_is_flagged(spec):
    claim(spec, "N44")["text"] = "Two thirds of Corvane's data roles sit in business functions"


def test_number_word_exemptions_do_not_fire(spec):
    # "one-time", "without one", calendar quarters and the engagement horizon ("Three years") are not quantities
    claim(spec, "N44")["text"] = ("A one-time cost in the third quarter, without one new platform, "
                                  "pays back within three years")
    assert "NUM-02" not in findings(spec)


def test_number_word_outside_the_exemptions_still_fires(spec):
    claim(spec, "N44")["text"] = "A one-time cost in the third quarter pays back within five years"
    assert "NUM-02" in findings(spec)


# ---------- units ----------
@triggers("UNIT-01")
def test_dollar_millions_never_shown_as_a_percentage(spec):
    claim(spec, "F22")["format"] = "pct0"  # unit $M


@triggers("UNIT-01")
def test_percentage_never_shown_as_dollar_millions(spec):
    claim(spec, "F10")["format"] = "usd_m1"  # unit %


@triggers("UNIT-01")
def test_one_chart_one_unit(spec):
    slide(spec, "s6")["points"][0]["claim"] = "F22"  # $M among quality percentages


@triggers("UNIT-01")
def test_chart_label_names_the_plotted_unit(spec):
    slide(spec, "s6")["unit_label"] = "Quality checks meeting target, $M"


def test_a_share_computed_from_dollar_figures_may_be_a_percentage(spec):
    c = claim(spec, "F10")
    c.pop("unit", None)  # no stated unit: a ratio of two $M figures is a legitimate percentage
    assert "UNIT-01" not in findings(spec)


# ---------- waterfalls and conflicts ----------
@triggers("WF-01")
def test_waterfall_must_reconcile(spec):
    s = slide(spec, "s10")
    s["steps"] = [x for x in s["steps"] if x["label"] != "New hub roles"]


@triggers("WF-01")
def test_waterfall_ends_with_one_total(spec):
    s = slide(spec, "s7")
    s["steps"][0]["total"] = True


@triggers("CF-01")
def test_resolved_conflict_needs_its_resolution(spec):
    del next(k for k in spec["conflicts"] if k["id"] == "K02")["resolution"]


@triggers("CF-02", severity="warn")
def test_open_conflict_on_a_slide_is_flagged(spec):
    spec["conflicts"].append({"id": "K09", "claims": ["F10", "F11"], "description": "Two quality figures disagree.",
                              "status": "open", "owner": "Engagement lead"})


# ---------- approvals and separation of duties ----------
@triggers("SOD-01")
def test_preparer_cannot_approve(spec):
    claim(spec, "F10")["reviewer"] = dict(spec["engagement"]["prepared_by"])


@triggers("SOD-01")
def test_preparer_cannot_approve_a_gate(spec):
    approval(spec, "storyline")["reviewer"] = dict(spec["engagement"]["prepared_by"])


@triggers("SOD-02")
def test_final_release_needs_other_people_than_storyline(spec):
    story = approval(spec, "storyline")
    for a in spec["approvals"]:
        if a["gate"] == "final_release":
            a["reviewer"] = dict(story["reviewer"])


@triggers("SOD-03")
def test_final_release_needs_a_named_second_approver(spec):
    first = [a for a in spec["approvals"] if a["gate"] == "final_release"]
    first[1]["reviewer"] = dict(first[0]["reviewer"])


@triggers("AP-01")
def test_gates_in_order(spec):
    approval(spec, "storyline")["on"] = "2030-01-01"  # after the final release


@triggers("AP-02", severity="warn")
def test_storyline_not_approved_is_flagged(spec):
    spec["approvals"] = [a for a in spec["approvals"] if a["gate"] != "storyline"]


@triggers("EX-01")
def test_example_must_say_example(spec):
    spec["deck"]["footer"] = "RJL Decision Intelligence"


# ---------- meta ----------
def test_every_rule_has_a_negative_test():
    missing = sorted(rule_ids() - set(NEGATIVE))
    assert not missing, f"rules with no negative test: {missing}"
    assert not set(NEGATIVE) - rule_ids(), "a negative test names a rule the checker does not have"


def test_documented_rule_count_is_true():
    n = len(rule_ids())
    with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
        said = re.findall(r"(\d+)-rule checker", f.read())
    assert said and all(int(x) == n for x in said), f"README says {said}, checks.py has {n} rule ids"
