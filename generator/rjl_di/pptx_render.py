"""Render a checked deliverable spec into an editable RJL deck.

RJL-owned renderer. Techniques adapted from upstream renderer/pptx_render.py (MIT, see NOTICE.md): native charts
built from claim values, a waterfall drawn as a stacked column with a hidden base series, measured text fitting
(rjl_di.measure). Everything else (RJL master and layouts, title placeholders, sources on every slide,
assumption labelling, draft stamp, approved-only rule) is RJL-owned.

Rules the renderer enforces itself, whatever the caller does:
- it refuses a spec that fails the checker (RenderRefused);
- it renders only approved claims (the checker's ST-01 already fails otherwise; the renderer re-asserts it);
- anything resting on an assumption is labelled as an estimate with the assumption ids, and assumptions are
  labelled ASSUMPTION;
- until the final release is approved, every slide carries a DRAFT stamp.
"""
import copy
import io
import os

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

from . import measure
from .checks import assumptions_behind, calc_chain, check, expand_refs, release_approved, slide_claim_refs, slide_texts
from .core import FONT_BODY, FONT_TITLE, RJL, calc_inputs, excel_format, fmt, render_text, safe_eval, tokens_in

TEMPLATE = os.path.join(os.path.dirname(__file__), "templates", "rjl-di-template.pptx")
FOOTER_TOKEN = "{{FOOTER}}"
P_NS = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
A_NS = "{http://schemas.openxmlformats.org/drawingml/2006/main}"

L, R_EDGE = 0.6, 12.73  # content margins (inches)
CONTENT_W = R_EDGE - L
MIN_PT, SOURCE_PT = 12, 10  # design decision 16 Dec 2026: content 12 pt minimum, source lines 10 pt
TOP, BOTTOM = 1.75, 6.45  # content band; sources line sits below it
PANEL_X, PANEL_W = 8.85, R_EDGE - 8.85  # takeaway panel to the right of a chart
HYP_RESULT = {"supported": "supported", "partly_supported": "partly supported", "not_supported": "not supported", "open": "open"}
ORIGIN = {"client": "client", "external": "external", "rjl": "RJL working paper"}


class RenderRefused(RuntimeError):
    pass


def rgb(key):
    return RGBColor.from_string(RJL.get(key, key))


# ---------- text ----------
def fit_size(paras, w, h, size, min_size, font=FONT_BODY, bold=False, gap_pt=6, inset=0.05):
    plain = ["".join(r[0] for r in p) if isinstance(p, list) else p for p in paras]
    return measure.fit(plain, w - 2 * inset - 0.04, h - 2 * inset, font, size, min_size, bold, gap_pt)


def add_text(slide, x, y, w, h, paras, size=14, min_size=12, font=FONT_BODY, color="ink", bold=False,
             anchor=MSO_ANCHOR.TOP, align=PP_ALIGN.LEFT, gap_pt=6, name=None, inset=0.05, exact=None, floor=MIN_PT):
    """paras: list of paragraphs; a paragraph is a string or a list of (text, {bold, color, size_delta}) runs.
    The font size is the largest (down to min_size) at which the text measures inside the box, or `exact`
    when a group of boxes shares one size. No run is set below `floor`: 12 pt for content, 10 pt for source lines
    (design decision, 16 December 2026)."""
    if exact:
        s, fits = exact, True
    else:
        s, fits = fit_size(paras, w, h, size, min_size, font, bold, gap_pt, inset)
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        tb.name = name
    tf = tb.text_frame
    tf.word_wrap = True
    tf.auto_size = None
    tf.vertical_anchor = anchor
    for side in ("left", "right", "top", "bottom"):
        setattr(tf, f"margin_{side}", Inches(inset))
    for i, p in enumerate(paras):
        para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        para.alignment = align
        if i:
            para.space_before = Pt(gap_pt)
        runs = p if isinstance(p, list) else [(p, {})]
        for text, opt in runs:
            r = para.add_run()
            r.text = text
            f = r.font
            f.name = opt.get("font", font)
            f.size = Pt(max(floor, s + opt.get("size_delta", 0)))
            f.bold = opt.get("bold", bold)
            f.italic = opt.get("italic", False)
            f.color.rgb = rgb(opt.get("color", color))
    return tb, s, fits


def box(slide, x, y, w, h, fill="light", line=None, shape=MSO_SHAPE.RECTANGLE, name=None):
    sp = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        sp.name = name
    sp.fill.solid()
    sp.fill.fore_color.rgb = rgb(fill)
    if line:
        sp.line.color.rgb = rgb(line)
        sp.line.width = Pt(1)
    else:
        sp.line.fill.background()
    sp.shadow.inherit = False
    if sp.has_text_frame:
        sp.text_frame.text = ""
    return sp


def chip(slide, x, y, w, text, fill, color, name):
    sp = box(slide, x, y, w, 0.28, fill=fill, shape=MSO_SHAPE.ROUNDED_RECTANGLE, name=name)
    sp.adjustments[0] = 0.5
    tf = sp.text_frame
    tf.margin_left = tf.margin_right = Inches(0.04)
    tf.margin_top = tf.margin_bottom = Inches(0)
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = text
    r.font.name, r.font.size, r.font.bold = FONT_BODY, Pt(MIN_PT), True
    r.font.color.rgb = rgb(color)
    return sp


# ---------- the deck ----------
class DeckRenderer:
    def __init__(self, spec, base_dir=None, template=TEMPLATE):
        result = check(spec, base_dir)
        if not result.ok:
            raise RenderRefused("the spec failed the checker; nothing was rendered:\n" + result.report())
        self.spec = spec
        self.check_result = result
        self.claims = {c["id"]: c for c in spec["claims"]}
        self.sources = {s["id"]: s for s in spec["sources"]}
        self.released = release_approved(spec)
        self.prs = Presentation(template)
        self.layouts = {l.name: l for l in self.prs.slide_layouts}
        self.trace = []  # (slide number, slide id, claim id) for the workbook's slide trace
        self._prepare_layouts()

    # layouts: footer text and the cover's classification line
    def _prepare_layouts(self):
        footer = self.spec["deck"]["footer"]
        for l in self.prs.slide_layouts:
            for t in l._element.iter(A_NS + "t"):
                if t.text == FOOTER_TOKEN:
                    t.text = footer
                elif t.text == "CONFIDENTIAL" and l.name == "RJL Cover":
                    t.text = "EXAMPLE MATERIAL" if self.spec["engagement"]["example"] else "CONFIDENTIAL"
        light = self.layouts["RJL Dark"]
        self.logo_white = next(s.image.blob for s in light.shapes if s.shape_type == 13)

    def claim(self, cid):
        c = self.claims[cid]
        if c["status"] != "approved":  # the checker fails first; this is the renderer's own guard
            raise RenderRefused(f"claim {cid} is {c['status']}; only approved claims are rendered")
        return c

    def text(self, cid, prefix=True):
        c = self.claim(cid)
        for t in tokens_in(c["text"]):
            self.claim(t)
        s = render_text(c["text"], self.claims)
        if prefix and c["type"] == "assumption":
            s = f"Assumption {cid}: " + s
        if prefix and c["type"] == "hypothesis":
            s = f"Hypothesis {cid}, {HYP_RESULT[c['hypothesis']['result']]}: " + s
        if prefix and c["type"] == "unknown":
            s = f"Unknown {cid}: " + s
        return s

    def rests_on_assumptions(self, cid):
        ids = {cid} | set(tokens_in(self.claims[cid]["text"]))
        return sorted({a for i in ids for a in assumptions_behind(i, self.claims) if a != cid})

    def val(self, cid):
        return self.claim(cid)["value"]

    def rtext(self, text):
        for t in tokens_in(text):
            self.claim(t)
        return render_text(text, self.claims)

    # ---- per-slide frame ----
    def new_slide(self, sl, layout="RJL Light"):
        slide = self.prs.slides.add_slide(self.layouts[layout])
        lay = self.layouts[layout]
        for sp in lay.placeholders:  # python-pptx does not clone the slide number placeholder
            if sp.placeholder_format.type is not None and int(sp.placeholder_format.type) == 13:
                slide.shapes._spTree.append(copy.deepcopy(sp._element))
        if sl.get("eyebrow"):
            add_text(slide, L, 0.3, 9.5, 0.32, [sl["eyebrow"].upper()], size=12, min_size=12, color="teal", bold=True, name="Eyebrow", inset=0)
        if layout != "RJL Cover":
            x = R_EDGE - 1.25
            chip(slide, x, 0.3, 1.25, "EXAMPLE" if self.spec["engagement"]["example"] else "CONFIDENTIAL", "pale", "teal", "Example label")
            if not self.released:
                chip(slide, x - 1.95, 0.3, 1.85, "DRAFT: NOT RELEASED", "coral", "navy", "Draft stamp")
        return slide

    def set_title(self, slide, text, size=24, min_size=20, width=12.1, height=0.95, color="navy"):
        ph = slide.shapes.title
        s, _ = measure.fit([text], width - 0.2, height - 0.1, FONT_TITLE, size, min_size, True)
        tf = ph.text_frame
        tf.text = ""
        r = tf.paragraphs[0].add_run()
        r.text = text
        r.font.size = Pt(s)
        r.font.name = FONT_TITLE
        r.font.bold = True
        r.font.color.rgb = rgb(color)
        return ph

    def finish(self, slide, sl, num, extra_refs=()):
        """Sources line, estimate labels, speaker notes and the trace for one slide."""
        refs = slide_claim_refs(sl) + list(extra_refs) + [t for txt in slide_texts(sl, self.spec) for t in tokens_in(txt)]
        shown = expand_refs([r for r in refs if r in self.claims], self.claims)
        deps = []
        for cid in shown:
            for d in sorted(calc_chain(cid, self.claims) | {cid}):
                if d not in deps:
                    deps.append(d)
        src_ids = []
        for d in deps + [b for cid in shown for b in self.claims[cid].get("basis", []) if self.claims[cid]["type"] != "recommendation"]:
            sid = self.claims.get(d, {}).get("source_id")
            if sid and sid not in src_ids:
                src_ids.append(sid)
        assumptions = sorted({a for cid in shown for a in assumptions_behind(cid, self.claims)})
        parts = []
        if src_ids and len(src_ids) <= 3:
            parts.append("Sources: " + "; ".join(
                f"{sid} {self.sources[sid]['title']}, v{self.sources[sid]['version']} ({ORIGIN[self.sources[sid]['origin']]})" for sid in sorted(src_ids)))
        elif src_ids:  # many sources: ids and versions by origin; titles are in the notes and the workbook
            groups = {}
            for sid in sorted(src_ids):
                groups.setdefault(ORIGIN[self.sources[sid]["origin"]], []).append(f"{sid} v{self.sources[sid]['version']}")
            parts.append("Sources: " + "; ".join(f"{', '.join(v)} ({k})" for k, v in groups.items())
                         + "; titles in the speaker notes and the evidence workbook's source inventory")
        else:
            parts.append("Sources: RJL analysis of the approved claims listed in the speaker notes")
        calc = [d for d in deps if (self.claims[d].get("calculation") or {}).get("calc")]
        if calc:
            parts.append(f"Calculations {', '.join(calc)} in the evidence workbook")
        line = ". ".join(parts) + "."
        paras = [line]
        if assumptions and sl["archetype"] != "assumptions":
            paras.append([("Estimate: ", {"bold": True, "color": "amber_ink"}),
                          (f"figures marked as estimates rest on assumptions {', '.join(assumptions)} (see the assumptions slide). Example figures.",
                           {"color": "amber_ink"})])
        add_text(slide, L, 6.5, 10.6, 0.5, paras, size=SOURCE_PT, min_size=SOURCE_PT, color="muted", gap_pt=1, name="Sources", floor=SOURCE_PT, inset=0, anchor=MSO_ANCHOR.BOTTOM)
        # speaker notes: what each claim rests on
        notes = [f"Slide {sl['id']}. Claims on this slide (all approved):"]
        for cid in deps:
            c = self.claims[cid]
            where = ""
            if c.get("source_id"):
                where = f" | {c['source_id']} v{c.get('version', '')}, {c.get('location', '')}"
            if (c.get("calculation") or {}).get("calc"):
                where += f" | calc {c['calculation']['calc']}"
            notes.append(f"{cid} ({c['type']}, {c['status']} by {c['reviewer']['role']}): {render_text(c['text'], self.claims)}{where}")
            self.trace.append((num, sl["id"], cid))
        for sid in sorted(src_ids):
            src = self.sources[sid]
            notes.append(f"Source {sid}: {src['title']}, version {src['version']}, effective {src['effective_date']}, {src['origin']}, SHA-256 {src.get('sha256', 'not recorded')[:16]}")
        if sl.get("notes"):
            notes.append(sl["notes"])
        slide.notes_slide.notes_text_frame.text = "\n".join(notes)

    # ---- takeaway panel ----
    def panel(self, slide, ids, x=PANEL_X, y=TOP, w=PANEL_W, h=BOTTOM - TOP, extra=()):
        box(slide, x, y, w, h, fill="light", name="Takeaway panel")
        paras = [[("What this shows", {"bold": True, "color": "teal", "size_delta": -2})]]
        for cid in ids:
            paras.append(self.text(cid))
        paras += list(extra)
        add_text(slide, x + 0.2, y + 0.18, w - 0.4, h - 0.36, paras, size=15, min_size=12, gap_pt=10, name="Takeaways")

    # ---- archetypes ----
    def cover(self, sl, num):
        slide = self.prs.slides.add_slide(self.layouts["RJL Cover"])
        slide.shapes.add_picture(io.BytesIO(self.logo_white), Inches(0.7), Inches(0.55), height=Inches(0.42))
        d = self.spec["deck"]
        self.set_title(slide, d["title"], size=34, min_size=28, width=7.6, height=2.0, color="white")
        e = self.spec["engagement"]
        add_text(slide, 0.7, 3.95, 7.4, 0.9, [d["subtitle"]], size=17, min_size=14, color="lt", name="Subtitle")
        add_text(slide, 0.7, 4.95, 7.4, 0.9, [[("The question: ", {"bold": True, "color": "white"}), (e["question"], {"color": "white"})]],
                 size=13, min_size=12, name="Question")
        add_text(slide, 0.7, 6.55, 7.0, 0.3, [f"{d['date']}  |  {e['classification']}"], size=12, min_size=12, color="lt", name="Date")
        # right side: what the pack rests on
        n_src = len(self.sources)
        n_appr = sum(1 for c in self.spec["claims"] if c["status"] == "approved")
        gates = {a["gate"]: a for a in self.spec["approvals"] if a["decision"] == "approved"}
        state = "Final release approved" if self.released else "DRAFT: final release not approved"
        rows = [("Evidence", f"{n_src} source documents, {n_appr} approved claims"),
                ("Storyline", f"approved by the {gates['storyline']['reviewer']['role'].lower()}" if "storyline" in gates else "not yet approved"),
                ("Release", state)]
        box(slide, 8.6, 1.75, 4.1, 1.75, fill="teal", name="Pack status")
        add_text(slide, 8.85, 1.9, 3.6, 1.45,
                 [[(k + ": ", {"bold": True, "color": "white"}), (v, {"color": "white"})] for k, v in rows],
                 size=13, min_size=12, gap_pt=10, name="Pack status text")
        if not self.released:
            chip(slide, 8.6, 3.7, 2.3, "DRAFT: NOT RELEASED", "coral", "navy", "Draft stamp")
        slide.notes_slide.notes_text_frame.text = (
            f"Cover. Engagement {e['id']}. {e['classification']}. Prepared by the {e['prepared_by']['role'].lower()}. "
            "Every number in this pack is an example figure from invented example material." if e["example"] else f"Cover. Engagement {e['id']}.")
        return slide

    def exec_summary(self, sl, num):
        slide = self.new_slide(sl)
        self.set_title(slide, self.text(sl["title"]))
        pts = sl["points"]
        gap = 0.14
        h = (BOTTOM - TOP - gap * (len(pts) - 1)) / len(pts)
        for i, cid in enumerate(pts):
            y = TOP + i * (h + gap)
            box(slide, L, y, CONTENT_W, h, fill="light" if i % 2 == 0 else "white", name=f"Point {i + 1} background")
            circ = box(slide, L + 0.15, y + (h - 0.48) / 2, 0.48, 0.48, fill="teal", shape=MSO_SHAPE.OVAL, name=f"Point {i + 1} number")
            tf = circ.text_frame
            tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
            p = tf.paragraphs[0]
            p.alignment = PP_ALIGN.CENTER
            r = p.add_run()
            r.text = str(i + 1)
            r.font.size, r.font.bold, r.font.name = Pt(14), True, FONT_BODY
            r.font.color.rgb = rgb("white")
            tf.vertical_anchor = MSO_ANCHOR.MIDDLE
            label = self.text(cid)
            if self.rests_on_assumptions(cid) and "estimate" not in label:
                label += " (estimate)"
            add_text(slide, L + 0.85, y, CONTENT_W - 1.0, h, [label], size=17, min_size=13, anchor=MSO_ANCHOR.MIDDLE, name=f"Point {i + 1}")
        self.finish(slide, sl, num)

    def issue_tree(self, sl, num):
        slide = self.new_slide(sl)
        self.set_title(slide, self.text(sl["title"]))
        tree = self.spec["issue_tree"]
        qx, qw = L, 3.0
        box(slide, qx, TOP, qw, BOTTOM - TOP, fill="navy", name="Question")
        add_text(slide, qx + 0.2, TOP + 0.2, qw - 0.4, BOTTOM - TOP - 0.4,
                 [[("THE QUESTION", {"bold": True, "color": "lt", "size_delta": -5})], [(tree["question"], {"color": "white"})]],
                 size=18, min_size=14, font=FONT_TITLE, gap_pt=8, anchor=MSO_ANCHOR.MIDDLE, name="Question text")
        br = tree["branches"]
        gap = 0.16
        h = (BOTTOM - TOP - gap * (len(br) - 1)) / len(br)
        bx, bw = 4.05, 3.35
        hx = bx + bw + 0.35
        hw = R_EDGE - hx
        for i, b in enumerate(br):
            y = TOP + i * (h + gap)
            con = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(qx + qw), Inches(y + h / 2), Inches(bx), Inches(y + h / 2))
            con.line.color.rgb = rgb("grey_bar")
            box(slide, bx, y, bw, h, fill="pale", name=f"Branch {b['id']}")
            add_text(slide, bx + 0.12, y, bw - 0.24, h, [[(b["id"] + "  ", {"bold": True, "color": "teal"}), (b["text"], {})]],
                     size=14, min_size=12, anchor=MSO_ANCHOR.MIDDLE, name=f"Branch {b['id']} text")
            if b["hypotheses"]:
                paras = []
                for hid in b["hypotheses"]:
                    c = self.claim(hid)
                    res = HYP_RESULT[c["hypothesis"]["result"]]
                    paras.append([(f"{hid} ", {"bold": True, "color": "teal"}), (render_text(c["text"], self.claims) + " ", {}),
                                  (res.upper(), {"bold": True, "color": "teal" if res == "supported" else "amber_ink", "size_delta": -2})])
            else:
                paras = [[("Answered by the value model, not a hypothesis test", {"italic": True, "color": "muted"})]]
            add_text(slide, hx, y, hw, h, paras, size=13, min_size=12, gap_pt=4, anchor=MSO_ANCHOR.MIDDLE, name=f"Branch {b['id']} hypotheses")
        hyps = [h for b in br for h in b["hypotheses"]]
        self.finish(slide, sl, num, extra_refs=hyps)

    def kpi(self, sl, num):
        slide = self.new_slide(sl)
        self.set_title(slide, self.text(sl["title"]))
        tiles = sl["tiles"]
        gap = 0.25
        w = (CONTENT_W - gap * (len(tiles) - 1)) / len(tiles)
        th = 3.0
        for i, t in enumerate(tiles):
            x = L + i * (w + gap)
            c = self.claim(t["claim"])
            box(slide, x, TOP, w, th, fill="light", name=f"Tile {i + 1}")
            add_text(slide, x + 0.2, TOP + 0.2, w - 0.4, 1.05, [fmt(c["value"], c.get("format"))], size=44, min_size=30,
                     font=FONT_TITLE, color="navy", bold=True, name=f"Tile {i + 1} value", anchor=MSO_ANCHOR.BOTTOM)
            add_text(slide, x + 0.2, TOP + 1.35, w - 0.4, th - 1.5, [self.rtext(t["label"])], size=14, min_size=12, color="ink", name=f"Tile {i + 1} label")
        y = TOP + th + 0.3
        paras = [[("What this shows", {"bold": True, "color": "teal", "size_delta": -2})]] + [self.text(cid) for cid in sl.get("takeaways", [])]
        box(slide, L, y, CONTENT_W, BOTTOM - y, fill="pale", name="Takeaway panel")
        add_text(slide, L + 0.25, y + 0.15, CONTENT_W - 0.5, BOTTOM - y - 0.3, paras, size=17, min_size=13, gap_pt=6, name="Takeaways")
        self.finish(slide, sl, num)

    def _chart_frame(self, gf, alt):
        gf._element.nvGraphicFramePr.cNvPr.set("descr", alt)

    def _style_chart(self, chart):
        chart.font.name = FONT_BODY
        chart.font.size = Pt(12)
        chart.font.color.rgb = rgb("ink")
        chart.has_legend = False
        chart.has_title = False

    def column_or_bar(self, sl, num, bar=False):
        slide = self.new_slide(sl)
        self.set_title(slide, self.text(sl["title"]))
        pts = sl["points"]
        cs = [self.claim(p["claim"]) for p in pts]
        f = cs[0].get("format")
        cd = CategoryChartData(number_format=excel_format(f))
        cd.categories = [p["label"] for p in pts]
        cd.add_series(sl.get("series_name", "Value"), [c["value"] for c in cs])
        cw = PANEL_X - L - 0.3
        add_text(slide, L, TOP - 0.05, cw, 0.35, [sl.get("unit_label", "")], size=12, min_size=12, color="muted", name="Chart label", inset=0)
        top = TOP + 0.35
        legend = sl.get("legend")
        ch = BOTTOM - top - (0.35 if legend else 0)
        gf = slide.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED if bar else XL_CHART_TYPE.COLUMN_CLUSTERED,
                                    Inches(L), Inches(top), Inches(cw), Inches(ch), cd)
        chart = gf.chart
        self._style_chart(chart)
        plot = chart.plots[0]
        plot.gap_width = 55
        plot.vary_by_categories = False
        plot.has_data_labels = True
        dl = plot.data_labels
        dl.number_format = excel_format(f)
        dl.number_format_is_linked = False
        dl.position = XL_LABEL_POSITION.OUTSIDE_END
        dl.font.size = Pt(12)
        dl.font.bold = True
        hi = set(sl.get("highlight", []))
        ser = plot.series[0]
        for i, p in enumerate(pts):
            pt = ser.points[i]
            pt.format.fill.solid()
            pt.format.fill.fore_color.rgb = rgb("teal" if p["label"] in hi else "grey_bar")
        va, ca = chart.value_axis, chart.category_axis
        va.visible = False
        va.has_major_gridlines = False
        va.minimum_scale = 0
        ca.tick_labels.font.size = Pt(12)
        ca.format.line.color.rgb = rgb("grey_bar")
        ca.has_major_gridlines = False
        if bar:
            ca.reverse_order = True
        alt = f"{'Bar' if bar else 'Column'} chart: {sl.get('unit_label', '')}. " + "; ".join(
            f"{p['label']} {fmt(c['value'], c.get('format'))}" for p, c in zip(pts, cs))
        self._chart_frame(gf, alt)
        if legend:
            ly = BOTTOM - 0.28
            for i, (lab, col) in enumerate(zip(legend, ("teal", "grey_bar"))):
                lx = L + 0.1 + i * 2.4
                box(slide, lx, ly + 0.06, 0.18, 0.18, fill=col, name=f"Legend key {i + 1}")
                add_text(slide, lx + 0.25, ly, 2.0, 0.3, [lab], size=12, min_size=12, color="muted", name=f"Legend {i + 1}", inset=0)
        extra = []
        for k in sl.get("conflicts", []):
            kk = next(x for x in self.spec["conflicts"] if x["id"] == k)
            extra.append([(f"Conflict {k}, {kk['status']}: ", {"bold": True, "color": "amber_ink", "size_delta": -2}),
                          (self.rtext(kk["description"]) + " " + kk.get("resolution", ""), {"size_delta": -2})])
        self.panel(slide, sl.get("takeaways", []), extra=extra)
        self.finish(slide, sl, num)

    def scenario(self, cid, key):
        """The claim's value with every assumption at its low or high end at once; other inputs stay at base.
        The same rule as the workbook's Scenario analysis tab."""
        c = self.claims[cid]
        calc = (c.get("calculation") or {}).get("calc")
        if calc:
            return safe_eval(calc, {i: self.scenario(i, key) for i in calc_inputs(calc)})
        a = c.get("assumption") or {}
        if c["type"] == "assumption" and a.get(key) is not None:
            return a[key]
        return c["value"]

    def waterfall(self, sl, num):
        slide = self.new_slide(sl)
        self.set_title(slide, self.text(sl["title"]))
        steps = sl["steps"]
        f = self.claim(steps[-1]["claim"]).get("format")
        cats, base, up, down, tot = [], [], [], [], []
        run = 0.0
        for s in steps:
            v = self.val(s["claim"])
            cats.append(s["label"])
            if s.get("total"):
                base.append(0); up.append(0); down.append(0); tot.append(v)
            elif s.get("negate"):
                run -= v
                base.append(run); up.append(0); down.append(v); tot.append(0)
            else:
                base.append(run); up.append(v); down.append(0); tot.append(0)
                run += v
        ef = excel_format(f)
        cd = CategoryChartData()
        cd.categories = cats
        cd.add_series("Base", base, number_format=ef)
        cd.add_series("Increase", up, number_format=f"{ef};-{ef};")
        cd.add_series("Decrease", down, number_format=f"-{ef};{ef};")
        cd.add_series("Total", tot, number_format=f"{ef};-{ef};")
        cw = PANEL_X - L - 0.3
        add_text(slide, L, TOP - 0.05, cw, 0.35, [sl.get("unit_label", "")], size=12, min_size=12, color="muted", name="Chart label", inset=0)
        rc = sl.get("range_claim")
        range_h = 0.55 if rc else 0.0
        gf = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_STACKED, Inches(L), Inches(TOP + 0.35), Inches(cw),
                                    Inches(BOTTOM - TOP - 0.35 - range_h), cd)
        if rc:
            # design decision 16 Dec 2026: show the range, not only the central estimate
            rf = self.claims[rc].get("format")
            lo, hi = self.scenario(rc, "low"), self.scenario(rc, "high")
            line = (f"Range: {fmt(lo, rf)} to {fmt(hi, rf)}, with every assumption at the low or the high end of its range "
                    f"at once. Central estimate {fmt(self.val(rc), rf)}. See the Scenario analysis tab of the workbook.")
            add_text(slide, L, BOTTOM - range_h + 0.05, cw, range_h - 0.05, [[(line, {"bold": False})]], size=12, min_size=12,
                     color="navy", name="Value range", inset=0)
        chart = gf.chart
        self._style_chart(chart)
        plot = chart.plots[0]
        plot.gap_width = 45
        plot.overlap = 100
        hidden = plot.series[0]
        hidden.format.fill.background()
        hidden.format.line.fill.background()
        hi = set(sl.get("highlight", []))
        for idx, col, lab in ((1, "teal", "white"), (2, "coral", "navy"), (3, "muted", "white")):
            ser = plot.series[idx]
            ser.format.fill.solid()
            ser.format.fill.fore_color.rgb = rgb(col)
            ser.data_labels.show_value = True
            ser.data_labels.number_format = [None, f"{ef};-{ef};", f"-{ef};{ef};", f"{ef};-{ef};"][idx]
            ser.data_labels.number_format_is_linked = False
            ser.data_labels.position = XL_LABEL_POSITION.CENTER
            ser.data_labels.font.size = Pt(12)
            ser.data_labels.font.bold = True
            ser.data_labels.font.color.rgb = rgb(lab)
            if idx == 1:
                for i, s in enumerate(steps):
                    if s["label"] in hi and up[i]:
                        pt = ser.points[i]
                        pt.format.fill.solid()
                        pt.format.fill.fore_color.rgb = rgb("navy")
        va, ca = chart.value_axis, chart.category_axis
        va.visible = False
        va.has_major_gridlines = False
        va.minimum_scale = 0
        ca.tick_labels.font.size = Pt(12)
        ca.format.line.color.rgb = rgb("grey_bar")
        alt = f"Waterfall chart: {sl.get('unit_label', '')}. " + "; ".join(
            f"{s['label']} {'minus ' if s.get('negate') else ''}{fmt(self.val(s['claim']), self.claims[s['claim']].get('format'))}" for s in steps)
        self._chart_frame(gf, alt)
        self.panel(slide, sl.get("takeaways", []))
        self.finish(slide, sl, num)

    def matrix(self, sl, num):
        slide = self.new_slide(sl)
        self.set_title(slide, self.text(sl["title"]))
        items = sl["items"]
        xs = [self.val(i["x"]) for i in items]
        ys = [self.val(i["y"]) for i in items]
        lo = min(1.0, min(xs + ys) // 1)
        hi = max(5.0, -(-max(xs + ys) // 1))
        px, py, pw, ph = L + 0.55, TOP + 0.05, PANEL_X - L - 1.0, BOTTOM - TOP - 0.6
        box(slide, px, py, pw, ph, fill="white", line="grey_bar", name="Plot area")
        mid = (lo + hi) / 2
        for horizontal in (True, False):
            if horizontal:
                yy = py + ph * (1 - (mid - lo) / (hi - lo))
                c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(px), Inches(yy), Inches(px + pw), Inches(yy))
            else:
                xx = px + pw * (mid - lo) / (hi - lo)
                c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(xx), Inches(py), Inches(xx), Inches(py + ph))
            c.line.color.rgb = rgb("pale")
            c.line.width = Pt(1.25)
        add_text(slide, px, py + ph + 0.05, pw, 0.3, [sl["x_label"] + " →"], size=12, min_size=12, color="muted", align=PP_ALIGN.CENTER, name="X axis label", inset=0)
        yl = add_text(slide, px - 0.45 - ph / 2 + 0.15, py + ph / 2 - 0.15, ph, 0.3, [sl["y_label"] + " →"], size=12, min_size=12,
                      color="muted", align=PP_ALIGN.CENTER, name="Y axis label", inset=0)[0]
        yl.rotation = 270
        for v, nm in ((lo, "low"), (hi, "high")):
            add_text(slide, px + pw * (v - lo) / (hi - lo) - 0.25, py + ph + 0.02, 0.5, 0.25, [f"{v:g}"], size=12, min_size=12, color="muted",
                     align=PP_ALIGN.CENTER, name=f"X {nm}", inset=0)
        for v, nm in ((lo, "low"), (hi, "high")):
            add_text(slide, px - 0.35, py + ph * (1 - (v - lo) / (hi - lo)) - 0.12, 0.3, 0.25, [f"{v:g}"], size=12, min_size=12, color="muted",
                     align=PP_ALIGN.RIGHT, name=f"Y {nm}", inset=0)
        d = 0.34
        pts = [(px + pw * (x - lo) / (hi - lo), py + ph * (1 - (y - lo) / (hi - lo))) for x, y in zip(xs, ys)]
        placed = [(cx - d / 2, cy - d / 2, cx + d / 2, cy + d / 2) for cx, cy in pts]

        def clash(r):
            inside = r[0] >= px and r[2] <= px + pw and r[1] >= py and r[3] <= py + ph
            return not inside or any(r[0] < q[2] and q[0] < r[2] and r[1] < q[3] and q[1] < r[3] for q in placed)
        for it, x, y, (cx, cy) in zip(items, xs, ys, pts):
            box(slide, cx - d / 2, cy - d / 2, d, d, fill="coral" if it.get("highlight") else "teal", shape=MSO_SHAPE.OVAL, name=f"Point {it['label']}")
            lab = f"{it['label']} ({fmt(x, self.claims[it['x']].get('format'))}, {fmt(y, self.claims[it['y']].get('format'))})"
            bold = bool(it.get("highlight"))
            lw = min(3.2, measure.width_pt(lab, FONT_BODY, 12, bold) / 72 + 0.12)
            lh = 0.3
            options = [(cx + 0.24, cy - lh / 2, PP_ALIGN.LEFT), (cx - 0.24 - lw, cy - lh / 2, PP_ALIGN.RIGHT),
                       (cx - lw / 2, cy - d / 2 - 0.06 - lh, PP_ALIGN.CENTER), (cx - lw / 2, cy + d / 2 + 0.06, PP_ALIGN.CENTER)]
            lx, ly, al = next(((ox, oy, a) for ox, oy, a in options if not clash((ox, oy, ox + lw, oy + lh))), options[0])
            placed.append((lx, ly, lx + lw, ly + lh))
            add_text(slide, lx, ly, lw, lh, [lab], size=12, min_size=12, bold=bold, align=al, anchor=MSO_ANCHOR.MIDDLE, name=f"Label {it['label']}", inset=0)
        self.panel(slide, sl.get("takeaways", []))
        self.finish(slide, sl, num)

    def table(self, sl, num):
        slide = self.new_slide(sl)
        self.set_title(slide, self.text(sl["title"]))
        cols, rows = sl["columns"], sl["rows"]
        widths = [2.3] + [(CONTENT_W - 2.3) / (len(cols) - 1)] * (len(cols) - 1)
        rh = (BOTTOM - TOP - 0.5) / len(rows)
        shape = slide.shapes.add_table(len(rows) + 1, len(cols), Inches(L), Inches(TOP), Inches(CONTENT_W), Inches(0.5 + rh * len(rows)))
        shape.name = "Recommendation table"
        t = shape.table
        t.first_row = True
        for j, w in enumerate(widths):
            t.columns[j].width = Inches(w)
        t.rows[0].height = Inches(0.5)

        def fill(cell, text, bg, color, bold, size):
            cell.fill.solid()
            cell.fill.fore_color.rgb = rgb(bg)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.margin_left = cell.margin_right = Inches(0.12)
            tf = cell.text_frame
            tf.text = ""
            tf.word_wrap = True
            r = tf.paragraphs[0].add_run()
            r.text = text
            r.font.size, r.font.bold, r.font.name = Pt(size), bold, FONT_BODY
            r.font.color.rgb = rgb(color)
        for j, c in enumerate(cols):
            fill(t.cell(0, j), c, "navy", "white", True, 13)
        texts = [[self.text(cid) for cid in r["cells"]] for r in rows]
        cell_w = widths[1] - 0.28
        size, _ = measure.fit(sorted((x for row in texts for x in row), key=len)[-1:], cell_w, rh - 0.1, FONT_BODY, 14, 12)
        for i, r in enumerate(rows):
            t.rows[i + 1].height = Inches(rh)
            fill(t.cell(i + 1, 0), r["label"], "pale", "navy", True, 13)
            for j, x in enumerate(texts[i]):
                fill(t.cell(i + 1, j + 1), x, "white" if i % 2 == 0 else "light", "ink", False, size)
        self.finish(slide, sl, num)

    def assumptions(self, sl, num):
        slide = self.new_slide(sl)
        self.set_title(slide, self.text(sl["title"]))
        items = sl["items"]
        per_row = 4
        nrows = -(-len(items) // per_row)
        gap = 0.2
        w = (CONTENT_W - gap * (per_row - 1)) / per_row
        h = (BOTTOM - TOP - gap * (nrows - 1)) / nrows
        cards = []
        for k, cid in enumerate(items):
            c = self.claim(cid)
            a = c["assumption"]
            rng = ""
            if a.get("low") is not None and a.get("high") is not None:
                rng = f"Range {fmt(a['low'], c.get('format'))} to {fmt(a['high'], c.get('format'))}. "
            cards.append([[(f"ASSUMPTION {cid}", {"bold": True, "color": "amber_ink", "size_delta": -2})],
                          [(render_text(c["text"], self.claims), {"bold": True})],
                          [(rng + f"Basis: {a['basis']}. Test: {a['test']}. Owner: {a['owner']}.", {"size_delta": -2, "color": "muted"})]])
        size = min(fit_size(p, w - 0.28, h - 0.2, 14, 12, gap_pt=5)[0] for p in cards)
        for k, (cid, paras) in enumerate(zip(items, cards)):
            x = L + (k % per_row) * (w + gap)
            y = TOP + (k // per_row) * (h + gap)
            box(slide, x, y, w, h, fill="amber_bg", name=f"Assumption {cid}")
            add_text(slide, x + 0.14, y + 0.1, w - 0.28, h - 0.2, paras, gap_pt=5, name=f"Assumption {cid} text", exact=size)
        self.finish(slide, sl, num, extra_refs=items)

    def roadmap(self, sl, num):
        slide = self.new_slide(sl)
        self.set_title(slide, self.text(sl["title"]))
        waves = sl["waves"]
        gap = 0.2
        w = (CONTENT_W - gap * (len(waves) - 1)) / len(waves)
        for i, wv in enumerate(waves):
            x = L + i * (w + gap)
            hd = box(slide, x, TOP, w, 0.75, fill="navy" if i == 0 else "teal", shape=MSO_SHAPE.PENTAGON if i < len(waves) - 1 else MSO_SHAPE.RECTANGLE,
                     name=f"{wv['name']} header")
            add_text(slide, x + 0.15, TOP, w - 0.5, 0.75, [[(wv["name"] + "  ", {"bold": True, "color": "white"}), (wv["timing"], {"color": "lt"})]],
                     size=15, min_size=12, anchor=MSO_ANCHOR.MIDDLE, name=f"{wv['name']} title")
            box(slide, x, TOP + 0.9, w, BOTTOM - TOP - 0.9, fill="light", name=f"{wv['name']} body")
            paras = [[("■  ", {"color": "teal", "size_delta": -4}), (self.text(cid), {})] for cid in wv["items"]]
            add_text(slide, x + 0.2, TOP + 1.05, w - 0.4, BOTTOM - TOP - 1.2, paras, size=15, min_size=12, gap_pt=12, name=f"{wv['name']} items")
        self.finish(slide, sl, num)

    def risks(self, sl, num):
        slide = self.new_slide(sl)
        self.set_title(slide, self.text(sl["title"]))
        idx = lambda coll: {x["id"]: x for x in self.spec.get(coll, [])}
        K, RK, Q = idx("conflicts"), idx("risks"), idx("open_questions")
        quads = [
            ("Conflicts in the evidence", [[(f"{k} {K[k]['status'].upper()}: ", {"bold": True, "color": "amber_ink"}),
                                            (self.rtext(K[k]["description"]) + (" Resolution: " + K[k]["resolution"] if K[k].get("resolution") else ""), {})]
                                           for k in sl.get("conflicts", [])]),
            ("Risks", [[(f"{k}: ", {"bold": True, "color": "teal"}), (RK[k]["text"] + ". ", {}), ("Mitigation: " + RK[k]["mitigation"] + ". Owner: " + RK[k]["owner"] + ".", {"color": "muted"})]
                       for k in sl.get("risks", [])]),
            ("Open questions", [[(f"{k}: ", {"bold": True, "color": "teal"}), (Q[k]["text"] + " ", {}), (f"Owner: {Q[k]['owner']}, due {Q[k]['due']}.", {"color": "muted"})]
                                for k in sl.get("questions", [])]),
            ("Unknowns: data still needed", [[("? ", {"bold": True, "color": "amber_ink"}), (self.text(u) + ". ", {}),
                                              (self.claim(u)["confidence"]["rationale"], {"color": "muted"})] for u in sl.get("unknowns", [])]),
        ]
        gap = 0.2
        w = (CONTENT_W - gap) / 2
        h = (BOTTOM - TOP - gap) / 2
        blocks = [[[(head, {"bold": True, "color": "navy", "size_delta": 1})]] + (paras or ["None recorded"]) for head, paras in quads]
        size = min(fit_size(b, w - 0.36, h - 0.2, 14, 11, gap_pt=5)[0] for b in blocks)
        for i, ((head, _), paras) in enumerate(zip(quads, blocks)):
            x = L + (i % 2) * (w + gap)
            y = TOP + (i // 2) * (h + gap)
            box(slide, x, y, w, h, fill="amber_bg" if i in (0, 3) else "light", name=head)
            add_text(slide, x + 0.18, y + 0.1, w - 0.36, h - 0.2, paras, gap_pt=5, name=head + " text", exact=size)
        self.finish(slide, sl, num, extra_refs=sl.get("unknowns", []))

    def next_steps(self, sl, num):
        slide = self.new_slide(sl)
        self.set_title(slide, self.text(sl["title"]))
        gap = 0.25
        w = (CONTENT_W - gap) / 2
        for i, (head, ids, bg, fg, sub) in enumerate((("Decisions requested", sl["decisions"], "navy", "white", "lt"),
                                                     ("Next steps", sl["actions"], "light", "ink", "teal"))):
            x = L + i * (w + gap)
            box(slide, x, TOP, w, BOTTOM - TOP, fill=bg, name=head)
            paras = [[(head.upper(), {"bold": True, "color": sub, "size_delta": -3})]]
            for n, cid in enumerate(ids, start=1):
                t = self.text(cid)
                if self.rests_on_assumptions(cid) and "estimate" not in t:
                    t += " (estimate)"
                paras.append([(f"{n}  ", {"bold": True, "color": sub}), (t, {"color": fg})])
            add_text(slide, x + 0.3, TOP + 0.25, w - 0.6, BOTTOM - TOP - 0.5, paras, size=17, min_size=13, gap_pt=14, name=head + " text")
        self.finish(slide, sl, num)

    def render(self, out_path):
        for n, sl in enumerate(self.spec["slides"], start=1):
            a = sl["archetype"]
            if a == "cover":
                self.cover(sl, n)
            elif a in ("column", "bar"):
                self.column_or_bar(sl, n, bar=(a == "bar"))
            else:
                getattr(self, a)(sl, n)
        cp = self.prs.core_properties
        cp.title = self.spec["deck"]["title"]
        cp.subject = self.spec["engagement"]["classification"]
        cp.author = "RJL Decision Intelligence generator"
        # No person in the file metadata, whatever the template last carried.
        cp.last_modified_by = "RJL"
        cp.keywords = "example" if self.spec["engagement"]["example"] else ""
        cp.comments = ("Released: final release approved." if self.released else "DRAFT: final release not approved.")
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        self.prs.save(out_path)
        return self.trace


def render(spec, out_path, base_dir=None, template=TEMPLATE):
    r = DeckRenderer(spec, base_dir, template)
    return r.render(out_path)
