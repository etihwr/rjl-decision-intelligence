"""The three security fixes, each with its own tests."""
import os

import pytest
from openpyxl import Workbook, load_workbook

from conftest import EX, claim
from rjl_di import pptx_render, recheck, xlsx_render


# (a) text that starts with = + - @ is never written as a formula
@pytest.mark.parametrize("text", ["=HYPERLINK(\"https://example.org\",\"x\")", "+1+1", "-2+3", "@SUM(A1:A2)", "\t=1", "\r=1"])
def test_put_text_never_writes_a_formula(tmp_path, text):
    wb = Workbook()
    xlsx_render.put_text(wb.active, 1, 1, text)
    p = tmp_path / "t.xlsx"
    wb.save(p)
    cell = load_workbook(p).active.cell(1, 1)
    assert cell.data_type == "s"
    assert cell.value == text
    assert cell.quotePrefix


def test_hostile_text_in_a_claim_stays_text(spec, tmp_path):
    c = claim(spec, "F40")  # a rejected claim: not on a slide, but in the register
    c["text"] = "=HYPERLINK(\"https://attacker.example\",\"click\")"
    c["review_note"] = "@SUM(1+1)"
    out = tmp_path / "w.xlsx"
    xlsx_render.render(spec, str(out), EX)
    ws = load_workbook(out)["Claim and evidence register"]
    row = next(r for r in ws.iter_rows(min_row=4) if r[0].value == "F40")
    assert row[3].data_type == "s" and row[3].value.startswith("=HYPERLINK")
    formulas = [c.value for r in ws.iter_rows(min_row=4) for c in r if c.data_type == "f"]
    assert all(f.startswith("=Calculations!") for f in formulas)


def test_formula_writer_refuses_function_calls(tmp_path):
    wb = Workbook()
    with pytest.raises(ValueError):
        xlsx_render.put_formula(wb.active, 1, 1, "=WEBSERVICE(\"https://example.org\")")


# (b) a spec that fails the checker is never rendered
def test_render_refuses_a_failed_spec(spec, tmp_path):
    claim(spec, "N31")["status"] = "challenged"  # on the executive summary
    deck, book = tmp_path / "d.pptx", tmp_path / "w.xlsx"
    with pytest.raises(pptx_render.RenderRefused) as e:
        pptx_render.render(spec, str(deck), EX)
    assert "ST-01" in str(e.value)
    with pytest.raises(pptx_render.RenderRefused):
        xlsx_render.render(spec, str(book), EX)
    assert not deck.exists() and not book.exists()


def test_renderer_guards_approved_only_even_without_checker(spec):
    r = pptx_render.DeckRenderer(spec, EX)
    r.claims["N31"] = dict(r.claims["N31"], status="draft")
    with pytest.raises(pptx_render.RenderRefused):
        r.text("N31")


# (c) re-checks never open file:// or local paths
@pytest.mark.parametrize("url", [
    "file:///etc/passwd", "/etc/passwd", "sources/S01-sponsor-interview-notes.md", "http://example.org/page",
    "ftp://example.org/x", "https://localhost/x", "https://127.0.0.1/x", "https://10.0.0.8/x", "https://169.254.169.254/latest/meta-data",
    "https://[::1]/x", "https://192.168.1.10/x", "https://intranet.local/x", "https://user:pw@example.org/x", "data:text/plain,hello", "",
])
def test_recheck_refuses_local_and_private_targets(url):
    with pytest.raises(recheck.RecheckRefused):
        recheck.assert_public_https(url, resolve=lambda h: {"93.184.216.34"})


def test_recheck_refuses_a_public_name_that_resolves_privately():
    with pytest.raises(recheck.RecheckRefused):
        recheck.assert_public_https("https://looks-public.example.org/x", resolve=lambda h: {"10.1.2.3"})


def test_recheck_allows_public_https():
    assert recheck.assert_public_https("https://www.example.org/report", resolve=lambda h: {"93.184.216.34"})


def test_recheck_reports_refusal_without_fetching(spec):
    s = spec["sources"][0]
    s["url"] = "file:///etc/passwd"
    calls = []

    def fetch(url):
        calls.append(url)
        recheck.assert_public_https(url)
        return ""
    rows = recheck.recheck(spec, fetch=fetch)
    assert rows and all(r["result"].startswith("refused") for r in rows if r["source"] == s["id"])


def test_fetch_text_refuses_file_url_before_any_io():
    with pytest.raises(recheck.RecheckRefused):
        recheck.fetch_text("file:///etc/hostname")


def test_calc_with_a_function_is_never_written_as_a_formula():
    from rjl_di.core import CalcError, excel_formula, safe_eval
    for calc in ('HYPERLINK("https://example.org")', "F01 + WEBSERVICE(1)", "__import__('os')"):
        with pytest.raises(CalcError):
            safe_eval(calc, {"F01": 1})
        with pytest.raises(CalcError):
            excel_formula(calc, {"F01": "C4"})
