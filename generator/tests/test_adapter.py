"""The Workflow Studio connector: approved extraction and review exports in, generator spec out."""
import copy

import pytest

from conftest import EX, claim
from rjl_di import checks, ws_adapter


def test_exports_become_a_spec_that_passes(exports, overlay):
    spec, notes = ws_adapter.adapt(exports, overlay, EX, allow_unsigned=True)
    assert checks.check(spec, EX).ok
    f02 = claim(spec, "F02")
    assert f02["value"] == 81 and f02["location"].startswith("Line")
    assert f02["extracted"]["reviewer_action"] == "confirmed"
    assert f02["excerpt"] and f02["version"] == "1.2"
    assert claim(spec, "F22")["value"] == 31.4  # the reviewer's corrected value, not the raw "$31.4M"
    assert claim(spec, "F24")["value"] == pytest.approx(0.03)  # percent scaled to a fraction
    gates = [a["gate"] for a in spec["approvals"]]
    assert gates.count("final_release") == 2 and "storyline" in gates
    assert any(n.startswith("unsigned export accepted") for n in notes)


def test_key_findings_arrive_as_draft_claims(exports, overlay):
    spec, _ = ws_adapter.adapt(exports, overlay, EX, allow_unsigned=True)
    found = [c for c in spec["claims"] if c["id"].startswith("E")]
    assert found and all(c["status"] == "draft" and c["excerpt"] for c in found)


def test_unsigned_exports_refused_by_default(exports, overlay):
    with pytest.raises(ws_adapter.AdapterError, match="unsigned"):
        ws_adapter.adapt(exports, overlay, EX)


def test_cannot_approve_an_extracted_value_that_was_not_validated(exports, overlay):
    ex = copy.deepcopy(exports)
    ex[0]["run"]["review"]["separate"] = False  # the preparer reviewed their own extraction
    with pytest.raises(ws_adapter.AdapterError, match="not validated"):
        ws_adapter.adapt(ex, overlay, EX, allow_unsigned=True)


def test_changed_document_is_refused(exports, overlay):
    ex = copy.deepcopy(exports)
    ex[0]["run"]["sources"][0]["text"] += "\nA later edit."
    with pytest.raises(ws_adapter.AdapterError, match="hash mismatch"):
        ws_adapter.adapt(ex, overlay, EX, allow_unsigned=True)


def test_conflicting_values_become_an_open_conflict(exports, overlay):
    ov = copy.deepcopy(overlay)
    ov["conflict_resolutions"] = {}
    spec, notes = ws_adapter.adapt(exports, ov, EX, allow_unsigned=True)
    k = [x for x in spec["conflicts"] if set(x["claims"]) == {"F02", "F04"}]
    assert k and k[0]["status"] == "open"
    assert any("open conflict" in n for n in notes)


def test_final_release_needs_the_second_approval(exports, overlay):
    ex = copy.deepcopy(exports)
    del ex[3]["run"]["review"]["second"]
    spec, notes = ws_adapter.adapt(ex, overlay, EX, allow_unsigned=True)
    assert not checks.release_approved(spec)
    assert any("second approval" in n for n in notes)


def test_unknown_reviewer_is_refused(exports, overlay):
    ov = copy.deepcopy(overlay)
    del ov["people"]["ex-partner-01@example.org"]
    with pytest.raises(ws_adapter.AdapterError, match="people"):
        ws_adapter.adapt(exports, ov, EX, allow_unsigned=True)


def test_not_a_workflow_studio_export(exports, overlay):
    ex = copy.deepcopy(exports)
    ex[0]["type"] = "something-else"
    with pytest.raises(ws_adapter.AdapterError):
        ws_adapter.adapt(ex, overlay, EX, allow_unsigned=True)
