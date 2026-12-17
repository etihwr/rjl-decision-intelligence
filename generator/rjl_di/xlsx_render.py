"""Write the evidence workbook for a checked deliverable spec.

RJL-owned. The pattern of live formulas for calculated claims is adapted from upstream renderer/xlsx_render.py (MIT,
see NOTICE.md). Security: every text cell goes through put_text, which stores it as a string and sets the quote
prefix when it starts with = + - @ (or a tab or carriage return), so text from a document or a reviewer can never
become a formula. Only put_formula writes formulas, and only from calcs that passed the safe evaluator.
"""
import os
import re

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .checks import calc_chain, check, release_approved
from .core import RJL, CalcError, calc_inputs, excel_format, excel_formula, render_text, safe_eval
from .pptx_render import RenderRefused

RISKY = ("=", "+", "-", "@", "\t", "\r")
HEAD_FILL = PatternFill("solid", fgColor=RJL["navy"])
BANNER_FILL = PatternFill("solid", fgColor=RJL["amber_bg"])
INPUT_FONT = Font(name="Calibri", color="0000FF")  # inputs blue, formulas black (financial model convention)
WRAP = Alignment(wrap_text=True, vertical="top")


def put_text(ws, row, col, value):
    """Write text that can never be read as a formula."""
    cell = ws.cell(row=row, column=col)
    if value is None:
        return cell
    s = str(value)
    cell.value = s
    cell.data_type = "s"
    if s.startswith(RISKY):
        cell.quotePrefix = True
    cell.alignment = WRAP
    return cell


def put_number(ws, row, col, value, fmt_code=None, is_input=False):
    cell = ws.cell(row=row, column=col)
    cell.value = value
    if fmt_code:
        cell.number_format = excel_format(fmt_code)
    if is_input:
        cell.font = INPUT_FONT
    return cell


def put_formula(ws, row, col, formula, fmt_code=None):
    if not formula.startswith("=") or re.search(r"[A-Za-z]{2,}\(", formula.replace("COUNTIF(", "").replace("COUNTA(", "").replace("SUM(", "")):
        raise CalcError(f"refusing formula {formula!r}")
    cell = ws.cell(row=row, column=col)
    cell.value = formula
    if fmt_code:
        cell.number_format = excel_format(fmt_code)
    return cell


class Sheet:
    def __init__(self, wb, title, headers, widths, banner, first=False):
        self.ws = wb.active if first else wb.create_sheet()
        self.ws.title = title
        put_text(self.ws, 1, 1, banner).font = Font(name="Calibri", bold=True, color=RJL["amber_ink"])
        for c in range(1, max(len(headers), 1) + 1):
            self.ws.cell(row=1, column=c).fill = BANNER_FILL
        for i, (h, w) in enumerate(zip(headers, widths), start=1):
            cell = put_text(self.ws, 3, i, h)
            cell.font = Font(name="Calibri", bold=True, color="FFFFFF")
            cell.fill = HEAD_FILL
            self.ws.column_dimensions[get_column_letter(i)].width = w
        self.ws.freeze_panes = "B4"
        self.row = 4

    def add(self, values):
        """values: list of str | (number, fmt[, is_input]) | ("=formula", fmt) | None."""
        for i, v in enumerate(values, start=1):
            if isinstance(v, tuple):
                if isinstance(v[0], str) and v[0].startswith("="):
                    put_formula(self.ws, self.row, i, v[0], v[1] if len(v) > 1 else None)
                else:
                    put_number(self.ws, self.row, i, v[0], v[1] if len(v) > 1 else None, len(v) > 2 and v[2])
            elif isinstance(v, (int, float)) and not isinstance(v, bool):
                put_number(self.ws, self.row, i, v)
            else:
                put_text(self.ws, self.row, i, v)
        self.row += 1
        return self.row - 1


def _order_calcs(claims):
    done, order = set(), []

    def visit(cid):
        if cid in done:
            return
        done.add(cid)
        for i in calc_inputs((claims[cid].get("calculation") or {}).get("calc")):
            visit(i)
        if (claims[cid].get("calculation") or {}).get("calc"):
            order.append(cid)
    for cid in claims:
        if (claims[cid].get("calculation") or {}).get("calc"):
            visit(cid)
    return order


def render(spec, out_path, base_dir=None, trace=None):
    result = check(spec, base_dir)
    if not result.ok:
        raise RenderRefused("the spec failed the checker; nothing was rendered:\n" + result.report())
    claims = {c["id"]: c for c in spec["claims"]}
    eng = spec["engagement"]
    released = release_approved(spec)
    banner = ("EXAMPLE MATERIAL: invented company, example figures, not client results. " if eng["example"] else "") + \
             ("Final release approved." if released else "DRAFT: final release not approved.")
    wb = Workbook()

    # ---- Executive summary (filled last for the counts) ----
    ex = Sheet(wb, "Executive summary", ["Item", "Value"], [34, 110], banner, first=True)

    # ---- Source inventory ----
    src = Sheet(wb, "Source inventory", ["Source", "Title", "Origin", "Kind", "Owner", "Version", "Effective date", "Classification",
                                          "Permitted use", "Path", "SHA-256", "URL"], [8, 40, 9, 22, 30, 9, 13, 20, 24, 40, 66, 30], banner)
    for s in spec["sources"]:
        src.add([s["id"], s["title"], s["origin"], s.get("kind"), s.get("owner"), s.get("version"), s.get("effective_date"),
                 s.get("classification"), s.get("permitted_use"), s.get("path"), s.get("sha256"), s.get("url")])

    # ---- Calculations: inputs then calculated claims, with live formulas ----
    calc = Sheet(wb, "Calculations", ["Claim", "What it is", "Value", "Type", "Status", "Calculation", "Method", "Source"],
                 [8, 60, 14, 14, 11, 22, 50, 9], banner)
    order = _order_calcs(claims)
    inputs = []
    for cid in order:
        for i in calc_inputs(claims[cid]["calculation"]["calc"]):
            if not (claims[i].get("calculation") or {}).get("calc") and i not in inputs:
                inputs.append(i)
    cell_of = {}
    put_text(calc.ws, 2, 1, "Inputs are blue and come from the claim and evidence register; calculated values are live formulas.")
    for k, cid in enumerate(inputs + order):
        cell_of[cid] = f"C{calc.row + k}"
    for cid in inputs:
        c = claims[cid]
        calc.add([cid, render_text(c["text"], claims), (c["value"], c.get("format"), True), c["type"], c["status"], None, None, c.get("source_id")])
    for cid in order:
        c = claims[cid]
        f = excel_formula(c["calculation"]["calc"], cell_of)
        calc.add([cid, render_text(c["text"], claims), (f, c.get("format")), c["type"], c["status"], c["calculation"]["calc"], c["calculation"]["method"], None])

    # ---- Claim and evidence register ----
    reg = Sheet(wb, "Claim and evidence register",
                ["Claim", "Type", "Status", "Claim text", "Value", "Unit", "Period", "Source", "Location", "Version", "Excerpt", "Calculation",
                 "Rests on assumptions", "Confidence", "Confidence rationale", "Reviewer role", "Reviewer", "Reviewed on", "Review note",
                 "Extracted in Workflow Studio run", "Value proposed", "Value after review", "Reviewer action", "On slides"],
                [8, 13, 11, 60, 13, 7, 16, 8, 26, 8, 50, 18, 16, 10, 40, 22, 15, 12, 30, 38, 14, 14, 18, 12], banner)
    slides_of = {}
    for num, sid, cid in trace or []:
        slides_of.setdefault(cid, []).append(str(num))
    reg_row = {}
    for c in spec["claims"]:
        cid = c["id"]
        if cid in cell_of:
            value = (f"=Calculations!{cell_of[cid]}", c.get("format"))
        elif c.get("value") is not None:
            value = (c["value"], c.get("format"), True)
        else:
            value = None
        asm = sorted(i for i in calc_chain(cid, claims) if claims[i]["type"] == "assumption")
        x = c.get("extracted") or {}
        reg_row[cid] = reg.add([cid, c["type"], c["status"], render_text(c["text"], claims) if all(
            claims.get(t, {}).get("value") is not None for t in re.findall(r"\{([A-Z]{1,3}\d{1,3})\}", c["text"])) else c["text"],
            value, c.get("unit"), c.get("period"), c.get("source_id"), c.get("location"), c.get("version"), c.get("excerpt"),
            (c.get("calculation") or {}).get("calc"), ", ".join(asm), c["confidence"]["level"], c["confidence"]["rationale"],
            c["reviewer"]["role"], c["reviewer"]["handle"], c.get("reviewed_on"), c.get("review_note"),
            x.get("run"), x.get("proposed"), x.get("final"), x.get("reviewer_action"), ", ".join(dict.fromkeys(slides_of.get(cid, [])))])

    # ---- Assumptions ----
    asm = Sheet(wb, "Assumptions", ["Assumption", "What is assumed", "Base", "Low", "High", "Basis", "Owner", "How it will be tested", "Status", "Used by"],
                [11, 55, 11, 11, 11, 45, 20, 45, 11, 40], banner)
    users = {}
    for cid in claims:
        for i in calc_chain(cid, claims):
            if claims[i]["type"] == "assumption":
                users.setdefault(i, []).append(cid)
    for c in spec["claims"]:
        if c["type"] != "assumption":
            continue
        a = c["assumption"]
        base = (f"=Calculations!{cell_of[c['id']]}", c.get("format")) if c["id"] in cell_of else (c.get("value"), c.get("format"), True)
        asm.add([c["id"], render_text(c["text"], claims), base, (a.get("low"), c.get("format"), True), (a.get("high"), c.get("format"), True),
                 a["basis"], a["owner"], a["test"], c["status"], ", ".join(sorted(users.get(c["id"], [])))])

    # ---- Scenario analysis: the whole calculation chain at low, base and high assumption values ----
    sc = Sheet(wb, "Scenario analysis", ["Claim", "What it is", "Base", "All assumptions low", "All assumptions high"], [8, 60, 14, 18, 18], banner)
    put_text(sc.ws, 2, 1, "Low and high set every assumption to the low or high end of its range at once; other inputs stay at base. Example figures.")
    sc_cell = {"C": {}, "D": {}, "E": {}}
    rows = {}
    for cid in inputs + order:
        rows[cid] = sc.row
        for col in "CDE":
            sc_cell[col][cid] = f"{col}{sc.row}"
        sc.row += 1
    for cid in inputs + order:
        c = claims[cid]
        r = rows[cid]
        put_text(sc.ws, r, 1, cid)
        put_text(sc.ws, r, 2, render_text(c["text"], claims))
        if cid in inputs:
            put_formula(sc.ws, r, 3, f"=Calculations!{cell_of[cid]}", c.get("format"))
            a = c.get("assumption") or {}
            for col, key in ((4, "low"), (5, "high")):
                if c["type"] == "assumption" and a.get(key) is not None:
                    put_number(sc.ws, r, col, a[key], c.get("format"), True)
                else:
                    put_formula(sc.ws, r, col, f"=C{r}", c.get("format"))
        else:
            for col, letter in ((3, "C"), (4, "D"), (5, "E")):
                put_formula(sc.ws, r, col, excel_formula(c["calculation"]["calc"], sc_cell[letter]), c.get("format"))
    # the Python check of the same scenarios, so a reader can compare without recalculating
    vals = {k: v.get("value") for k, v in claims.items()}
    scen = {}
    for key in ("low", "high"):
        v = dict(vals)
        for cid in inputs:
            a = claims[cid].get("assumption") or {}
            if claims[cid]["type"] == "assumption" and a.get(key) is not None:
                v[cid] = a[key]
        for cid in order:
            v[cid] = safe_eval(claims[cid]["calculation"]["calc"], v)
        scen[key] = v

    # ---- Risks and dependencies, open questions, conflicts ----
    rk = Sheet(wb, "Risks and dependencies", ["Risk", "Description", "Owner", "Mitigation", "Dependency", "Related claims"], [8, 55, 24, 55, 30, 20], banner)
    for x in spec.get("risks", []):
        rk.add([x["id"], x["text"], x.get("owner"), x.get("mitigation"), x.get("dependency"), ", ".join(x.get("claims", []))])
    oq = Sheet(wb, "Open questions", ["Question", "Text", "Owner", "Due", "Related claims"], [10, 70, 28, 16, 20], banner)
    for x in spec.get("open_questions", []):
        oq.add([x["id"], x["text"], x.get("owner"), x.get("due"), ", ".join(x.get("claims", []))])
    cf = Sheet(wb, "Conflicts", ["Conflict", "Claims", "Description", "Resolution", "Status", "Owner"], [9, 14, 60, 60, 10, 20], banner)
    for x in spec.get("conflicts", []):
        cf.add([x["id"], ", ".join(x["claims"]), render_text(x["description"], claims), x.get("resolution"), x["status"], x.get("owner")])

    # ---- Review and approval log ----
    ap = Sheet(wb, "Review and approval log", ["Record", "Gate or claim", "Decision", "Reviewer role", "Reviewer", "On", "Note", "Record of"],
               [10, 16, 12, 26, 16, 12, 70, 50], banner)
    for a in spec["approvals"]:
        ap.add(["Gate", a["gate"], a["decision"], a["reviewer"]["role"], a["reviewer"]["handle"], a["on"], a.get("note"), a.get("record")])
    for c in spec["claims"]:
        if c.get("reviewed_on"):
            ap.add(["Claim", c["id"], c["status"], c["reviewer"]["role"], c["reviewer"]["handle"], c["reviewed_on"], c.get("review_note"), "Storyline gate claim decision"])

    # ---- Slide trace ----
    st = Sheet(wb, "Slide trace", ["Slide", "Slide id", "Claim", "Type", "Value", "Source", "Location", "Register row"], [7, 9, 8, 13, 14, 8, 30, 13], banner)
    for num, sid, cid in trace or []:
        c = claims[cid]
        value = (f"='Claim and evidence register'!E{reg_row[cid]}", c.get("format")) if c.get("value") is not None else None
        st.add([(num, None), sid, cid, c["type"], value, c.get("source_id"), c.get("location"), (reg_row[cid], None)])

    # ---- Executive summary contents ----
    last = reg.row - 1
    rng = f"'Claim and evidence register'!$C$4:$C${last}"
    ex.add(["Engagement", f"{eng['id']}: {eng['client']}"])
    ex.add(["Classification", eng["classification"]])
    ex.add(["Question", eng["question"]])
    ex.add(["Decision", eng["decision"]])
    ex.add(["Audience", eng["audience"]])
    ex.add(["Prepared by", f"{eng['prepared_by']['role']} ({eng['prepared_by']['handle']})"])
    ex.add(["Release state", "Final release approved" if released else "DRAFT: final release not approved"])
    ex.add(["Workflow Studio runs", ", ".join(eng.get("workflow_runs", []))])
    if eng.get("ontology_release"):
        o = eng["ontology_release"]
        ex.add(["Ontology release", f"{o['name']} {o['version']}"])
    ex.add(["Source documents", (f"=COUNTA('Source inventory'!$A$4:$A${src.row - 1})", None)])
    for status in ("approved", "validated", "draft", "challenged", "rejected"):
        ex.add([f"Claims {status}", (f'=COUNTIF({rng},"{status}")', None)])
    title_claim = next((s.get("title") for s in spec["slides"] if s["archetype"] == "exec_summary"), None)
    if title_claim:
        ex.add(["The answer", render_text(claims[title_claim]["text"], claims)])
    for s in spec["slides"]:
        if s["archetype"] == "exec_summary":
            for p in s.get("points", []):
                ex.add(["Supporting point", render_text(claims[p]["text"], claims)])
    ex.add(["Checker", f"{len(result.failures)} failures, {len(result.warnings)} warnings"])

    wb.properties.title = spec["deck"]["title"] + " (evidence workbook)"
    wb.properties.creator = "RJL Decision Intelligence generator"
    wb.properties.keywords = "example" if eng["example"] else ""
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    wb.save(out_path)
    return {"scenarios": {k: {cid: scen[k][cid] for cid in order} for k in scen}, "cells": cell_of}
