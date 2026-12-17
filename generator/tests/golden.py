"""Golden-file structure summaries of the example deck and evidence workbook.

The goldens in tests/golden/ are JSON summaries of the approved example pack in examples/insurer-operating-model/out/:
for the deck, each slide's layout, title text, placeholders, shape names, charts (type, series names, point counts,
categories) and tables (size); for the workbook, the tab names and, per tab, its used range, header row, number of
formulas and every formula with its cell. Raw bytes are never compared: file timestamps and zip ordering change on
every build while the structure must not.

  python -I generator/tests/golden.py --check   render the example afresh and compare both the fresh pack and the
                                                committed approved pack with the goldens (CI runs this)
  python -I generator/tests/golden.py --write   rewrite the goldens from the committed approved pack. Do this only
                                                deliberately: rebuild examples/insurer-operating-model/out/ with the
                                                README command, review the pack, then write and commit the goldens.
"""
import argparse
import glob
import json
import os
import sys
import tempfile

TESTS = os.path.dirname(os.path.abspath(__file__))
GEN = os.path.dirname(TESTS)
ROOT = os.path.dirname(GEN)
EX = os.path.join(ROOT, "examples", "insurer-operating-model")
OUT = os.path.join(EX, "out")
NAME = "insurer-operating-model"
GOLDEN = os.path.join(TESTS, "golden")
DECK_GOLDEN = os.path.join(GOLDEN, "deck-structure.json")
BOOK_GOLDEN = os.path.join(GOLDEN, "workbook-structure.json")
if GEN not in sys.path:
    sys.path.insert(0, GEN)


def deck_summary(path):
    from pptx import Presentation
    prs = Presentation(path)
    slides = []
    for n, s in enumerate(prs.slides, start=1):
        placeholders, shapes, charts, tables = [], [], [], []
        for sh in s.shapes:
            shapes.append(sh.name)
            if sh.is_placeholder:
                pf = sh.placeholder_format
                placeholders.append({"name": sh.name, "type": str(pf.type).split(" ")[0], "has_text": bool(sh.has_text_frame and sh.text_frame.text.strip())})
            if sh.has_chart:
                ch = sh.chart
                charts.append({"type": str(ch.chart_type).split(" ")[0],
                               "series": [{"name": se.name, "points": len(list(se.values))} for se in ch.plots[0].series],
                               "categories": [str(c) for c in ch.plots[0].categories],
                               "has_alt_text": bool(sh._element.nvGraphicFramePr.cNvPr.get("descr"))})
            if sh.has_table:
                tables.append({"rows": len(sh.table.rows), "columns": len(sh.table.columns)})
        slides.append({"slide": n, "layout": s.slide_layout.name,
                       "title": s.shapes.title.text_frame.text if s.shapes.title is not None else None,
                       "placeholders": placeholders, "shapes": shapes, "charts": charts, "tables": tables,
                       "has_notes": bool(s.has_notes_slide and s.notes_slide.notes_text_frame.text.strip())})
    return {"slide_count": len(slides), "slide_width": prs.slide_width, "slide_height": prs.slide_height, "slides": slides}


def workbook_summary(path):
    from openpyxl import load_workbook
    wb = load_workbook(path)
    tabs = []
    for ws in wb.worksheets:
        formulas = {c.coordinate: c.value for row in ws.iter_rows() for c in row if c.data_type == "f"}
        tabs.append({"name": ws.title, "range": ws.dimensions, "header": [c.value for c in ws[3]] if ws.max_row >= 3 else [],
                     "freeze_panes": ws.freeze_panes, "formula_count": len(formulas), "formulas": formulas})
    return {"tab_names": wb.sheetnames, "formula_count": sum(t["formula_count"] for t in tabs), "tabs": tabs}


def render_fresh(out_dir):
    """The example pack rendered now from the example exports and overlay, as the README's build does."""
    from rjl_di import pptx_render, ws_adapter, xlsx_render
    with open(os.path.join(EX, "engagement-overlay.json"), encoding="utf-8") as f:
        overlay = json.load(f)
    exports = ws_adapter.load_exports(sorted(glob.glob(os.path.join(EX, "ws-export", "run-*.json"))))
    spec, _ = ws_adapter.adapt(exports, overlay, EX, allow_unsigned=True)
    deck, book = os.path.join(out_dir, f"{NAME}.pptx"), os.path.join(out_dir, f"{NAME}-evidence.xlsx")
    trace = pptx_render.render(spec, deck, EX)
    xlsx_render.render(spec, book, EX, trace)
    return deck, book


def committed():
    return os.path.join(OUT, f"{NAME}.pptx"), os.path.join(OUT, f"{NAME}-evidence.xlsx")


def load_golden(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
        f.write("\n")


def differences(got, want, where=""):
    """Readable paths where two summaries differ (first 20)."""
    out = []
    if isinstance(got, dict) and isinstance(want, dict):
        for k in sorted(set(got) | set(want), key=str):
            if k not in got or k not in want:
                out.append(f"{where}/{k}: {'missing' if k not in got else 'not in the golden'}")
            else:
                out += differences(got[k], want[k], f"{where}/{k}")
    elif isinstance(got, list) and isinstance(want, list) and len(got) == len(want):
        for i, (a, b) in enumerate(zip(got, want)):
            out += differences(a, b, f"{where}[{i}]")
    elif got != want:
        out.append(f"{where}: {json.dumps(got, ensure_ascii=False)[:120]} != golden {json.dumps(want, ensure_ascii=False)[:120]}")
    return out[:20]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--write", action="store_true")
    args = ap.parse_args(argv)
    deck, book = committed()
    if args.write:
        _write(DECK_GOLDEN, deck_summary(deck))
        _write(BOOK_GOLDEN, workbook_summary(book))
        print(f"wrote {os.path.relpath(DECK_GOLDEN, ROOT)} and {os.path.relpath(BOOK_GOLDEN, ROOT)} from the committed example pack")
        return 0
    bad = 0
    with tempfile.TemporaryDirectory() as d:
        fresh = render_fresh(d)
        for label, (dk, bk) in (("committed pack", (deck, book)), ("fresh render", fresh)):
            for kind, got, golden in (("deck", deck_summary(dk), DECK_GOLDEN), ("workbook", workbook_summary(bk), BOOK_GOLDEN)):
                diff = differences(got, load_golden(golden))
                print(f"{label} {kind}: {'matches the golden' if not diff else 'DIFFERS'}")
                for line in diff:
                    print("  " + line)
                bad += bool(diff)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
