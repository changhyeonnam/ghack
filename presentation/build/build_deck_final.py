"""Grand Finale deck: fills the official AI Builder Cup template with the end-to-end lender flow of the current demo.

Run from presentation/build:  ../../backend/.venv/bin/python build_deck_final.py
Output: ../LedgerLens_Grand_Finale.pptx  (export to PDF with LibreOffice or Google Slides)
"""
import copy
import math
import os

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

VIDEO_URL = os.environ.get("VIDEO_URL", "https://youtu.be/NFn8UyNZV2E")
APP_URL = "https://ledgerlens-api-629502893425.asia-southeast1.run.app"
TEAM_DEMO_URL = APP_URL + "/?demo=13d6d3666bfbf070afd18ac8"
REPO_URL = "https://github.com/changhyeonnam/ghack"

HERE = os.path.dirname(os.path.abspath(__file__))
SHOTS = os.path.join(HERE, "shots_final")
OUT = os.path.join(HERE, "..", "LedgerLens_Grand_Finale.pptx")

INK = RGBColor(0x14, 0x21, 0x3D)
BLUE = RGBColor(0x24, 0x56, 0xD3)
BLUE_T = RGBColor(0xEA, 0xF0, 0xFD)
GREEN = RGBColor(0x1E, 0x7B, 0x4A)
GREEN_T = RGBColor(0xE6, 0xF4, 0xEC)
AMBER = RGBColor(0xB7, 0x79, 0x1F)
AMBER_T = RGBColor(0xFF, 0xF4, 0xDB)
RED = RGBColor(0xB3, 0x26, 0x1E)
RED_T = RGBColor(0xFD, 0xEC, 0xEA)
GREY = RGBColor(0x5F, 0x63, 0x68)
LINE = RGBColor(0xD5, 0xDB, 0xE3)
PANEL = RGBColor(0xF6, 0xF8, 0xFB)
TXT = RGBColor(0x20, 0x21, 0x24)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
FONT = "Arial"
MONO = "Courier New"

prs = Presentation(os.path.join(HERE, "template_final.pptx"))
T = {i + 1: s for i, s in enumerate(prs.slides)}  # template numbering, 16 slides


# ---------------------------------------------------------------- slide plumbing
def duplicate(src):
    """Copy a template slide (pictures included) and return the new slide, appended at the end."""
    new = prs.slides.add_slide(src.slide_layout)
    for shp in list(new.shapes):
        shp._element.getparent().remove(shp._element)
    rid_map = {}
    for rid, rel in src.part.rels.items():
        if "notesSlide" in rel.reltype or "slideLayout" in rel.reltype:
            continue
        rid_map[rid] = new.part.relate_to(rel._target, rel.reltype, rel.is_external) if rel.is_external else new.part.relate_to(rel._target, rel.reltype)
    for shp in src.shapes:
        el = copy.deepcopy(shp._element)
        for node in el.iter():
            for attr in (qn("r:embed"), qn("r:link"), qn("r:id")):
                v = node.get(attr)
                if v in rid_map:
                    node.set(attr, rid_map[v])
        new.shapes._spTree.append(el)
    return new


def order(slides):
    lst = prs.slides._sldIdLst
    ids = {int(el.get("id")): el for el in list(lst)}
    keep = [s.slide_id for s in slides]
    for el in list(lst):
        lst.remove(el)
    for sid in keep:
        lst.append(ids[sid])
    # drop slides that are no longer listed
    for sid, el in ids.items():
        if sid not in keep:
            prs.part.drop_rel(el.get(qn("r:id")))


def set_heading(slide, text):
    """Write a slide title into the template's heading box; its font, size and position stay as the template sets them."""
    for sh in slide.shapes:
        if sh.has_text_frame and sh.text_frame.text.strip():
            tf = sh.text_frame
            p = tf.paragraphs[0]
            for br in p._p.findall(qn("a:br")):
                p._p.remove(br)
            p.runs[0].text = text
            for r in p.runs[1:]:
                r.text = ""
            for extra in tf.paragraphs[1:]:
                extra._p.getparent().remove(extra._p)
            sh.height = Inches(0.45)
            return sh
    return None


# ---------------------------------------------------------------- drawing helpers
def tb(slide, x, y, w, h, paras, anchor=MSO_ANCHOR.TOP, margin=0.04):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Inches(margin)
    tf.margin_top = tf.margin_bottom = Inches(0.02)
    for i, pd in enumerate(paras):
        if isinstance(pd, str):
            pd = {"t": pd}
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = pd.get("align", PP_ALIGN.LEFT)
        if pd.get("after") is not None:
            p.space_after = Pt(pd["after"])
        if pd.get("before") is not None:
            p.space_before = Pt(pd["before"])
        p.line_spacing = pd.get("ls", 1.0)
        runs = pd["t"] if isinstance(pd["t"], list) else [(pd["t"], {})]
        for txt, ro in runs:
            r = p.add_run()
            r.text = txt
            f = r.font
            f.name = ro.get("font", pd.get("font", FONT))
            f.size = Pt(ro.get("size", pd.get("size", 10)))
            f.bold = ro.get("bold", pd.get("bold", False))
            f.italic = ro.get("italic", pd.get("italic", False))
            f.color.rgb = ro.get("color", pd.get("color", TXT))
        if pd.get("bullet"):
            pPr = p._p.get_or_add_pPr()
            pPr.set("marL", str(int(Inches(0.15))))
            pPr.set("indent", str(-int(Inches(0.15))))
            bu = pPr.makeelement(qn("a:buChar"), {"char": "•"})
            pPr.append(bu)
    return box


def box(slide, x, y, w, h, fill=WHITE, line=LINE, lw=0.75, radius=0.08, shape=MSO_SHAPE.ROUNDED_RECTANGLE):
    s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if fill is None:
        s.fill.background()
    else:
        s.fill.solid()
        s.fill.fore_color.rgb = fill
    if line is None:
        s.line.fill.background()
    else:
        s.line.color.rgb = line
        s.line.width = Pt(lw)
    st = s._element.find(qn("p:style"))
    if st is not None:
        s._element.remove(st)
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = radius
    return s


def label(slide, x, y, w, h, text, fill=INK, color=WHITE, size=8, bold=True, radius=0.5, align=PP_ALIGN.CENTER, shape=MSO_SHAPE.ROUNDED_RECTANGLE):
    s = box(slide, x, y, w, h, fill=fill, line=LINE if fill == WHITE else None, radius=radius, shape=shape)
    tf = s.text_frame
    tf.margin_left = tf.margin_right = Inches(0.05)
    tf.margin_top = tf.margin_bottom = Inches(0)
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.word_wrap = True
    lines = text.split("\n")
    for i, ln in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        r = p.add_run()
        r.text = ln
        r.font.name = FONT
        r.font.size = Pt(size)
        r.font.bold = bold if i == 0 else False
        r.font.color.rgb = color
    return s


def arrow(slide, x1, y1, x2, y2, color=GREY, w=1.0):
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    c.line.color.rgb = color
    c.line.width = Pt(w)
    ln = c.line._get_or_add_ln()
    ln.append(ln.makeelement(qn("a:tailEnd"), {"type": "triangle", "w": "med", "len": "med"}))
    return c


def elbow(slide, x1, y1, x2, y2, color=BLUE, w=1.25):
    c = slide.shapes.add_connector(MSO_CONNECTOR.ELBOW, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    c.line.color.rgb = color
    c.line.width = Pt(w)
    ln = c.line._get_or_add_ln()
    ln.append(ln.makeelement(qn("a:tailEnd"), {"type": "triangle", "w": "med", "len": "med"}))
    return c


def path(slide, pts, color=BLUE, w=1.25):
    """Orthogonal polyline; the last segment carries the arrowhead."""
    for i in range(len(pts) - 1):
        (x1, y1), (x2, y2) = pts[i], pts[i + 1]
        c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
        c.line.color.rgb = color
        c.line.width = Pt(w)
        if i == len(pts) - 2:
            ln = c.line._get_or_add_ln()
            ln.append(ln.makeelement(qn("a:tailEnd"), {"type": "triangle", "w": "med", "len": "med"}))


def pic(slide, name, x, y, w=None, h=None, border=True):
    p = slide.shapes.add_picture(os.path.join(SHOTS, name), Inches(x), Inches(y), Inches(w) if w else None, Inches(h) if h else None)
    if border:
        p.line.color.rgb = LINE
        p.line.width = Pt(0.75)
    return p


def headline(slide, text, y=1.08, size=15, w=9.4, color=INK):
    return tb(slide, 0.3, y, w, 0.5, [{"t": text, "size": size, "bold": True, "color": color}])


def num_dot(slide, x, y, n, fill=BLUE, d=0.26, size=9):
    return label(slide, x, y, d, d, str(n), fill=fill, size=size, shape=MSO_SHAPE.OVAL)


def table(slide, x, y, w, rows, col_w, row_h=0.3, font=8, header_fill=INK, first_bold=True, fills=None, header_h=None):
    nr, nc = len(rows), len(rows[0])
    gt = slide.shapes.add_table(nr, nc, Inches(x), Inches(y), Inches(w), Inches(row_h * nr))
    t = gt.table
    t._tbl.tblPr.set("bandRow", "0")
    t._tbl.tblPr.set("firstRow", "0")
    for i, cw in enumerate(col_w):
        t.columns[i].width = Inches(cw)
    for ri, row in enumerate(rows):
        t.rows[ri].height = Inches(header_h if (ri == 0 and header_h) else row_h)
        for ci, val in enumerate(row):
            c = t.cell(ri, ci)
            c.margin_left = c.margin_right = Inches(0.06)
            c.margin_top = c.margin_bottom = Inches(0.025)
            c.vertical_anchor = MSO_ANCHOR.MIDDLE
            c.fill.solid()
            if ri == 0:
                c.fill.fore_color.rgb = header_fill
            elif fills and (ri, ci) in fills:
                c.fill.fore_color.rgb = fills[(ri, ci)]
            else:
                c.fill.fore_color.rgb = PANEL if ri % 2 == 0 else WHITE
            tf = c.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            r = p.add_run()
            r.text = str(val)
            r.font.name = FONT
            r.font.size = Pt(font)
            r.font.bold = ri == 0 or (first_bold and ci == 0)
            r.font.color.rgb = WHITE if ri == 0 else TXT
    return gt


def source(slide, text, y=5.28):
    tb(slide, 0.3, y, 9.4, 0.22, [{"t": text, "size": 6.5, "color": GREY, "italic": True}])


STEPS = ["Register", "Run", "Evidence", "Grade & limit", "Challenge", "Decide"]


def step_bar(slide, active):
    x = 5.1
    for i, s in enumerate(STEPS, 1):
        w = 0.16 + 0.056 * len(f"{i} {s}")
        on = i == active
        label(slide, x, 0.82, w, 0.24, f"{i} {s}", fill=BLUE if on else BLUE_T, color=WHITE if on else BLUE, size=7, radius=0.5)
        x += w + 0.06


def callouts(slide, x, y, w, items, gap=0.08, size=8.5):
    """items: (title, body) numbered cards stacked vertically; returns bottom y."""
    for i, (title, body, h) in enumerate(items, 1):
        box(slide, x, y, w, h, fill=WHITE, line=LINE)
        num_dot(slide, x + 0.08, y + 0.08, i, d=0.24, size=8)
        tb(slide, x + 0.38, y + 0.05, w - 0.45, h - 0.08, [{"t": title, "size": size + 0.5, "bold": True, "color": INK, "after": 2},
                                                          {"t": body, "size": size - 0.5, "color": TXT}])
        y += h + gap
    return y


def why(slide, x, y, w, h, text):
    box(slide, x, y, w, h, fill=AMBER_T, line=None)
    tb(slide, x + 0.08, y + 0.04, w - 0.16, h - 0.08, [{"t": [("How we considered it  ", {"bold": True, "color": AMBER}), (text, {})], "size": 7.5}])


def text_w(t, size, bold=True):
    """Rough single-line width in inches (Arial-like Latin, full-width Hangul/CJK)."""
    em = 0.0
    for ch in t:
        o = ord(ch)
        if 0x1100 <= o <= 0x11FF or 0x3000 <= o <= 0x9FFF or 0xAC00 <= o <= 0xD7AF or 0xFF00 <= o <= 0xFFEF:
            em += 0.93
        elif ch in " .,:;'’|·()!/":
            em += 0.3
        elif ch in "-–—":
            em += 0.45
        elif ch in "mwMW%@":
            em += 0.86
        elif ch.isupper():
            em += 0.68
        elif ch.isdigit():
            em += 0.56
        else:
            em += 0.55
    return em * size / 72 * (1.05 if bold else 1.0)


def fit(t, w, size, min_size=12):
    while size > min_size and text_w(t, size) > w:
        size -= 0.5
    return size


def big_headline(slide, text, size=26):
    return tb(slide, 0.3, 1.1, 9.4, 0.6, [{"t": text, "size": fit(text, 9.25, size, 15), "bold": True, "color": INK}])


def big_text(slide, x, y, w, value, size, color=BLUE):
    sz = fit(value, w - 0.1, size, 14)
    return tb(slide, x, y, w, sz / 72 * 1.3, [{"t": value, "size": sz, "bold": True, "color": color}])


def rule(slide, x1, y1, x2, y2, color=LINE, w=0.75):
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    st = c._element.find(qn("p:style"))
    if st is not None:
        c._element.remove(st)
    c.line.color.rgb = color
    c.line.width = Pt(w)
    return c


def notes(slide, text):
    slide.notes_slide.notes_text_frame.text = text


def tick(slide, x, y, d=0.2, fill=GREEN):
    """Filled circle with a drawn check mark (lines, not a glyph, so it looks the same in every viewer)."""
    box(slide, x, y, d, d, fill=fill, line=None, shape=MSO_SHAPE.OVAL)
    rule(slide, x + d * 0.27, y + d * 0.52, x + d * 0.43, y + d * 0.69, color=WHITE, w=1.3)
    rule(slide, x + d * 0.43, y + d * 0.69, x + d * 0.74, y + d * 0.33, color=WHITE, w=1.3)


def cross(slide, x, y, d=0.2, fill=RED):
    box(slide, x, y, d, d, fill=fill, line=None, shape=MSO_SHAPE.OVAL)
    rule(slide, x + d * 0.33, y + d * 0.33, x + d * 0.67, y + d * 0.67, color=WHITE, w=1.3)
    rule(slide, x + d * 0.33, y + d * 0.67, x + d * 0.67, y + d * 0.33, color=WHITE, w=1.3)


def hbar(slide, x, y, w, frac, color=BLUE, h=0.09, track=LINE):
    """Horizontal comparison bar: a grey track with a coloured fill for frac in 0..1."""
    box(slide, x, y, w, h, fill=track, line=None, radius=0.5)
    if frac and frac > 0:
        box(slide, x, y, max(h, w * min(frac, 1.0)), h, fill=color, line=None, radius=0.5)


def lines_of(text, w, size, bold=False):
    """Estimated line count; text_w runs wide for Latin body text, so it is scaled down unless the text is Hangul."""
    k = 1.05 if any(0xAC00 <= ord(ch) <= 0xD7AF for ch in text) else 0.9
    return max(1, math.ceil(text_w(text, size, bold=bold) * k / max(w, 0.1)))


def ticklist(slide, x, y, w, items, color=GREEN, size=8.5, gap=0.07, planned=()):
    """Bullets drawn as check marks; indices in `planned` get a hollow dot instead. Returns the bottom y."""
    lh = size / 72 * 1.2
    for i, it in enumerate(items):
        n = lines_of(it, w - 0.3, size)
        if i in planned:
            box(slide, x + 0.02, y + 0.03, 0.13, 0.13, fill=WHITE, line=AMBER, lw=1.25, shape=MSO_SHAPE.OVAL)
        else:
            tick(slide, x, y + 0.01, d=0.17, fill=color)
        tb(slide, x + 0.24, y - 0.02, w - 0.24, n * lh + 0.06, [{"t": it, "size": size}])
        y += n * lh + gap
    return y


def pic_crop(slide, name, x, y, w, h, top=0.0):
    """Picture scaled to width w and cropped to height h, starting `top` (0..1) down the image."""
    p = slide.shapes.add_picture(os.path.join(SHOTS, name), Inches(x), Inches(y), Inches(w))
    full = p.height / 914400
    p.crop_top = top
    p.crop_bottom = max(0.0, 1 - top - h / full)
    p.height = Inches(h)
    p.line.color.rgb = LINE
    p.line.width = Pt(0.75)
    return p


def chevrons(slide, y, items, colors, h=0.4, size=11, x0=0.3, x1=9.7):
    """A row of arrow-shaped stage headers that reads left to right."""
    n = len(items)
    step = (x1 - x0 - 0.1) / n
    for i, t in enumerate(items):
        x = x0 + i * step
        fill, col = colors[i]
        box(slide, x, y, step + 0.1, h, fill=fill, line=None, shape=MSO_SHAPE.PENTAGON if i == 0 else MSO_SHAPE.CHEVRON)
        tb(slide, x + 0.28, y, step - 0.4, h, [{"t": [(f"{i + 1}", {"bold": True, "color": col}), ("   " + t, {"bold": True, "color": col})], "size": size}], anchor=MSO_ANCHOR.MIDDLE)
    return step


# pristine copies first (before any template slide is filled)
D_PROBLEM, D_IMPACT = duplicate(T[3]), duplicate(T[3])      # Brief about the idea: problem, solution, expected impact
D_FEAT2 = duplicate(T[5])                                   # List of features, second slide
D_SNAP = [duplicate(T[11]) for _ in range(5)]               # Snapshots of the prototype: steps 2-6
D_EXPERTS, D_OWNERS = duplicate(T[13]), duplicate(T[13])    # Additional details: expert advice, owners
D_OWN2, D_OWN3 = duplicate(T[13]), duplicate(T[13])         # owners, continued
D_EDGE = duplicate(T[13])                                   # engineering edge, after the architecture

# ================================================================ 1. Team details
s = T[1]
for sh in s.shapes:
    if sh.has_text_frame and "Team Details" in sh.text_frame.text:
        fills = {"Team name:": "Team name: Hey Merlion!",
                 "Team leader name:": "Team leader name: Changhyeon Nam (team: Changhyeon Nam, Hyunho Yang)",
                 "Problem Statement:": "Problem Statement: BFSI: Intelligent Risk, Fraud & Financial Experiences"}
        for p in sh.text_frame.paragraphs:
            key = next((k for k in fills if p.runs and p.runs[0].text.strip().startswith(k)), None)
            if key:
                p.runs[0].text = fills[key]
                for r in p.runs[1:]:
                    r.text = ""

# ================================================================ 2. Problem
s = D_PROBLEM
set_heading(s, "The problem")
headline(s, "Small businesses have the records. Lenders can't verify them at small-loan cost.", size=17)
facts = [
    ("97%", "of firms in Southeast Asia are micro, small or medium, and employ 69% of the workforce", "ADB, 2020"),
    ("16.6%", "of bank lending by value in Southeast Asia goes to them (Philippines 3.9%, Singapore 6.1%)", "ADB Asia SME Monitor 2025"),
    ("1–3×", "the loan amount is what banks in some emerging markets ask for in collateral, because they cannot verify the business", "BIS Bulletin No 99"),
    ("2–8 h", "of officer time per application, and up to 30 days to a decision", "Bain & Company, 2021"),
]
for i, (v, c, src) in enumerate(facts):
    x = 0.3 + i * 2.38
    box(s, x, 1.55, 2.25, 1.4, fill=PANEL, line=None)
    tb(s, x + 0.12, 1.6, 2.05, 0.5, [{"t": v, "size": fit(v, 1.95, 28, 16), "bold": True, "color": BLUE}])
    tb(s, x + 0.12, 2.1, 2.05, 0.6, [{"t": c, "size": 8.5, "color": TXT}])
    tb(s, x + 0.12, 2.7, 2.05, 0.22, [{"t": src, "size": 6.5, "color": GREY, "italic": True}])
tb(s, 0.3, 3.03, 9.4, 0.28, [{"t": "Why lenders say no", "size": 10.5, "bold": True, "color": INK}])
chain = [("The lender can't see inside", "No audited accounts or bureau history. What the owner knows sits in statements, dashboards, receipts and ledgers.", WHITE, INK),
         ("Checking costs the same as a big loan", "Officers read and re-key every page by hand. A small loan cannot carry that cost.", WHITE, INK),
         ("So the bank asks for collateral", "1–3× the loan in some emerging markets. Owners without property to pledge drop out.", WHITE, INK),
         ("Good businesses hear no", "Creditworthy firms are turned away because checking them costs too much.", RED_T, RED)]
for i, (t, b, f, col) in enumerate(chain):
    x = 0.3 + i * 2.38
    box(s, x, 3.33, 2.05, 1.16, fill=f, line=LINE if f == WHITE else None)
    tb(s, x + 0.1, 3.37, 1.88, 1.1, [{"t": t, "size": 10.5, "bold": True, "color": col, "after": 3}, {"t": b, "size": 8.5, "color": TXT}])
    if i < 3:
        arrow(s, x + 2.07, 3.91, x + 2.36, 3.91, color=GREY, w=1.5)
box(s, 0.3, 4.55, 9.4, 0.62, fill=BLUE_T, line=None)
tb(s, 0.45, 4.58, 9.15, 0.58, [{"t": [("Who we build for  ", {"bold": True, "color": BLUE}),
                                      ("underwriters and credit analysts at banks and digital lenders lending to thin-file small businesses in Singapore, Vietnam, Indonesia, "
                                       "the Philippines and Korea; the lender admins who set credit policy; and the owners waiting on an answer.", {})], "size": 9}],
   anchor=MSO_ANCHOR.MIDDLE)
source(s, "Sources: ADB news release 22 Oct 2020; ADB Asia SME Monitor 2025 (p.20); OECD/ERIA SME Policy Index: ASEAN 2018 (access to finance); BIS Bulletin No 99; Bain, Digital Lending Can Resolve the Service Dilemma for SMEs (2021).", y=5.2)
notes(s, "(0:40) In Southeast Asia, 97% of firms are micro, small or medium businesses, yet they receive about one sixth of bank lending by value. These businesses do keep records: statements, seller dashboards, receipts and handwritten ledgers. What they lack is audited accounts and a bureau history, so the lender cannot see inside the business. Checking those records by hand takes an officer two to eight hours a file, the same work as a large loan, and a small loan cannot carry that cost. So banks ask for collateral, in some emerging markets one to three times the loan amount, and owners without property drop out. Good businesses hear no because verifying them costs too much.")

# ================================================================ 3. Brief about the idea: what, with what, how
s = T[3]
set_heading(s, "The solution")
headline(s, "LedgerLens turns an owner's records into verified evidence a lender can sign.", size=17)
box(s, 0.3, 1.55, 9.4, 0.62, fill=BLUE_T, line=None)
tb(s, 0.45, 1.58, 9.15, 0.58, [{"t": [("What we solve  ", {"bold": True, "color": BLUE}),
                                      ("the cost of verifying a small business. Each number is traced to its source, cross-checked across bank, platform and government records, "
                                       "and challenged by a second agent, at a cost a small loan can carry.", {})], "size": 9.5}], anchor=MSO_ANCHOR.MIDDLE)
tb(s, 0.3, 2.28, 9.4, 0.28, [{"t": "How: four steps, each with its own tool", "size": 10.5, "bold": True, "color": INK}])
steps = [("Read", "Every page is read and every value keeps its document, page and box.", "Gemini 3.8 Flash, multimodal · ADK extractor agents · Document AI second reader", BLUE_T, BLUE),
         ("Challenge", "A second agent asks 16 underwriting questions and raises objections with evidence.", "ADK Challenger agent (investigator → writer) · 12 credit checks · 4 checks against government records", AMBER_T, AMBER),
         ("Compute", "Cash flow is rebuilt in code; the grade and limit come from the market's policy.", "Python cash-flow engine · country policy packs (5 markets, 43 requirements)", GREEN_T, GREEN),
         ("Decide", "The underwriter rules on each objection and signs; the owner gets a plain letter.", "Underwriter workbench · audit trail in Firestore · Identity Platform roles", PANEL, INK)]
for i, (t, body, tech, fill, col) in enumerate(steps):
    x = 0.3 + i * 2.38
    box(s, x, 2.58, 2.25, 1.95, fill=fill, line=None)
    num_dot(s, x + 0.1, 2.67, i + 1, fill=col, d=0.3, size=10)
    tb(s, x + 0.46, 2.66, 1.75, 0.32, [{"t": t, "size": 12, "bold": True, "color": INK}], anchor=MSO_ANCHOR.MIDDLE)
    tb(s, x + 0.1, 3.03, 2.07, 0.7, [{"t": body, "size": 8.5, "color": TXT}])
    rule(s, x + 0.1, 3.7, x + 2.15, 3.7, color=LINE)
    tb(s, x + 0.1, 3.74, 2.07, 0.78, [{"t": "WITH", "size": 6.5, "bold": True, "color": col, "after": 1}, {"t": tech, "size": 8, "bold": True, "color": INK}])
    if i < 3:
        arrow(s, x + 2.26, 3.55, x + 2.37, 3.55, color=GREY)
box(s, 0.3, 4.65, 9.4, 0.55, fill=WHITE, line=LINE)
tb(s, 0.45, 4.67, 9.15, 0.52, [{"t": [("What a lender gets per file  ", {"bold": True, "color": INK}),
                                      ("a sourced credit memo · objections ranked by severity · consistency with government records · grade A–D and an indicative limit · "
                                       "the country checklist · a decision record and audit trail · a letter for the applicant", {})], "size": 8.5}], anchor=MSO_ANCHOR.MIDDLE)
notes(s, "(0:40) LedgerLens turns the records an owner already has into evidence a lender can verify and sign, at a cost a small loan can carry. It works in four steps. Read: Gemini 3.8 Flash agents built with the Agent Development Kit read every page, and every value keeps its page and position. Challenge: a separate Challenger agent asks 16 underwriting questions and raises objections with evidence. Four of those questions compare the owner's figures with government records such as the tax filing. Compute: the cash flow is rebuilt in plain Python, and the grade and the limit come from that market's policy pack. The model does not set them. Decide: the underwriter rules on each objection and signs, and everything is on the audit trail.")

# ================================================================ 3b. Expected impact
s = D_IMPACT
set_heading(s, "Expected impact")
headline(s, "A sourced draft in about 2 minutes. Every number links to its source.", size=17)
rows = [
    ["", "Today", "With LedgerLens", "Basis"],
    ["Time to a draft file", "2–8 hours of officer reading", "About 2 minutes to a sourced draft; the officer reviews and decides", "Bain 2021; live runs"],
    ["Traceable numbers", "77% of numbers untraceable in a single-prompt memo", "0% untraceable: 718 figures, all linked to a page and row", "Live benchmark; 8 demo files"],
    ["Cost per file", "Officer hours", "About USD 0.30 of Gemini; USD 0 to re-run", "Live run log"],
    ["Owner vs tax records", "The owner's sales figure is hard to check", "Deposits checked against the tax filing: 1.93× flagged", "Linh Fashion demo file"],
    ["One policy", "Depends on the officer", "One policy per market and lender, 43 requirements", "Rule packs"],
    ["Owner readiness", "Learns what's missing after a rejection", "Checklist and indicative limit before applying", "Owner portal"],
]
stats = [("~2 min", "to a sourced draft, vs 2–8 h", BLUE), ("0%", "untraceable numbers, vs 77%", GREEN), ("$0.30", "of Gemini per file", BLUE)]
# three hero comparisons: today (grey) against LedgerLens (colour), with bars where both sides are numbers
bars = [(1.0, 0.012), (0.77, 0.0), (None, None)]
for i, ((v, _c, col), (b_today, b_with)) in enumerate(zip(stats, bars)):
    r = rows[i + 1]
    x = 0.3 + i * 3.2
    box(s, x, 1.52, 3.0, 2.0, fill=PANEL, line=None, radius=0.05)
    tb(s, x + 0.15, 1.59, 2.7, 0.22, [{"t": r[0].upper(), "size": 8, "bold": True, "color": GREY}])
    tb(s, x + 0.15, 1.84, 2.7, 0.3, [{"t": [(rows[0][1] + "   ", {"bold": True}), (r[1], {})], "size": 8.5, "color": GREY}])
    if b_today is not None:
        hbar(s, x + 0.15, 2.2, 2.7, b_today, color=GREY, track=LINE)
    tb(s, x + 0.15, 2.3, 2.7, 0.52, [{"t": v, "size": 30, "bold": True, "color": col}])
    tb(s, x + 0.15, 2.84, 2.7, 0.34, [{"t": r[2], "size": 8.5, "bold": True, "color": INK}])
    if b_with is not None:
        hbar(s, x + 0.15, 3.24, 2.7, b_with, color=col, track=LINE)
    tb(s, x + 0.15, 3.33, 2.7, 0.18, [{"t": r[3], "size": 6.5, "italic": True, "color": GREY}])
# three qualitative shifts as before -> after strips
for j, r in enumerate(rows[4:]):
    y = 3.66 + j * 0.43
    tb(s, 0.3, y, 1.4, 0.36, [{"t": r[0], "size": 9, "bold": True, "color": INK}], anchor=MSO_ANCHOR.MIDDLE)
    label(s, 1.75, y, 3.0, 0.36, r[1], fill=PANEL, color=GREY, size=8, bold=False, radius=0.3, align=PP_ALIGN.LEFT)
    arrow(s, 4.8, y + 0.18, 5.1, y + 0.18, color=BLUE, w=1.5)
    label(s, 5.15, y, 3.55, 0.36, r[2], fill=BLUE_T, color=INK, size=8, bold=True, radius=0.3, align=PP_ALIGN.LEFT)
    tb(s, 8.78, y, 0.92, 0.36, [{"t": r[3], "size": 6.5, "italic": True, "color": GREY}], anchor=MSO_ANCHOR.MIDDLE)
source(s, "Measured on 8 synthetic, born-digital demo businesses; we tuned on these cases, so this is not a blind test. A pilot will measure officer time, approvals and repayment on real files.", y=5.02)
notes(s, "(0:30) What changes for a lender. Reading a file goes from two to eight hours of officer time to about two minutes for a sourced draft, which the officer then reviews. "
         "In our live benchmark, a single-prompt memo left 77% of its numbers untraceable; LedgerLens left none, and all 718 figures on the demo files link to a page and row. "
         "A file costs about thirty cents of Gemini. On every file the owner's deposits are compared with the tax filing, and one demo file was flagged at 1.93 times. The same policy applies to every officer, "
         "and the owner knows what is missing before applying. This is measured on synthetic files; a pilot on real files is the next step.")

# ================================================================ 4. Opportunities
s = T[4]
set_heading(s, "Opportunities")
headline(s, "Scores and OCR tools each read one source. LedgerLens cross-checks all of them.")
rows = [
    ["Today's option", "What it does", "Why it fails a thin-file MSME"],
    ["Credit bureau score", "Scores repayment history", "No history to score; many owners have never borrowed formally"],
    ["Bank-statement OCR / analysers", "Parses one document type", "No cross-checks against dashboards, receipts or tax records; no policy"],
    ["Alternative-data scores", "Black-box score from telco or platform data", "Needs data deals; the underwriter cannot see why"],
    ["Manual review", "Officer reads and re-keys every page", "Days per file, inconsistent, and round-tripped sales slip through"],
    ["LedgerLens", "Reads what the owner already has", "Every number traceable, challenged by a second agent, sized by the lender's own rules"],
]
# left: today's options, each with the reason it fails a thin-file business
tb(s, 0.3, 1.5, 4.45, 0.2, [{"t": rows[0][0].upper(), "size": 7.5, "bold": True, "color": GREY}])
for i, (name, does, fails) in enumerate(rows[1:5]):
    y = 1.74 + i * 0.66
    box(s, 0.3, y, 4.45, 0.6, fill=WHITE, line=LINE, radius=0.1)
    cross(s, 0.4, y + 0.19, d=0.22, fill=RED)
    tb(s, 0.7, y + 0.03, 1.5, 0.54, [{"t": name, "size": 8.5, "bold": True, "color": INK, "after": 1}, {"t": does, "size": 7, "color": GREY}], anchor=MSO_ANCHOR.MIDDLE)
    box(s, 2.25, y + 0.06, 2.42, 0.48, fill=RED_T, line=None, radius=0.15)
    tb(s, 2.31, y + 0.06, 2.3, 0.48, [{"t": fails, "size": 7.8, "color": TXT}], anchor=MSO_ANCHOR.MIDDLE)
arrow(s, 4.8, 3.03, 5.12, 3.03, color=BLUE, w=2.0)
# right: LedgerLens and its four properties
box(s, 5.15, 1.5, 4.55, 2.86, fill=BLUE_T, line=BLUE, lw=1.25, radius=0.04)
tb(s, 5.32, 1.57, 3.2, 0.34, [{"t": rows[5][0], "size": 15, "bold": True, "color": BLUE}])
label(s, 9.0, 1.62, 0.55, 0.22, "USP", fill=BLUE, color=WHITE, size=7.5, radius=0.5)
tb(s, 5.32, 1.9, 4.2, 0.24, [{"t": rows[5][1], "size": 9.5, "color": INK}])
pillars = [("Evidence-linked", "Every number opens the page and row it came from."),
           ("Adversarially checked", "A second agent challenges the memo and objects with evidence."),
           ("Policy-computed", "Grade and limit are sized by the lender's own rules."),
           ("Human-signed", "Gemini reads and argues; it never sets the grade or the limit.")]
for i, (t, b) in enumerate(pillars):
    y = 2.26 + i * 0.51
    box(s, 5.3, y, 4.25, 0.44, fill=WHITE, line=None, radius=0.15)
    tick(s, 5.4, y + 0.1, d=0.24, fill=GREEN)
    tb(s, 5.74, y + 0.02, 3.75, 0.4, [{"t": t, "size": 9.5, "bold": True, "color": INK}, {"t": b, "size": 8, "color": TXT}], anchor=MSO_ANCHOR.MIDDLE)
# bottom: who gains what
values = [("Lenders", "a draft file in minutes instead of hours of reading; one policy applied the same way on every file; an audit trail for every number.", BLUE),
          ("Owners", "know what to bring, what is missing and roughly how much they could borrow before applying.", GREEN),
          ("Market", "lending to businesses that are invisible to scores today, without lowering the bar.", AMBER)]
for i, (t, b, col) in enumerate(values):
    x = 0.3 + i * 3.2
    box(s, x, 4.5, 3.0, 0.7, fill=PANEL, line=None, radius=0.08)
    box(s, x, 4.5, 0.06, 0.7, fill=col, line=None, shape=MSO_SHAPE.RECTANGLE)
    tb(s, x + 0.14, 4.52, 2.8, 0.66, [{"t": [(t + "  ", {"bold": True, "color": col, "size": 9}), (b, {})], "size": 7.8}], anchor=MSO_ANCHOR.MIDDLE)

# ================================================================ 5. Process flow (bank end to end)
s = T[6]
set_heading(s, "Process flow: one application, end to end")
lanes = [("Business owner", 1.12), ("LedgerLens agents\non Google Cloud", 2.35), ("Lender: underwriter\nand admin", 3.75)]
for name, y in lanes:
    box(s, 0.3, y, 9.4, 1.1 if y != 2.35 else 1.28, fill=PANEL, line=None, radius=0.04)
    tb(s, 0.38, y + 0.05, 1.05, 1.0, [{"t": name, "size": 8, "bold": True, "color": INK}], anchor=MSO_ANCHOR.MIDDLE)
# owner lane
ob = [(1.5, "Register", "country, lender,\nconsent under local law"), (2.85, "Upload", "statements, dashboards,\nreceipts, papers, photos"),
      (4.2, "Self-check", "indicative limit and\nmissing items"), (8.3, "Letter", "decision and what\nto add, in plain words")]
for x, t, b in ob:
    label(s, x, 1.25, 1.25, 0.82, f"{t}\n{b}", fill=WHITE, color=TXT, size=7.5, radius=0.12)
for x1, x2 in [(2.75, 2.85), (4.1, 4.2)]:
    arrow(s, x1, 1.66, x2, 1.66)
# agent lane
ag = [(1.5, "Intake", "classify, language,\nquality flags", BLUE_T), (2.6, "Extract", "Gemini reads each page;\nvalue + page + box", BLUE_T),
      (3.7, "Cash flow", "deterministic Python;\nself-transfers out", WHITE), (4.8, "Analyst", "memo citing figure\nids only", BLUE_T),
      (5.9, "Challenger", "16 questions,\nobjections w/ evidence", AMBER_T), (7.0, "Policy engine", "43 requirements, grade,\nlimit per market", GREEN_T)]
for x, t, b, f in ag:
    label(s, x, 2.48, 1.0, 1.02, f"{t}\n{b}", fill=f, color=TXT, size=7, radius=0.1)
for i in range(len(ag) - 1):
    arrow(s, ag[i][0] + 1.0, 2.99, ag[i + 1][0], 2.99)
label(s, 8.15, 2.48, 1.45, 1.02, "Guardrails\nDLP masking, Document AI\nsecond reader, Model\nArmor, budget cap", fill=WHITE, color=TXT, size=7, radius=0.1)
# lender lane
lb = [(1.5, "Portfolio", "5 markets, status,\ngrade and limit"), (2.85, "Review", "click any number,\nsee the source line"),
      (4.2, "Rule", "accept or dismiss\neach objection"), (5.55, "Decide & sign", "approve / conditions /\nhold / more docs / reject"),
      (6.9, "Audit", "every call, prompt\nversion and cost")]
for x, t, b in lb:
    label(s, x, 3.9, 1.25, 0.82, f"{t}\n{b}", fill=WHITE, color=TXT, size=7.5, radius=0.12)
for i in range(len(lb) - 1):
    arrow(s, lb[i][0] + 1.25, 4.31, lb[i + 1][0], 4.31)
label(s, 8.3, 3.9, 1.3, 0.82, "Lender admin\npolicy per market:\nrate, tenor, DSCR, cap", fill=GREEN_T, color=TXT, size=7.5, radius=0.12)
# cross-lane arrows
path(s, [(3.3, 2.07), (3.3, 2.285), (2.0, 2.285), (2.0, 2.48)], color=BLUE)        # upload -> intake
path(s, [(7.5, 2.48), (7.5, 2.285), (4.83, 2.285), (4.83, 2.07)], color=GREEN)    # policy -> owner self-check
path(s, [(7.5, 3.5), (7.5, 3.69), (2.13, 3.69), (2.13, 3.9)], color=BLUE)         # policy -> portfolio
tb(s, 0.3, 4.98, 9.4, 0.3, [{"t": "Blue: the owner's upload becomes the lender's file. Green: the same policy engine gives the owner a self-check before applying. The letter goes back to the owner only after a person decides.", "size": 7, "color": GREY}])

# ================================================================ Wireframes: the three role apps, screen by screen
s = T[7]
set_heading(s, "Wireframes: the three role apps, screen by screen")
lanes = [("Business owner", "owner portal", 1.12, 1.28, GREEN), ("Underwriter", "workbench", 2.5, 1.5, BLUE), ("Lender admin", "policy", 4.1, 1.12, AMBER)]
for name, sub, y, h, col in lanes:
    box(s, 0.3, y, 9.4, h, fill=PANEL, line=None, radius=0.04)
    box(s, 0.3, y, 0.07, h, fill=col, line=None, radius=0, shape=MSO_SHAPE.RECTANGLE)
    tb(s, 0.45, y + 0.06, 1.0, h - 0.12, [{"t": name, "size": 9, "bold": True, "color": INK, "after": 1}, {"t": sub, "size": 7.5, "color": GREY}], anchor=MSO_ANCHOR.MIDDLE)


def screen(slide, img, x, y, w, title, sub=None):
    pic(slide, img, x, y, w=w, h=w * 0.5625)
    tb(slide, x - 0.03, y + w * 0.5625 + 0.02, w + 0.06, 0.34, [{"t": title, "size": 7.5, "bold": True, "color": INK, "align": PP_ALIGN.CENTER}] +
       ([{"t": sub, "size": 6.5, "color": GREY, "align": PP_ALIGN.CENTER}] if sub else []))


owner = [("wf_signin.jpg", "Sign in", "choose a role"), ("wf_new_app.jpg", "New application", "country, lender, consent"),
         ("wf_owner_overview.jpg", "Overview", "grade and indicative limit"), ("wf_owner_reqs.jpg", "Requirements", "upload against each missing item")]
for i, (img, t, sub) in enumerate(owner):
    x = 1.55 + i * 1.95
    screen(s, img, x, 1.19, 1.42, t, sub)
    if i < 3:
        arrow(s, x + 1.45, 1.59, x + 1.92, 1.59, color=GREY)
tb(s, 9.0, 1.2, 0.65, 1.1, [{"t": "then apply to a lender", "size": 7, "italic": True, "color": GREEN, "align": PP_ALIGN.CENTER}], anchor=MSO_ANCHOR.MIDDLE)
uw = [("wf_portfolio.jpg", "Portfolio", "5 markets"), ("wf_memo.jpg", "Memo + evidence", None), ("wf_assessment.jpg", "Assessment", None),
      ("wf_objections.jpg", "Objections", None), ("wf_moral.jpg", "Government records", "moral-hazard tab"), ("wf_decision.jpg", "Decision + audit", None)]
for i, (img, t, sub) in enumerate(uw):
    x = 1.55 + i * 1.36
    screen(s, img, x, 2.82, 1.22, t, sub)
arrow(s, 2.79, 3.16, 2.9, 3.16, color=GREY)
rule(s, 2.91, 2.72, 9.57, 2.72, color=BLUE, w=1.5)
tb(s, 2.91, 2.5, 6.6, 0.22, [{"t": "Case workbench: one tab per question the underwriter asks", "size": 7.5, "bold": True, "color": BLUE}])
# lender admin: drawn mock (the policy is set through the API today)
mock = [("Credit policy per market", ["Rate", "Tenor", "Min DSCR", "Product cap"]), ("Country requirements", ["Registration", "Tax filing", "Statements"]), ("Team and roles", ["Underwriters", "Admins", "Tenant"])]
for i, (t, fields) in enumerate(mock):
    x = 1.55 + i * 2.4
    box(s, x, 4.2, 2.2, 0.92, fill=WHITE, line=LINE, radius=0.06)
    tb(s, x + 0.08, 4.22, 2.05, 0.22, [{"t": t, "size": 7.5, "bold": True, "color": INK}])
    fw = (2.04 - 0.06 * (len(fields) - 1)) / len(fields)
    for j, f in enumerate(fields):
        fx = x + 0.08 + j * (fw + 0.06)
        box(s, fx, 4.5, fw, 0.5, fill=PANEL, line=LINE, radius=0.12)
        tb(s, fx, 4.52, fw, 0.2, [{"t": f, "size": 6, "color": GREY, "align": PP_ALIGN.CENTER}])
        rule(s, fx + 0.08, 4.86, fx + fw - 0.08, 4.86, color=LINE, w=2.5)
tb(s, 8.75, 4.2, 0.9, 0.92, [{"t": "Mock: policy is set through the API today", "size": 6.5, "italic": True, "color": AMBER, "align": PP_ALIGN.CENTER}], anchor=MSO_ANCHOR.MIDDLE)

# ================================================================ 6–7. Features, and how each was considered
def feature_cards(slide, rows, shot, shot_title, shot_sub, top=0.0):
    """Five numbered feature cards and one screenshot cell on a 3 x 2 grid."""
    for i, (name, what, considered) in enumerate(rows[1:]):
        x = 0.3 + (i % 3) * 3.17
        y = 1.15 + (i // 3) * 2.04
        box(slide, x, y, 3.06, 1.94, fill=WHITE, line=LINE, radius=0.05)
        num_dot(slide, x + 0.12, y + 0.12, i + 1, fill=BLUE, d=0.3, size=10)
        tb(slide, x + 0.5, y + 0.09, 2.5, 0.36, [{"t": name, "size": 10, "bold": True, "color": INK}], anchor=MSO_ANCHOR.MIDDLE)
        tb(slide, x + 0.12, y + 0.5, 2.84, 0.72, [{"t": what, "size": 8, "color": TXT}])
        box(slide, x + 0.1, y + 1.24, 2.86, 0.62, fill=AMBER_T, line=None, radius=0.1)
        tb(slide, x + 0.16, y + 1.25, 2.74, 0.6, [{"t": [(rows[0][2] + "  ", {"bold": True, "color": AMBER}), (considered, {})], "size": 7.2}], anchor=MSO_ANCHOR.MIDDLE)
    x, y = 0.3 + 2 * 3.17, 1.15 + 2.04
    box(slide, x, y, 3.06, 1.94, fill=PANEL, line=None, radius=0.05)
    pic_crop(slide, shot, x + 0.1, y + 0.1, 2.86, 1.36, top=top)
    tb(slide, x + 0.1, y + 1.5, 2.86, 0.42, [{"t": shot_title, "size": 8.5, "bold": True, "color": INK, "after": 1}, {"t": shot_sub, "size": 7.2, "color": GREY}])


s = T[5]
set_heading(s, "Features (1/2): reading and reasoning")
rows = [
    ["Feature", "What it does", "How we considered it"],
    ["Multimodal reading with evidence", "Gemini reads statement PDFs, seller dashboards, receipts, handwritten ledgers and shop photos; each value keeps document, page and bounding box.",
     "An underwriter has to verify before signing, so a number without a location is treated as unusable. PDF text layer and Document AI re-read values as a second reader."],
    ["Deterministic cash flow", "Python rebuilds monthly inflow, outflow and net; removes self-transfers, tax and loan movements; checks the running balance.",
     "Credit arithmetic must be reproducible. The model classifies and reads; the arithmetic is done in code."],
    ["Sourced credit memo", "The analyst agent may cite only figure ids from the catalog; 0 unsourced numbers or the memo is regenerated.",
     "A fluent memo with one invented number is worse than no memo. The grounding rule is enforced in code."],
    ["Challenger agent", "A separate ADK agent (investigator, then writer) runs 12 credit checks and tools, then objects with evidence and a suggested action.",
     "A model reviewing its own memo tends to agree with it. A second agent plays the credit committee."],
    ["Government-record checks", "Q13–Q16 compare the owner's own figures (bank inflows, declared sales) with the tax filing and business registration, then look for circular money, undisclosed private loans and cash outside the books.",
     "It shows how consistent the owner's information is (moral hazard). The demo uses synthetic government records through a demo connector; production would query the authority with consent."],
]
feature_cards(s, rows, "z_evidence.jpg", "Evidence on every figure", "Click a number in the memo and the statement opens at the rows behind it.")

s = D_FEAT2
set_heading(s, "Features (2/2): policy, people and controls")
rows = [
    ["Feature", "What it does", "How we considered it"],
    ["Country rule packs", "5 markets, 43 versioned requirements (registration, tax, statements, consent, history, payouts), local programmes such as Singapore EFS, Indonesia KUR and Korea's small-business policy fund.",
     "Rules change per country and per lender, so they are stored as data. A new market is a rule pack plus statement patterns."],
    ["Grade and limit from policy", "6 scored factors plus caps give A–D. Limit = min(cash coverage at the minimum DSCR, revenue share, product cap) with the market's rate and tenor.",
     "Lenders must explain every number to a regulator and the applicant, so grade and limit are computed from the lender's policy in code."],
    ["Consent and privacy by market", "Consent in the local language under PDPA, Decree 13, UU PDP, RA 10173 or PIPA, per purpose. Account numbers masked; retention purge.",
     "Cross-border processing on Google Cloud needs explicit consent; the lender sees what was consented and when."],
    ["Three roles, one file", "Owner portal, underwriter workbench, lender admin. Each lender is its own tenant on Identity Platform.",
     "Owner and underwriter look at the same checklist, so missing items are fixed before the file reaches the bank."],
    ["Human decision and audit", "Rule on objections, choose an outcome with conditions, sign. Audit keeps each stage, model, prompt version, tokens and cost.",
     "LedgerLens prepares the file; a person decides. Rulings re-weight the Challenger's checklist over time."],
]
feature_cards(s, rows, "z_assessment.jpg", "Grade and limit from policy", "Kopi & Crumb Bakehouse: grade A and SGD 127K, computed by the policy engine.")
s_feat2 = s

# ================================================================ Expert advice
s = D_EXPERTS
set_heading(s, "What we heard from people in lending, tax and small business")
headline(s, "Three practitioners looked at the idea. Their comments, and what we changed.")
experts = [("K", "Kim", "Bank lending", BLUE,
            "Officers won't sign a number they can't trace, and the limit has to follow the bank's own policy.",
            "Evidence on every figure, grade and limit from lender policy, and a human sign-off."),
           ("J", "Jung", "Corporate tax", GREEN,
            "Check deposits against the tax filing. Tax payments and owner transfers are not sales.",
            "A bank-vs-tax check (1.93× flagged), and a cash flow that keeps transfers and tax out of revenue."),
           ("D", "David", "Small-business owners", AMBER,
            "Owners keep statements, receipts and screenshots. Few have accounts. They want to know what's missing before they apply.",
            "An owner portal: upload what you keep, see the checklist and an indicative limit.")]
for i, (ini, name, role, col, heard, built) in enumerate(experts):
    x = 0.3 + i * 3.2
    box(s, x, 1.6, 3.0, 3.6, fill=WHITE, line=LINE, radius=0.05)
    label(s, x + 0.18, 1.77, 0.62, 0.62, ini, fill=col, color=WHITE, size=20, shape=MSO_SHAPE.OVAL)
    tb(s, x + 0.92, 1.75, 2.0, 0.36, [{"t": name, "size": 17, "bold": True, "color": INK}])
    tb(s, x + 0.92, 2.09, 2.0, 0.3, [{"t": role, "size": 10.5, "bold": True, "color": col}])
    tb(s, x + 0.18, 2.55, 2.7, 0.22, [{"t": "WHAT WE HEARD", "size": 8, "bold": True, "color": GREY}])
    tb(s, x + 0.18, 2.77, 2.7, 1.0, [{"t": heard, "size": 10.5, "color": TXT}])
    box(s, x + 0.1, 3.74, 2.8, 1.36, fill={BLUE: BLUE_T, GREEN: GREEN_T, AMBER: AMBER_T}[col], line=None, radius=0.06)
    box(s, x + 1.36, 3.56, 0.28, 0.32, fill=col, line=None, shape=MSO_SHAPE.DOWN_ARROW)
    tb(s, x + 0.2, 3.93, 2.6, 0.22, [{"t": "WHAT WE BUILT", "size": 8, "bold": True, "color": col}])
    tb(s, x + 0.2, 4.15, 2.6, 0.92, [{"t": built, "size": 10.5, "bold": True, "color": INK}])
notes(s, "(0:35) We asked three people who work in this field. Kim, from bank lending, told us officers will not sign a number they cannot trace, and that the limit must follow the bank's own policy. So every figure links to its evidence, and the policy engine sets the grade and the limit. Jung, a corporate tax specialist, told us to compare deposits with the tax filing and to keep tax payments and owner transfers out of sales. That became the check against the tax filing. David, who works with small-business owners, told us owners have statements and screenshots but rarely accounts, and want to know what is missing before they apply. That became the owner portal.")

# ================================================================ 8–13. End-to-end walkthrough
def walk(slide, n, title, imgs, cx, items, why_text, notes=None):
    set_heading(slide, title)
    step_bar(slide, n)
    for name, x, y, w in imgs:
        pic(slide, name, x, y, w=w)
    for x, y, w, h, paras in (notes or []):
        tb(slide, x, y, w, h, paras)
    cw = 9.7 - cx
    y = callouts(slide, cx, 1.2, cw, items)
    wy = max(y, 4.42)
    why(slide, cx, wy, cw, 5.22 - wy, why_text)


def cap(t):
    return [{"t": t, "size": 7, "italic": True, "color": GREY}]


walk(T[11], 1, "Step 1 · Data registration", [("reg_form.jpg", 0.3, 1.2, 3.0), ("z_owner.jpg", 3.45, 1.2, 3.05)], 6.68, [
    ("Pick country and lender", "Country selects the rule pack, privacy law and number format. Each lender is its own tenant and policy.", 0.8),
    ("Consent per purpose", "Assess, query the bureau, process on Google Cloud outside the country. Shown in the local language.", 0.8),
    ("Upload what they keep", "Statements, dashboards, receipts or ledgers, shop photos, registration and tax papers. More can be added against any missing item.", 0.95),
], "Owners will not re-type their books, so the input is the paper itself. Country and consent come first because they decide which rules apply.",
     notes=[(0.3, 3.66, 3.0, 0.25, cap("New application: country, lender and consent under Singapore's PDPA")),
            (3.45, 2.87, 3.05, 0.25, cap("Owner self-check after reading: SGD 127K indicative limit")),
            (3.45, 3.2, 3.05, 1.95, [{"t": "Kopi & Crumb Bakehouse uploads 10 files", "size": 9, "bold": True, "color": INK, "after": 3},
                                    {"t": "Bank statement, 6 months (7 pages)", "size": 8, "bullet": True},
                                    {"t": "3 supplier receipts, 2 shop photos", "size": 8, "bullet": True},
                                    {"t": "ACRA BizFile profile (UEN)", "size": 8, "bullet": True},
                                    {"t": "IRAS Notice of Assessment YA2026", "size": 8, "bullet": True},
                                    {"t": "Financial statements FY2024, FY2025", "size": 8, "bullet": True, "after": 3},
                                    {"t": "Result for the owner: 100% of required items met, ready to apply.", "size": 8, "color": GREEN, "bold": True}]),
            (0.3, 3.95, 3.0, 1.2, [{"t": "Before any lender looks", "size": 9, "bold": True, "color": INK, "after": 3},
                                   {"t": "The owner sees the country checklist, what is missing, their cash flow, and what similar businesses borrowed.", "size": 8}])])

walk(D_SNAP[0], 2, "Step 2 · Run the file", [("portfolio.jpg", 0.3, 1.2, 5.6), ("z_pipeline.jpg", 0.3, 3.85, 1.15)], 6.08, [
    ("Portfolio across 5 markets", "Status, pipeline, open objections, grade and limit per application.", 0.62),
    ("One click, five stages", "Intake → Extract → Cash flow → Analyze → Challenge, each re-runnable when new documents arrive.", 0.8),
    ("Time and cost on the record", "About 2 minutes and USD 0.26–0.31 on a cold Gemini run; replays from cache cost USD 0.", 0.75),
], "Underwriters work through a queue of files, so the first screen is the whole book, filtered by market.",
     notes=[(1.6, 3.88, 4.3, 1.3, [{"t": "What the agents did for Kopi & Crumb", "size": 9, "bold": True, "color": INK, "after": 3},
                                  {"t": "Classified 10 documents · read 7 statement pages, 243 transactions · rebuilt 6 months of cash flow (82 figures) · drafted the memo · asked 16 questions · checked 10 Singapore requirements · sized the loan three ways.", "size": 8}])])

walk(D_SNAP[1], 3, "Step 3 · Evidence", [("z_evidence.jpg", 0.3, 1.2, 4.6)], 5.08, [
    ("Click a figure", "Average monthly business inflow, SGD 42,604: the panel shows the computation and the six monthly figures it derives from.", 0.95),
    ("See the lines", "The statement opens with the 22 rows behind it highlighted; account numbers stay masked.", 0.75),
    ("No unsourced numbers", "82 figures in this memo, 0 unsourced. 718 figures across the 8 demo files, 0 unsourced.", 0.75),
], "Trust is earned at the row level. If a value cannot be shown on the page, it cannot be used in the memo.")

walk(D_SNAP[2], 4, "Step 4 · Grade and limit", [("z_assessment.jpg", 0.3, 1.2, 4.2)], 4.68, [
    ("Grade from 6 factors", "Cash surplus 30 · stability 15 · trend 10 · existing debt 15 · statement coverage 15 · country documents 15; caps for critical findings.", 0.95),
    ("Limit = the lowest of three", "Cash coverage at DSCR 1.25 (SGD 309.7K) · 25% revenue share (SGD 127.8K) · product cap (SGD 300K) → SGD 127K at 8% over 36 months.", 0.95),
    ("Same engine, five markets", "Rate, tenor, DSCR and cap per market; each lender can override its own.", 0.62),
], "The grade is computed from policy. A lender has to be able to explain the limit to its credit committee and to the applicant.")

walk(D_SNAP[3], 5, "Step 5 · Challenge", [("z_objections.jpg", 0.3, 1.2, 3.1), ("z_moral.jpg", 3.5, 1.2, 3.1)], 6.78, [
    ("16 objections, 4 critical", "Linh Fashion (Vietnam): marketplace sales counted twice, a running balance that breaks, a duplicated logistics invoice.", 0.95),
    ("Bank vs tax filing", "Business inflow VND 390.1M against VND 202M declared to the tax authority: 1.93×. The tax record is synthetic, read through a demo connector.", 0.95),
    ("Circular money", "VND 50M came in from one person and went back within two weeks: left out of sales.", 0.75),
], "Each objection carries evidence and a suggested action. Caps keep a strong cash flow from hiding a red flag: this file is grade D.",
     notes=[(0.3, 4.2, 3.1, 0.25, cap("Challenger: objections ranked by severity")), (3.5, 4.2, 3.1, 0.25, cap("Government-records tab (moral hazard): Q13–Q16")),
            (0.3, 4.5, 6.3, 0.7, [{"t": "Caps applied to Linh Fashion", "size": 9, "bold": True, "color": RED, "after": 2},
                                 {"t": "4 critical objections open · sales above the tax declaration · circular transactions · running balance breaks → grade capped; not eligible until answered. A clean file (Kopi & Crumb) drew 1 medium objection.", "size": 8}])])

walk(D_SNAP[4], 6, "Step 6 · Decide", [("z_decision.jpg", 0.3, 1.2, 3.1), ("z_audit.jpg", 3.5, 1.2, 3.1)], 6.78, [
    ("Rule on each objection", "Accept or dismiss with a note; open criticals cap the grade.", 0.62),
    ("Outcome with conditions", "Approve · with conditions · hold · request more documents · reject. Conditions are drafted from the objections.", 0.95),
    ("Full audit trail", "Every stage, agent, model, prompt version, tokens and cost, with timestamps.", 0.62),
], "Accountability stays with the lender. The decision letter goes back to the owner in plain words, and rulings tune the Challenger's checklist.",
     notes=[(0.3, 4.2, 3.1, 0.25, cap("Decision form: analyst recommendation, outcome, conditions")), (3.5, 4.2, 3.1, 0.25, cap("Audit trail for the same file")),
            (0.3, 4.5, 6.3, 0.7, [{"t": "What the owner receives", "size": 9, "bold": True, "color": INK, "after": 2},
                                 {"t": "A plain-language letter in their language with the outcome and each document still needed; they upload against the same checklist and the file re-runs.", "size": 8}])])

# ================================================================ 14. Architecture
s = T[8]
set_heading(s, "Architecture on Google Cloud")
# users
label(s, 0.3, 1.25, 1.35, 0.55, "Business owner\nowner portal", fill=WHITE, color=TXT, size=8, radius=0.15)
label(s, 0.3, 1.95, 1.35, 0.55, "Underwriter\nworkbench", fill=WHITE, color=TXT, size=8, radius=0.15)
label(s, 0.3, 2.65, 1.35, 0.55, "Lender admin\npolicy", fill=WHITE, color=TXT, size=8, radius=0.15)
label(s, 0.3, 3.5, 1.35, 0.8, "Identity Platform\n(Firebase Auth)\nroles, tenants", fill=BLUE_T, color=TXT, size=8, radius=0.12)
for y in (1.52, 2.22, 2.92):
    arrow(s, 1.65, y, 2.05, y)
# cloud run container
box(s, 2.05, 1.15, 4.55, 3.95, fill=PANEL, line=BLUE, lw=1.0, radius=0.03)
tb(s, 2.15, 1.18, 4.4, 0.3, [{"t": "Cloud Run · one service, scales to zero", "size": 9, "bold": True, "color": BLUE}])
label(s, 2.2, 1.5, 4.25, 0.38, "React 19 SPA  ·  FastAPI  ·  /api, tenant isolation, rate limits, budget cap", fill=WHITE, color=TXT, size=7.5, bold=False, radius=0.15)
tb(s, 2.2, 1.95, 4.2, 0.25, [{"t": "Google ADK agents (Gemini 3.8 Flash)", "size": 8, "bold": True, "color": INK}])
for i, (t, f) in enumerate([("Intake", BLUE_T), ("Extractor\nper doc type", BLUE_T), ("Analyst", BLUE_T), ("Challenger\ninvestigator → writer", AMBER_T), ("Explainer\nletter", BLUE_T)]):
    label(s, 2.2 + i * 0.86, 2.2, 0.8, 0.62, t, fill=f, color=TXT, size=6.8, radius=0.12)
tb(s, 2.2, 2.9, 4.2, 0.25, [{"t": "Deterministic tools (Python)", "size": 8, "bold": True, "color": INK}])
for i, t in enumerate(["Cash flow\n82+ figures", "Check battery\n16 questions", "PDF text\ncross-check", "Gov. records\nQ13–Q16", "Rule packs\n5 markets"]):
    label(s, 2.2 + i * 0.86, 3.15, 0.8, 0.62, t, fill=GREEN_T if i == 4 else WHITE, color=TXT, size=6.8, radius=0.12)
label(s, 2.2, 3.9, 4.25, 0.5, "Runner: content-hash LLM cache · per-call trace (model, prompt version, tokens, USD) · persisted spend cap", fill=WHITE, color=TXT, size=7, bold=False, radius=0.12)
label(s, 2.2, 4.5, 4.25, 0.45, "Credit engine: grade A–D, limit = min(DSCR coverage, revenue share, cap)", fill=GREEN_T, color=TXT, size=7.2, bold=False, radius=0.12)
arrow(s, 1.65, 3.9, 2.05, 3.9, color=BLUE)
# right side services
svc = [(1.15, "Gemini 3.8 Flash", "Vertex AI / Gemini API · multimodal reading, memo, challenge, letter", BLUE_T),
       (1.82, "Cloud Firestore (Firebase)", "cases, extractions, memos, objections, decisions, audit, LLM cache, spend", WHITE),
       (2.49, "Cloud Storage", "uploaded documents and page renders; CMEK optional", WHITE),
       (3.16, "Sensitive Data Protection", "masks account numbers and IDs before pages leave", WHITE),
       (3.83, "Document AI", "second reader for image pages", WHITE),
       (4.5, "Model Armor · Secret Manager · Scheduler", "prompt screening · API keys · daily retention purge", WHITE)]
for y, t, b, f in svc:
    label(s, 6.95, y, 2.75, 0.58, f"{t}\n{b}", fill=f, color=TXT, size=7, radius=0.1, align=PP_ALIGN.LEFT)
    arrow(s, 6.6, y + 0.29, 6.95, y + 0.29)

# ================================================================ 14b. Engineering edge: two readers, targeted re-read
def node(slide, x, y, w, h, title, body, fill, col=INK):
    box(slide, x, y, w, h, fill=fill, line=None, radius=0.1)
    tb(slide, x + 0.1, y, w - 0.2, h, [{"t": title, "size": 9.5, "bold": True, "color": col, "after": 1}, {"t": body, "size": 7.8, "color": TXT}], anchor=MSO_ANCHOR.MIDDLE)


s = D_EDGE
set_heading(s, "Engineering edge: reading image pages")
headline(s, "Two readers first, high resolution only where they disagree.")
node(s, 0.3, 2.07, 1.45, 0.9, "Image page", "account numbers masked before it is read", PANEL)
node(s, 2.1, 1.58, 2.1, 0.8, "Gemini 3.8 Flash", "standard resolution, low thinking", BLUE_T, BLUE)
node(s, 2.1, 2.66, 2.1, 0.8, "Document AI OCR", "second reader, same masked page", GREEN_T, GREEN)
node(s, 4.55, 2.07, 1.5, 0.9, "Compare", "each value, field by field", AMBER_T, AMBER)
arrow(s, 1.75, 2.4, 2.1, 2.0)
arrow(s, 1.75, 2.64, 2.1, 3.04)
arrow(s, 4.2, 2.0, 4.55, 2.4)
arrow(s, 4.2, 3.04, 4.55, 2.64)
node(s, 6.4, 1.58, 3.3, 0.56, "Agree: kept as evidence", "The value goes to the cash flow with its page and box.", GREEN_T, GREEN)
node(s, 6.4, 2.24, 3.3, 0.56, "Disagree: re-read that document", "Gemini reads it again at high resolution with medium thinking.", AMBER_T, AMBER)
node(s, 6.4, 2.98, 3.3, 0.56, "Still disagree: held for a person", "The value stays out of the cash flow until an underwriter rules.", RED_T, RED)
arrow(s, 6.05, 2.4, 6.4, 1.9)
arrow(s, 6.05, 2.52, 6.4, 2.52)
arrow(s, 8.05, 2.8, 8.05, 2.98, color=RED)
tb(s, 0.3, 3.6, 9.4, 0.22, [{"t": "Born-digital PDFs take a cheaper path: their values are checked against the PDF text layer, with no second model call.", "size": 7.5, "italic": True, "color": GREY}])
edge = [("MEASURED · 8 demo files, 129 pages", "1 of 65", "image pages triggered the high-resolution re-read. The other 64 raised no alert at standard resolution.", BLUE),
        ("MEASURED · 4 image pages read both ways", "~25% lower", "cost on image pages than reading every page at high resolution: USD 0.44 against 0.59 for 65 pages. One such read cost 1.8× a standard read.", GREEN),
        ("MEASURED · Warung Ibu Sari file", "1 value held", "The readers still disagreed after the re-read, so it stayed out of the cash flow. A single reader gives no such warning at any resolution.", RED)]
for i, (tag, v, c, col) in enumerate(edge):
    x = 0.3 + i * 3.2
    box(s, x, 3.88, 3.0, 1.26, fill=PANEL, line=None, radius=0.06)
    tb(s, x + 0.15, 3.93, 2.7, 0.2, [{"t": tag, "size": 6.5, "bold": True, "color": GREY}])
    tb(s, x + 0.15, 4.11, 2.7, 0.44, [{"t": v, "size": 22, "bold": True, "color": col}])
    tb(s, x + 0.15, 4.57, 2.7, 0.55, [{"t": c, "size": 8, "color": TXT}])
source(s, "Counts come from the 8 synthetic demo files on the deployed app (run 1 Dec 2026). Cost: 4 synthetic image pages read both ways on 3 Dec 2026 at Gemini 3.8 Flash list price. Standard: USD 0.0051 per page. High resolution with medium thinking: USD 0.0091 (2,349 input tokens against 1,800, plus 923 thinking tokens). Document AI: USD 0.0015 per page at list price. Small sample: per page the ratio ranged from 1.0× to 2.9×.", y=5.2)
notes(s, "(0:30) One engineering choice we want to show. Reading every page at high resolution costs more and still gives one unchecked answer. "
         "So each image page is read twice at standard resolution: once by Gemini, once by Document AI. We compare the two field by field. "
         "Where they agree, the value becomes evidence. Where they disagree, only that document is read again by Gemini at high resolution with more thinking. "
         "If they still disagree, the value is held out of the cash flow until an underwriter rules. On our eight demo files, both readers read 65 image pages, "
         "one page went to the re-read, and one value was held. We read four pages both ways: a high-resolution read cost about 1.8 times a standard one. "
         "So on these 65 pages the selective path costs about a quarter less than reading everything at high resolution, Document AI included. "
         "Four pages is a small sample, and the documents are synthetic.")

# ================================================================ 15. Technologies
s = T[9]
set_heading(s, "Technologies used")
rows = [
    ["Layer", "Technology", "Role in LedgerLens"],
    ["GenAI", "Gemini 3.8 Flash (multimodal)", "Reads PDFs, screenshots, receipts, handwriting, photos; drafts memo, objections and the applicant letter"],
    ["Agents", "Google Agent Development Kit", "Intake, per-type extractors, analyst, Challenger (SequentialAgent: investigator → writer), explainer; versioned prompts"],
    ["Compute", "Cloud Run", "One container serves the React app and the FastAPI API; min instances 0"],
    ["Data", "Cloud Firestore (Firebase), Cloud Storage", "Case state, artifacts, audit trail, LLM cache and spend counter; documents"],
    ["Identity", "Identity Platform (Firebase Auth)", "Owner, underwriter and lender-admin roles; one tenant per lender; demo identities"],
    ["Safety", "Sensitive Data Protection, Document AI, Model Armor", "Masking, second reading of image pages, prompt screening"],
    ["Ops", "Secret Manager, Cloud Scheduler, Cloud Build", "Keys, daily retention purge, source-to-container builds"],
    ["App", "Python 3.12, FastAPI, PyMuPDF; React 19, Vite, TypeScript", "Deterministic cash flow, PDF text-layer checks, the three role UIs"],
]
# a four-tier stack; each tier holds two tiles taken from the rows above
tiers = [("Intelligence", BLUE, BLUE_T, [1, 2]), ("Runtime and data", GREEN, GREEN_T, [3, 4]),
         ("Trust and safety", AMBER, AMBER_T, [5, 6]), ("Build and operate", INK, PANEL, [8, 7])]
for ti, (name, col, tint, idx) in enumerate(tiers):
    y = 1.13 + ti * 1.02
    box(s, 0.3, y, 9.4, 0.94, fill=tint, line=None, radius=0.06)
    box(s, 0.42, y + 0.2, 0.05, 0.54, fill=col, line=None, shape=MSO_SHAPE.RECTANGLE)
    tb(s, 0.55, y, 1.2, 0.94, [{"t": name, "size": 10, "bold": True, "color": col}], anchor=MSO_ANCHOR.MIDDLE)
    for k, ri in enumerate(idx):
        layer, tech, role = rows[ri]
        x = 1.85 + k * 3.93
        box(s, x, y + 0.08, 3.83, 0.78, fill=WHITE, line=None, radius=0.1)
        tb(s, x + 0.12, y + 0.1, 3.6, 0.74, [{"t": layer.upper(), "size": 6.5, "bold": True, "color": col, "after": 1},
                                             {"t": tech, "size": fit(tech, 3.5, 9, 7.5), "bold": True, "color": INK, "after": 1},
                                             {"t": role, "size": 7.3, "color": TXT}], anchor=MSO_ANCHOR.MIDDLE)
    if ti < 3:
        box(s, 4.9, y + 0.93, 0.2, 0.1, fill=LINE, line=None, shape=MSO_SHAPE.FLOWCHART_MERGE)

# ================================================================ 16. Cost and business model
s = T[10]
set_heading(s, "Estimated implementation cost and business model")
headline(s, "About USD 0.30 of Gemini per new file; the platform itself scales to zero.", y=1.1, size=14)
rows = [
    ["Item", "Measured / assumed", "Cost"],
    ["Gemini per file, cold run", "Live run, 11–16 documents, about 2 minutes", "USD 0.26–0.31"],
    ["Re-run or replay", "Content-hash cache in Firestore", "USD 0"],
    ["Cloud Run", "Request billing, 1 vCPU, min instances 0", "≈ USD 0 idle"],
    ["Firestore + Storage", "Per-file documents, artifacts, audit", "cents per 1,000 files"],
    ["Guardrail", "Spend cap persisted in Firestore; banner and cache-only mode at the cap", "hard stop"],
    ["10,000 files / month", "Illustrative: Gemini at USD 0.30 per file", "≈ USD 3,000"],
]
# left: the unit cost as the focal number, the near-zero items as tiles, then the bill at scale
box(s, 0.3, 1.55, 4.9, 0.95, fill=BLUE, line=None, radius=0.08)
tb(s, 0.45, 1.6, 2.45, 0.85, [{"t": "$0.26–0.31", "size": 27, "bold": True, "color": WHITE}], anchor=MSO_ANCHOR.MIDDLE)
tb(s, 2.95, 1.6, 2.15, 0.85, [{"t": rows[1][0], "size": 9.5, "bold": True, "color": WHITE, "after": 2}, {"t": rows[1][1], "size": 8, "color": BLUE_T}], anchor=MSO_ANCHOR.MIDDLE)
for i, r in enumerate(rows[2:6]):
    x = 0.3 + (i % 2) * 2.5
    y = 2.6 + (i // 2) * 0.72
    guard = i == 3
    box(s, x, y, 2.4, 0.64, fill=AMBER_T if guard else PANEL, line=None, radius=0.1)
    tb(s, x + 0.1, y + 0.04, 1.2, 0.22, [{"t": r[0], "size": 8.5, "bold": True, "color": INK}])
    tb(s, x + 1.1, y + 0.04, 1.22, 0.22, [{"t": r[2], "size": fit(r[2], 1.15, 9, 7), "bold": True, "color": AMBER if guard else GREEN, "align": PP_ALIGN.RIGHT}])
    tb(s, x + 0.1, y + 0.28, 2.22, 0.34, [{"t": r[1], "size": 7.2, "color": GREY}])
box(s, 0.3, 4.04, 4.9, 0.6, fill=GREEN_T, line=None, radius=0.1)
tb(s, 0.45, 4.06, 2.9, 0.56, [{"t": rows[6][0], "size": 9.5, "bold": True, "color": INK, "after": 1}, {"t": rows[6][1], "size": 7.5, "color": GREY}], anchor=MSO_ANCHOR.MIDDLE)
tb(s, 3.3, 4.06, 1.8, 0.56, [{"t": rows[6][2], "size": 17, "bold": True, "color": GREEN, "align": PP_ALIGN.RIGHT}], anchor=MSO_ANCHOR.MIDDLE)
# right: the proposed business model as three pricing cards
tb(s, 5.45, 1.52, 4.2, 0.26, [{"t": "Proposed business model", "size": 10.5, "bold": True, "color": INK}])
model = [("Per file", "Lenders pay per assessed file", "SaaS on the lender's Google Cloud or ours. The value is officer hours saved and files a bank could not underwrite before.", BLUE),
         ("Per market", "Policy packs as a maintained subscription", "Rule changes, programmes and statement patterns, kept current for each market.", GREEN),
         ("Free", "Owner portal", "Ready-to-lend applicants arrive with a complete file, which is the lender's acquisition channel.", AMBER)]
for i, (tag, t, b, col) in enumerate(model):
    y = 1.84 + i * 0.94
    box(s, 5.45, y, 4.25, 0.86, fill=WHITE, line=LINE, radius=0.08)
    box(s, 5.45, y, 1.1, 0.86, fill=col, line=None, radius=0.08)
    tb(s, 5.45, y, 1.1, 0.86, [{"t": tag, "size": 12, "bold": True, "color": WHITE, "align": PP_ALIGN.CENTER}], anchor=MSO_ANCHOR.MIDDLE)
    tb(s, 6.65, y + 0.03, 2.97, 0.8, [{"t": t, "size": 9, "bold": True, "color": INK, "after": 2}, {"t": b, "size": 7.8, "color": TXT}], anchor=MSO_ANCHOR.MIDDLE)
source(s, "Gemini cost from the live run log at Gemini 3.8 Flash list price. The deployed demo runs under a USD 2.5 AI spend cap (USD 0.42 used so far).", y=4.8)

# ================================================================ 17. Performance: the work automated, counted
s = T[12]
set_heading(s, "Prototype performance: the work it automates, counted")
big = [("8", "businesses in 5 markets on the live app"), ("92", "documents, 129 pages read"), ("718", "memo figures, 0 unsourced"),
       ("16", "questions asked on every file"), ("43", "country requirements checked"), ("~2 min", "per file on a cold Gemini run")]
for i, (n, t) in enumerate(big):
    x = 0.3 + i * 1.584
    box(s, x, 1.13, 1.48, 0.86, fill=PANEL, line=None, radius=0.08)
    tb(s, x + 0.1, 1.15, 1.3, 0.42, [{"t": n, "size": 21, "bold": True, "color": BLUE}])
    tb(s, x + 0.1, 1.58, 1.3, 0.38, [{"t": t, "size": 7.5}])
rows = [
    ["Business", "Mkt", "Docs", "Figures", "Objections", "Grade", "Limit"],
    ["Kopi & Crumb Bakehouse", "SG", "10", "82", "1", "A", "SGD 127K"],
    ["Ongi Sikdang", "KR", "9", "82", "2", "A", "KRW 70M"],
    ["Warung Ibu Sari", "ID", "20", "85", "0", "B", "IDR 27M"],
    ["Aling Nena's Sari-Sari", "PH", "9", "78", "2", "B", "PHP 107K"],
    ["Cà phê Gió Biển", "VN", "8", "86", "3", "C", "VND 214M"],
    ["Laundry Kilat Bersih", "ID", "8", "84", "4", "C", "IDR 50M"],
    ["Linh Fashion Online", "VN", "16", "146", "16", "D", "not eligible"],
    ["Reyes Auto Repair", "PH", "12", "75", "11", "D", "not eligible"],
]
# left: every demo file as one row of marks, graded by the same engine
box(s, 0.3, 2.1, 6.1, 3.08, fill=WHITE, line=LINE, radius=0.03)
GCOL = {"A": GREEN, "B": BLUE, "C": AMBER, "D": RED}
hx = [(0.42, 0.5, rows[0][5]), (0.95, 1.7, rows[0][0]), (2.72, 0.4, rows[0][1]), (3.14, 0.4, rows[0][2]), (3.6, 1.2, rows[0][3]), (4.86, 0.9, rows[0][4]), (5.62, 0.75, rows[0][6])]
for x, w, t in hx:
    tb(s, x, 2.15, w, 0.2, [{"t": t.upper(), "size": 6.5, "bold": True, "color": GREY}])
rule(s, 0.42, 2.37, 6.28, 2.37, color=LINE)
for ri, (name, mkt, docs, figs, objs, grade, limit) in enumerate(rows[1:]):
    y = 2.42 + ri * 0.262
    col = GCOL[grade]
    label(s, 0.47, y + 0.015, 0.21, 0.21, grade, fill=col, color=WHITE, size=7.5, shape=MSO_SHAPE.OVAL)
    tb(s, 0.95, y, 1.75, 0.24, [{"t": name, "size": 8, "bold": True, "color": INK}], anchor=MSO_ANCHOR.MIDDLE)
    label(s, 2.72, y + 0.035, 0.32, 0.17, mkt, fill=PANEL, color=GREY, size=6.5, radius=0.5)
    tb(s, 3.14, y, 0.35, 0.24, [{"t": docs, "size": 8, "color": TXT}], anchor=MSO_ANCHOR.MIDDLE)
    hbar(s, 3.6, y + 0.085, 0.8, int(figs) / 146, color=BLUE, h=0.07, track=PANEL)
    tb(s, 4.43, y, 0.38, 0.24, [{"t": figs, "size": 8, "color": TXT}], anchor=MSO_ANCHOR.MIDDLE)
    hbar(s, 4.86, y + 0.085, 0.45, int(objs) / 16, color=RED if grade == "D" else AMBER, h=0.07, track=PANEL)
    tb(s, 5.34, y, 0.28, 0.24, [{"t": objs, "size": 8, "color": TXT}], anchor=MSO_ANCHOR.MIDDLE)
    tb(s, 5.62, y, 0.75, 0.24, [{"t": limit, "size": 7.5, "bold": True, "color": RED if grade == "D" else INK}], anchor=MSO_ANCHOR.MIDDLE)
tb(s, 0.42, 4.56, 5.9, 0.6, [
    {"t": "Grades spread A to D from the same engine: two clean files get A, two risky files are not eligible until the objections are answered.", "size": 7.5, "color": TXT, "after": 2},
    {"t": "Replay of all 8 files on the deployed app: 8–19 s each, USD 0.", "size": 7.5, "color": TXT},
])
# right: the earlier live benchmark as comparison bars
box(s, 6.55, 2.1, 3.15, 3.08, fill=PANEL, line=None, radius=0.03)
tb(s, 6.67, 2.15, 2.95, 0.36, [{"t": "Earlier live benchmark (Gemini, 3 businesses, 43 documents)", "size": 8.5, "bold": True, "color": INK}])
tb(s, 6.67, 2.58, 2.95, 0.2, [{"t": "Untraceable numbers", "size": 8, "bold": True, "color": INK}])
for k, (who, frac, val, col) in enumerate([("Single-prompt memo", 0.77, "77% (62)", RED), ("LedgerLens", 0.0, "0% (0)", GREEN)]):
    y = 2.8 + k * 0.23
    tb(s, 6.67, y, 1.2, 0.2, [{"t": who, "size": 7.5, "color": TXT, "bold": k == 1}], anchor=MSO_ANCHOR.MIDDLE)
    hbar(s, 7.9, y + 0.06, 1.05, frac, color=col, h=0.08, track=WHITE)
    tb(s, 9.0, y, 0.66, 0.2, [{"t": val, "size": 7.5, "bold": True, "color": col}], anchor=MSO_ANCHOR.MIDDLE)
tb(s, 6.67, 3.34, 2.95, 0.2, [{"t": "Statement rows read", "size": 8, "bold": True, "color": INK}])
tb(s, 6.67, 3.56, 1.2, 0.2, [{"t": "with a bounding box", "size": 7.5, "color": TXT}], anchor=MSO_ANCHOR.MIDDLE)
hbar(s, 7.9, 3.62, 1.05, 1.0, color=GREEN, h=0.08, track=WHITE)
tb(s, 9.0, 3.56, 0.66, 0.2, [{"t": "481 / 481", "size": 7.5, "bold": True, "color": GREEN}], anchor=MSO_ANCHOR.MIDDLE)
tb(s, 6.67, 3.88, 2.95, 0.45, [{"t": "The clean file (Warung Ibu Sari) drew 0 objections; risky files are capped by policy.", "size": 7.5, "color": TXT}])
rule(s, 6.67, 4.38, 9.58, 4.38, color=LINE)
tb(s, 6.67, 4.42, 2.95, 0.74, [{"t": "Honest limits: synthetic, born-digital documents; we tuned on these cases, so this is not a blind test. Production needs a pilot on real files.", "size": 7, "italic": True, "color": GREY}])

# ================================================================ 18. Scalability and future
s = T[13]
set_heading(s, "Scalability and the path to adoption")
phases = [
    ("Pilot", "One lender, one market, shadow mode next to human underwriters. Measure time per file, agreement with decisions, objections accepted.", BLUE_T),
    ("Production", "Loan-origination and core-banking APIs; live bureau (CIC, SLIK, CBS) and tax connectors behind consent; lender SSO.", GREEN_T),
    ("Regional", "New market = rule pack + statement patterns, no new code. Regional deployments for data residency; per-lender tenants.", AMBER_T),
]
# roadmap: three arrow-shaped stages, each with its scope underneath
step = chevrons(s, 1.15, [t for t, _b, _f in phases], [(BLUE, WHITE), (GREEN, WHITE), (AMBER, WHITE)])
for i, (t, b, f) in enumerate(phases):
    x = 0.3 + i * step
    box(s, x + 0.04, 1.62, step - 0.1, 0.88, fill=f, line=None, radius=0.06)
    tb(s, x + 0.16, 1.64, step - 0.34, 0.84, [{"t": b, "size": 8.5}], anchor=MSO_ANCHOR.MIDDLE)
scales = ["Stateless Cloud Run service; state in Firestore and Cloud Storage.",
          "Country and lender rules are data (43 requirements today), versioned and auditable.",
          "Cost per file is bounded: cache, a persisted spend cap, Flash by default.",
          "Identity Platform tenants isolate lenders from day one."]
trusted = ["A person signs every decision; the model never sets grade or limit.",
           "Underwriter rulings re-weight the Challenger's checklist (feedback loop).",
           "Every call is traced: model, prompt version, tokens, cost.",
           "Next: real government connectors (IRAS, GDT, DJP, BIR, NTS) with consent, and model-risk reviews per lender."]
for x, title, items, col, planned in [(0.3, "Why it scales", scales, BLUE, ()), (5.1, "Why it stays trusted", trusted, GREEN, (3,))]:
    box(s, x, 2.64, 4.6, 1.6, fill=WHITE, line=LINE, radius=0.04)
    tb(s, x + 0.14, 2.69, 4.3, 0.26, [{"t": title, "size": 10.5, "bold": True, "color": col}])
    ticklist(s, x + 0.16, 3.0, 4.3, items, color=col, size=8.3, gap=0.06, planned=planned)

box(s, 0.3, 4.36, 9.4, 0.84, fill=BLUE_T, line=None, radius=0.06)
tb(s, 0.44, 4.36, 1.35, 0.84, [{"t": "What a pilot measures", "size": 10, "bold": True, "color": INK}], anchor=MSO_ANCHOR.MIDDLE)
measures = "Officer time per file · time to decision · share of files complete at first submission · objections accepted by underwriters · agreement between LedgerLens grade and the final decision · approvals for applicants with no bureau history."
for i, m in enumerate(measures.rstrip(".").split(" · ")):
    label(s, 1.85 + (i % 3) * 2.62, 4.44 + (i // 3) * 0.36, 2.54, 0.31, m[0].upper() + m[1:], fill=WHITE, color=INK, size=7.2, bold=False, radius=0.3)

# ================================================================ 19. For every small business (three slides)
SKY = RGBColor(0x9D, 0xBB, 0xFF)
s = D_OWNERS
set_heading(s, "For every small business (1/3): loan-ready before the bank")
headline(s, "Any owner can use LedgerLens to get loan-ready before walking into a bank.")
# left: the effort it takes, as a dark hero panel
box(s, 0.3, 1.55, 3.1, 3.62, fill=INK, line=None, radius=0.04)
tb(s, 0.48, 1.64, 2.75, 0.22, [{"t": "NO BANK INVOLVED YET", "size": 7.5, "bold": True, "color": SKY}])
hero = [("3 steps", "upload, reading, requirements: about 5 minutes of the owner's time"),
        ("~2 min", "for a first reading of their documents"),
        ("5 markets", "Singapore, Vietnam, Indonesia, the Philippines and Korea, each with its own checklist")]
for i, (v, c) in enumerate(hero):
    y = 1.95 + i * 1.06
    tb(s, 0.48, y, 2.75, 0.5, [{"t": v, "size": 26, "bold": True, "color": WHITE}])
    tb(s, 0.48, y + 0.5, 2.75, 0.4, [{"t": c, "size": 8.5, "color": SKY}])
    if i < 2:
        rule(s, 0.48, y + 0.98, 3.22, y + 0.98, color=RGBColor(0x33, 0x44, 0x6B))
# right: what the owner gets
tb(s, 3.6, 1.52, 6.1, 0.22, [{"t": "WHAT AN OWNER GETS", "size": 7.5, "bold": True, "color": GREY}])
gets = [("Country checklist", "What lenders in their country require, item by item, and which items are already met."),
        ("What is missing", "Every gap has its own upload button; the file is read again when a document is added."),
        ("Indicative limit and grade", "How much they could borrow under that country's policy, before any lender looks."),
        ("How the grade is built", "Points earned on each factor, and what to fix to reach the next grade."),
        ("Their own cash flow", "Money in and out by month, read from their pages, next to what similar businesses borrowed."),
        ("A plain letter", "After a lender decides: the outcome and each document still needed, in their language.")]
for i, (t, b) in enumerate(gets):
    x = 3.6 + (i % 3) * 2.05
    y = 1.78 + (i // 3) * 1.72
    last = i == 5
    box(s, x, y, 1.95, 1.62, fill=AMBER_T if last else GREEN_T, line=None, radius=0.07)
    num_dot(s, x + 0.12, y + 0.12, i + 1, fill=AMBER if last else GREEN, d=0.3, size=10)
    tb(s, x + 0.12, y + 0.5, 1.72, 0.36, [{"t": t, "size": 9.5, "bold": True, "color": INK}])
    tb(s, x + 0.12, y + 0.86, 1.72, 0.74, [{"t": b, "size": 8, "color": TXT}])
label(s, 8.55, 3.63, 1.02, 0.2, "after a decision", fill=AMBER, color=WHITE, size=6.5, radius=0.5)
notes(s, "(0:25) The owner side stands on its own. Before any bank is involved, an owner uploads what they already keep and, in about two minutes, "
         "sees the checklist lenders in their country use, what is missing, an indicative grade and limit, and what to fix to reach the next grade. "
         "It takes three steps and about five minutes of their time.")

s = D_OWN2
set_heading(s, "For every small business (2/3): the owner's steps")
chevrons(s, 1.15, ["Upload documents", "Reading", "Requirements", "Ready to apply"],
         [(GREEN_T, GREEN), (GREEN_T, GREEN), (GREEN_T, GREEN), (GREEN, WHITE)], h=0.36, size=9.5)
SW = 4.62
SH = SW * 1012 / 1800
pic(s, "owner_overview.jpg", 0.3, 1.62, w=SW)
pic(s, "owner_requirements.jpg", 5.08, 1.62, w=SW)
marks = [(0.3, 0.455, 0.275, 1), (0.3, 0.865, 0.275, 2), (5.08, 0.585, 0.262, 3), (5.08, 0.565, 0.437, 4), (5.08, 0.81, 0.372, 5)]
for ox, fx, fy, n in marks:
    box(s, ox + SW * fx - 0.16, 1.62 + SH * fy - 0.16, 0.32, 0.32, fill=WHITE, line=None, shape=MSO_SHAPE.OVAL)
    num_dot(s, ox + SW * fx - 0.13, 1.62 + SH * fy - 0.13, n, fill=GREEN, d=0.26, size=9)
legend = [("Indicative limit", "SGD 127K at 8% over 36 months, sized by Singapore's policy."),
          ("Businesses like yours", "What similar businesses borrowed (a synthetic cohort in the demo)."),
          ("Readiness", "100% of required items met: ready for the lender."),
          ("The lender's own checklist", "Each requirement lists the documents that meet it, or an upload button."),
          ("Privacy first", "Account numbers are masked before a page is read.")]
for i, (t, b) in enumerate(legend):
    x = 0.3 + i * 1.9
    num_dot(s, x, 4.37, i + 1, fill=GREEN, d=0.24, size=8.5)
    tb(s, x + 0.3, 4.33, 1.55, 0.85, [{"t": t, "size": 8.5, "bold": True, "color": INK, "after": 1}, {"t": b, "size": 7.5, "color": TXT}])
notes(s, "(0:25) This is the owner's own screen for Kopi and Crumb Bakehouse in Singapore. On the left, an indicative limit of 127 thousand Singapore dollars "
         "and what similar businesses borrowed. On the right, the same checklist the lender will use: every requirement shows the documents that meet it, "
         "or an upload button when something is missing. Here all required items are met, so the file is ready for the lender.")

s = D_OWN3
set_heading(s, "For every small business (3/3): reach and model")
headline(s, "Free for owners, paid by lenders: a complete file is a ready applicant.")
pays = [("Owners", "Free", "The self-check, the checklist and the indicative limit cost the owner nothing.", GREEN, GREEN_T),
        ("Lenders", "Per assessed file", "The lender pays when it assesses a file; the owner portal is its acquisition channel.", BLUE, BLUE_T),
        ("Coverage", "5 markets", "Singapore, Vietnam, Indonesia, the Philippines, Korea: one rule pack each, 43 requirements in all.", AMBER, AMBER_T)]
for i, (who, v, b, col, tint) in enumerate(pays):
    x = 0.3 + i * 3.2
    box(s, x, 1.55, 3.0, 1.12, fill=tint, line=None, radius=0.06)
    tb(s, x + 0.15, 1.6, 2.7, 0.2, [{"t": who.upper(), "size": 7.5, "bold": True, "color": col}])
    tb(s, x + 0.15, 1.8, 2.7, 0.4, [{"t": v, "size": 19, "bold": True, "color": INK}])
    tb(s, x + 0.15, 2.22, 2.7, 0.42, [{"t": b, "size": 8, "color": TXT}])
# channels (planned)
box(s, 0.3, 2.8, 9.4, 0.66, fill=PANEL, line=None, radius=0.06)
tb(s, 0.44, 2.8, 1.25, 0.66, [{"t": "Reaching owners", "size": 9.5, "bold": True, "color": INK, "after": 1}, {"t": "planned channels", "size": 7, "italic": True, "color": AMBER}], anchor=MSO_ANCHOR.MIDDLE)
channels = ["A lender's own site: a link to self-check before the branch visit",
            "Marketplaces and payment apps where sellers already keep their records",
            "Accountants, trade associations and government small-business desks"]
for i, c in enumerate(channels):
    label(s, 1.8 + i * 2.62, 2.9, 2.52, 0.46, c, fill=WHITE, color=INK, size=7.5, bold=False, radius=0.2)
# built today vs planned
built = ["Consent in the local language, under local privacy law",
         "Upload of statements, dashboards, receipts, papers and photos",
         "First reading in about 2 minutes; account numbers masked",
         "Indicative grade and limit, cash flow, similar businesses' loans",
         "Country checklist with an upload button on every missing item"]
planned = ["Email sign-in for owners (the demo uses demo accounts)",
           "Live bureau and tax connectors, with the owner's consent",
           "The lender's own anonymised loan book in place of the synthetic cohort",
           "One file sent to several lenders, to compare offers"]
for x, title, items, col, pl in [(0.3, "Built today", built, GREEN, ()), (5.1, "Planned", planned, AMBER, (0, 1, 2, 3))]:
    box(s, x, 3.6, 4.6, 1.6, fill=WHITE, line=LINE, radius=0.04)
    tb(s, x + 0.14, 3.65, 4.3, 0.26, [{"t": title, "size": 10.5, "bold": True, "color": col}])
    ticklist(s, x + 0.16, 3.96, 4.3, items, color=col, size=8.3, gap=0.06, planned=pl)
notes(s, "(0:20) The owner portal is free. Lenders pay per assessed file, and for them the portal is an acquisition channel: applicants arrive with a complete, "
         "already-read file. What you see is built today for five markets. Email sign-in, live bureau and tax connectors, and sending one file to several lenders are next.")

# ================================================================ 20. Links
s = T[14]
set_heading(s, "Submission links")
links = [
    ("GitHub repository", REPO_URL, "README: what it does, architecture, how to run locally without a key, synthetic data generator."),
    ("Demo video (3–4 min)", VIDEO_URL, "The full lender flow: registration, run, evidence, grade and limit, Challenger, government-record checks, decision."),
    ("Live app (Cloud Run)", APP_URL, "Sign in with a demo account: Business owner, or Lender staff → Bank A / Bank B. Demo cases load on first sign-in."),
    ("Pre-analysed team workspace", TEAM_DEMO_URL, "Opens the same workspace on any browser with all 8 files already analysed."),
]
y = 1.15
for t, url, note in links:
    box(s, 0.3, y, 9.4, 0.92, fill=PANEL, line=None)
    tb(s, 0.45, y + 0.08, 3.6, 0.3, [{"t": t, "size": 11, "bold": True, "color": INK}])
    b = tb(s, 0.45, y + 0.42, 4.4, 0.4, [{"t": url, "size": 8.5, "color": BLUE}])
    b.text_frame.paragraphs[0].runs[0].hyperlink.address = url
    tb(s, 5.0, y + 0.12, 4.6, 0.72, [{"t": note, "size": 8.5}], anchor=MSO_ANCHOR.MIDDLE)
    y += 1.02

# ================================================================ assemble
final = [T[1], D_PROBLEM, T[3], D_IMPACT, T[4], T[5], D_FEAT2, T[6], T[7], T[8], D_EDGE, T[9], T[10], T[11], *D_SNAP, T[12], T[13], D_EXPERTS, D_OWNERS, D_OWN2, D_OWN3, T[14], T[16]]
order(final)
prs.save(OUT)
print("saved", OUT, len(prs.slides), "slides")
