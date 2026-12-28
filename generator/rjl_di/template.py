"""Build the RJL Decision Intelligence slide template from the RJL master deck.

RJL-owned code (not taken from upstream). The RJL master deck's layouts carry the footer, logo and slide
number but no title placeholder, so slide titles would be plain text boxes (no outline view, no accessible
slide titles). This script keeps the master and its three layouts ("RJL Light", "RJL Dark", "RJL Cover"),
removes every slide, and adds a title placeholder to each layout in the master deck's own title style
(Cambria, bold, navy on light; white on dark). The footer text becomes a placeholder text the renderer
fills per deck.

Usage: python -I rjl-di.py template <RJL-Master-Deck.pptx> <out.pptx>
"""
import copy
import sys

from lxml import etree
from pptx import Presentation
from pptx.oxml.ns import qn
from pptx.util import Inches

FOOTER_TOKEN = "{{FOOTER}}"
P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"

# (layout name, x, y, w, h, size pt, colour, anchor)
TITLE_SLOTS = {
    "RJL Light": (0.6, 0.62, 12.1, 0.95, 24, "0B1F33", "t"),
    "RJL Dark": (0.6, 0.62, 12.1, 0.95, 24, "FFFFFF", "t"),
    "RJL Cover": (0.7, 1.75, 6.9, 2.0, 30, "FFFFFF", "t"),
}


def _next_id(tree):
    ids = [int(e.get("id")) for e in tree.iter(qn("p:cNvPr")) if e.get("id", "").isdigit()]
    return max(ids + [1]) + 1


def _title_placeholder(sp_id, x, y, w, h, size, colour, anchor):
    emu = lambda v: str(int(Inches(v)))
    xml = f"""
<p:sp xmlns:p="{P_NS}" xmlns:a="{A_NS}">
  <p:nvSpPr>
    <p:cNvPr id="{sp_id}" name="Title Placeholder"/>
    <p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>
    <p:nvPr><p:ph type="title"/></p:nvPr>
  </p:nvSpPr>
  <p:spPr>
    <a:xfrm><a:off x="{emu(x)}" y="{emu(y)}"/><a:ext cx="{emu(w)}" cy="{emu(h)}"/></a:xfrm>
    <a:prstGeom prst="rect"><a:avLst/></a:prstGeom>
  </p:spPr>
  <p:txBody>
    <a:bodyPr wrap="square" lIns="54864" tIns="27432" rIns="54864" bIns="27432" anchor="{anchor}"><a:normAutofit/></a:bodyPr>
    <a:lstStyle>
      <a:lvl1pPr algn="l">
        <a:lnSpc><a:spcPct val="95000"/></a:lnSpc>
        <a:buNone/>
        <a:defRPr sz="{size * 100}" b="1">
          <a:solidFill><a:srgbClr val="{colour}"/></a:solidFill>
          <a:latin typeface="Cambria"/><a:ea typeface="Cambria"/><a:cs typeface="Cambria"/>
        </a:defRPr>
      </a:lvl1pPr>
    </a:lstStyle>
    <a:p><a:r><a:rPr lang="en-US"/><a:t>Action title</a:t></a:r></a:p>
  </p:txBody>
</p:sp>"""
    return etree.fromstring(xml)


def build(master_path, out_path):
    prs = Presentation(master_path)
    # 1. remove every slide (python-pptx saves only parts that are still reachable)
    sld_ids = prs.slides._sldIdLst
    for sld in list(sld_ids):
        prs.part.drop_rel(sld.rId)
        sld_ids.remove(sld)
    # an add-in task pane attached to the master deck is not part of the template
    pkg = prs.part.package
    for rid, rel in list(pkg._rels.items()):
        if "taskpane" in rel.reltype.lower() or "webextension" in rel.reltype.lower():
            pkg.drop_rel(rid)
    # the master deck's notes master has no body placeholder, so speaker notes could not be written;
    # dropping it lets python-pptx add its default notes master (with a notes body) on first use
    nm_lst = prs.part._element.find(f"{{{P_NS}}}notesMasterIdLst")
    if nm_lst is not None:
        for nm in list(nm_lst):
            prs.part.drop_rel(nm.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"))
        prs.part._element.remove(nm_lst)
    # 2. title placeholders and a per-deck footer
    for layout in prs.slide_layouts:
        slot = TITLE_SLOTS.get(layout.name)
        tree = layout.shapes._spTree
        if slot and not any(s.is_placeholder and s.placeholder_format.type == 1 for s in layout.placeholders):
            tree.append(_title_placeholder(_next_id(tree), *slot))
        for sh in layout.shapes:
            if sh.has_text_frame and sh.text_frame.text.startswith("RJL Studio"):
                runs = [r for p in sh.text_frame.paragraphs for r in p.runs]
                runs[0].text = FOOTER_TOKEN
                for r in runs[1:]:
                    r.text = ""
    prs.core_properties.title = "RJL Decision Intelligence template"
    prs.core_properties.author = "RJL Solutions"
    # No person in the file metadata: the saving application would otherwise keep its user name here.
    prs.core_properties.last_modified_by = "RJL"
    prs.core_properties.comments = "Built from the RJL master deck layouts by rjl_di.template"
    prs.save(out_path)
    return out_path


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    print(build(sys.argv[1], sys.argv[2]))
