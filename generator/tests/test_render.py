"""Deck and workbook rendering: RJL template, title placeholders, labels, draft stamp, traceability."""
import re

import pytest
from openpyxl import load_workbook
from pptx import Presentation

from conftest import EX
from rjl_di import pptx_render, xlsx_render


@pytest.fixture(scope="module")
def built(example_spec, tmp_path_factory):
    d = tmp_path_factory.mktemp("pack")
    deck, book = d / "deck.pptx", d / "book.xlsx"
    trace = pptx_render.render(example_spec, str(deck), EX)
    xlsx_render.render(example_spec, str(book), EX, trace)
    return Presentation(str(deck)), load_workbook(str(book)), trace


def all_text(slide):
    out = []
    for sh in slide.shapes:
        if sh.has_text_frame:
            out.append(sh.text_frame.text)
        if sh.has_table:
            out += [c.text for r in sh.table.rows for c in r.cells]
    return "\n".join(out)


def test_slide_count_and_layouts(built, example_spec):
    prs, _, _ = built
    assert 10 <= len(prs.slides) <= 14 == len(example_spec["slides"])
    assert prs.slides[0].slide_layout.name == "RJL Cover"
    assert all(s.slide_layout.name == "RJL Light" for s in list(prs.slides)[1:])


def test_every_slide_has_a_title_in_the_title_placeholder(built):
    prs, _, _ = built
    for s in prs.slides:
        assert s.shapes.title is not None and s.shapes.title.text_frame.text.strip()


def test_sources_and_notes_on_every_content_slide(built):
    prs, _, _ = built
    for s in list(prs.slides)[1:]:
        assert any(sh.name == "Sources" and sh.text_frame.text.startswith("Sources:") for sh in s.shapes)
        assert "all approved" in s.notes_slide.notes_text_frame.text


def test_charts_are_native_and_described(built):
    prs, _, _ = built
    charts = [sh for s in prs.slides for sh in s.shapes if sh.has_chart]
    assert len(charts) == 4
    assert all(sh._element.nvGraphicFramePr.cNvPr.get("descr") for sh in charts)


def test_assumptions_are_labelled(built):
    prs, _, _ = built
    text = all_text(prs.slides[10])
    for i in range(1, 9):
        assert f"ASSUMPTION A0{i}" in text
    est = all_text(prs.slides[9])  # value model: rests on assumptions
    assert "Estimate:" in est and "A01" in est


def test_example_label_everywhere_and_no_draft_when_released(built):
    prs, _, _ = built
    for s in list(prs.slides)[1:]:
        names = [sh.name for sh in s.shapes]
        assert "Example label" in names and "Draft stamp" not in names


def test_draft_stamp_until_final_release(spec, tmp_path):
    spec["approvals"] = [a for a in spec["approvals"] if a["gate"] != "final_release"]
    out = tmp_path / "draft.pptx"
    pptx_render.render(spec, str(out), EX)
    prs = Presentation(str(out))
    assert all(any(sh.name == "Draft stamp" for sh in s.shapes) for s in prs.slides)


def test_rejected_and_draft_claims_never_appear(built, example_spec):
    prs, _, _ = built
    deck_text = "\n".join(all_text(s) for s in prs.slides)
    for c in example_spec["claims"]:
        if c["status"] != "approved" and "{" not in c["text"] and len(c["text"]) > 30:
            assert c["text"] not in deck_text, c["id"]


def _scenario(claims, cid, key):
    from rjl_di.core import calc_inputs, safe_eval
    c = claims[cid]
    calc = (c.get("calculation") or {}).get("calc")
    if calc:
        return safe_eval(calc, {i: _scenario(claims, i, key) for i in calc_inputs(calc)})
    a = c.get("assumption") or {}
    return a[key] if c["type"] == "assumption" and a.get(key) is not None else c["value"]


def test_every_number_on_a_slide_traces_to_the_workbook(built, example_spec):
    from rjl_di.core import fmt
    prs, wb, trace = built
    claims = {c["id"]: c for c in example_spec["claims"]}
    traced = {}
    for num, _, cid in trace:
        if claims[cid].get("value") is not None:
            traced.setdefault(num, set()).add(fmt(claims[cid]["value"], claims[cid].get("format")))
        for k in ("low", "high"):  # assumption ranges: the Assumptions tab
            if (claims[cid].get("assumption") or {}).get(k) is not None:
                traced.setdefault(num, set()).add(fmt(claims[cid]["assumption"][k], claims[cid].get("format")))
        if (claims[cid].get("calculation") or {}).get("calc"):  # value ranges: the Scenario analysis tab
            for k in ("low", "high"):
                traced.setdefault(num, set()).add(fmt(_scenario(claims, cid, k), claims[cid].get("format")).lstrip("-"))
    reg = {r[0].value for r in wb["Claim and evidence register"].iter_rows(min_row=4)}
    assert {cid for _, _, cid in trace} <= reg
    for n, s in enumerate(prs.slides, start=1):
        if n == 1:
            continue
        body = "\n".join(sh.text_frame.text for sh in s.shapes if sh.has_text_frame and sh.name not in ("Sources", "Eyebrow"))
        for m in re.finditer(r"\$?\d+(?:,\d{3})*(?:\.\d+)?[%M]?", body):
            tok = m.group(0)
            if tok in traced.get(n, set()):
                continue
            # step numbers, ids (A01) and labelled periods are not figures
            assert re.fullmatch(r"\d{1,2}|20\d\d", tok) or body[max(0, m.start() - 1)].isalpha(), (n, tok)


def test_workbook_tabs(built):
    _, wb, _ = built
    assert wb.sheetnames == ["Executive summary", "Source inventory", "Calculations", "Claim and evidence register", "Assumptions",
                             "Scenario analysis", "Risks and dependencies", "Open questions", "Conflicts", "Review and approval log", "Slide trace"]
    assert str(wb["Executive summary"]["A1"].value).startswith("EXAMPLE MATERIAL")


def test_calculations_are_live_formulas(built, example_spec):
    _, wb, _ = built
    ws = wb["Calculations"]
    calc_ids = {c["id"] for c in example_spec["claims"] if (c.get("calculation") or {}).get("calc")}
    rows = {r[0].value: r[2] for r in ws.iter_rows(min_row=4)}
    assert calc_ids <= set(rows)
    assert all(rows[i].data_type == "f" for i in calc_ids)


def test_file_metadata_names_no_person(built):
    """The deck's core properties name RJL or the generator, never the person who last saved a file."""
    prs, _, _ = built
    cp = prs.core_properties
    assert cp.last_modified_by == "RJL"
    assert cp.author == "RJL Decision Intelligence generator"
    template = Presentation(str(pptx_render.TEMPLATE))
    assert template.core_properties.last_modified_by == "RJL"
    assert template.core_properties.author == "RJL Solutions"
