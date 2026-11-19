# -*- coding: utf-8 -*-
"""把 docs 下的 Markdown 渲染成 A4 排版的 DOCX（封面 + 表格 + 代码块 + 插图）。

用法：
    python tools/build_docx.py                       # 默认渲染 PRD.md
    python tools/build_docx.py docs/API-Protocol.md docs/API-Protocol.docx

封面上的小标签、脚注和页脚文案，由 Markdown 头部的注释指定：
    <!-- tag: V1.0 · 联调可用 -->
    <!-- footer: 小伴 · 接口协议 V1.0 -->
    <!-- note: 一句话说明 -->
"""
import os
import re
import sys

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor, Emu
from docx.enum.text import WD_TAB_ALIGNMENT

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MD = os.path.join(ROOT, "docs", "PRD.md")
OUT = os.path.join(ROOT, "docs", "PRD.docx")

INK = RGBColor(0x26, 0x26, 0x2E)
MUTED = RGBColor(0x6E, 0x6A, 0x63)
FAINT = RGBColor(0x9A, 0x94, 0x8A)
TEAL = RGBColor(0x2F, 0x6F, 0x6B)
ORANGE = RGBColor(0xC8, 0x6A, 0x2E)

FONT = "微软雅黑"
MONO = "Consolas"

TEXT_W = 16.6  # cm


# ------------------------------------------------------------------ md 解析
def parse(md_text):
    lines = md_text.splitlines()
    blocks, i = [], 0
    while i < len(lines):
        raw = lines[i]
        line = raw.strip()
        if not line:
            i += 1
            continue
        if line.startswith("```"):
            lang = line[3:].strip()
            i += 1
            buf = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                buf.append(lines[i])
                i += 1
            i += 1
            if lang != "mermaid":
                blocks.append(("code", "\n".join(buf)))
            continue
        m = re.match(r"<!--\s*fig:\s*(.+?)\s*\|\s*(.+?)\s*-->", line)
        if m:
            blocks.append(("fig", m.group(1), m.group(2)))
            i += 1
            continue
        m = re.match(r"<!--\s*(tag|note|footer|label):\s*(.+?)\s*-->", line)
        if m:
            blocks.append(("meta", m.group(1), m.group(2)))
            i += 1
            continue
        if line == "---":
            blocks.append(("hr",))
            i += 1
            continue
        m = re.match(r"^(#{1,4})\s+(.*)$", line)
        if m:
            blocks.append(("h%d" % len(m.group(1)), m.group(2)))
            i += 1
            continue
        if line.startswith(">"):
            buf = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                buf.append(lines[i].strip()[1:].strip())
                i += 1
            blocks.append(("quote", " ".join(buf)))
            continue
        if line.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
                    rows.append(cells)
                i += 1
            blocks.append(("table", rows))
            continue
        if re.match(r"^[-*]\s+", line):
            items = []
            while i < len(lines) and re.match(r"^[-*]\s+", lines[i].strip()):
                items.append(re.sub(r"^[-*]\s+", "", lines[i].strip()))
                i += 1
            blocks.append(("ul", items))
            continue
        if re.match(r"^\d+\.\s+", line):
            items = []
            while i < len(lines) and re.match(r"^\d+\.\s+", lines[i].strip()):
                items.append(lines[i].strip())
                i += 1
            blocks.append(("ol", items))
            continue
        # 普通段落：合并到空行为止
        buf = [line]
        i += 1
        while i < len(lines):
            nxt = lines[i].strip()
            if (not nxt or nxt.startswith("#") or nxt.startswith("|") or nxt.startswith(">")
                    or nxt.startswith("```") or nxt.startswith("<!--") or nxt == "---"
                    or re.match(r"^[-*]\s+", nxt) or re.match(r"^\d+\.\s+", nxt)):
                break
            buf.append(nxt)
            i += 1
        blocks.append(("p", "".join(buf)))
    return blocks


# ------------------------------------------------------------------ xml 工具
def _insert_before(parent, el, successors):
    for tag in successors:
        found = parent.find(qn(tag))
        if found is not None:
            found.addprevious(el)
            return
    parent.append(el)


P_BDR_AFTER = ("w:shd", "w:tabs", "w:suppressAutoHyphens", "w:kinsoku", "w:wordWrap",
               "w:overflowPunct", "w:topLinePunct", "w:autoSpaceDE", "w:autoSpaceDN",
               "w:bidi", "w:adjustRightInd", "w:snapToGrid", "w:spacing", "w:ind",
               "w:contextualSpacing", "w:mirrorIndents", "w:suppressOverlap", "w:jc",
               "w:textDirection", "w:textAlignment", "w:textboxTightWrap", "w:outlineLvl",
               "w:divId", "w:cnfStyle", "w:rPr", "w:sectPr", "w:pPrChange")


def para_border(p, sides, color, sz=8, space=4):
    pPr = p._p.get_or_add_pPr()
    pBdr = pPr.find(qn("w:pBdr"))
    if pBdr is None:
        pBdr = OxmlElement("w:pBdr")
        _insert_before(pPr, pBdr, P_BDR_AFTER)
    for side in sides:
        el = OxmlElement("w:%s" % side)
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), str(sz))
        el.set(qn("w:space"), str(space))
        el.set(qn("w:color"), color)
        pBdr.append(el)


def para_shading(p, color):
    pPr = p._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), color)
    _insert_before(pPr, shd, ("w:tabs", "w:suppressAutoHyphens", "w:kinsoku", "w:wordWrap",
                              "w:overflowPunct", "w:topLinePunct", "w:autoSpaceDE",
                              "w:autoSpaceDN", "w:bidi", "w:adjustRightInd", "w:snapToGrid",
                              "w:spacing", "w:ind", "w:contextualSpacing", "w:mirrorIndents",
                              "w:suppressOverlap", "w:jc", "w:textDirection", "w:textAlignment",
                              "w:textboxTightWrap", "w:outlineLvl", "w:divId", "w:cnfStyle",
                              "w:rPr", "w:sectPr", "w:pPrChange"))


def cell_bg(cell, color):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), color)
    _insert_before(tcPr, shd, ("w:noWrap", "w:tcMar", "w:textDirection", "w:tcFitText",
                               "w:vAlign", "w:hideMark"))


def cell_margins(table, top=48, bottom=48, left=100, right=100):
    tblPr = table._tbl.tblPr
    mar = OxmlElement("w:tblCellMar")
    for side, val in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
        el = OxmlElement("w:%s" % side)
        el.set(qn("w:w"), str(val))
        el.set(qn("w:type"), "dxa")
        mar.append(el)
    _insert_before(tblPr, mar, ("w:tblLook", "w:tblCaption", "w:tblDescription"))


def table_borders(table, color="DCD6CB", sz=4):
    tblPr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement("w:%s" % side)
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), str(sz))
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), color)
        borders.append(el)
    _insert_before(tblPr, borders, ("w:shd", "w:tblLayout", "w:tblCellMar", "w:tblLook"))


def repeat_header(row):
    trPr = row._tr.get_or_add_trPr()
    el = OxmlElement("w:tblHeader")
    el.set(qn("w:val"), "true")
    trPr.append(el)


def cant_split(row):
    trPr = row._tr.get_or_add_trPr()
    el = OxmlElement("w:cantSplit")
    el.set(qn("w:val"), "true")
    trPr.append(el)


def add_field(p, instr, size=8, color=None):
    def _run():
        r = p.add_run()
        style_run(r, size=size, color=color or FAINT)
        return r

    r1 = _run()
    fc = OxmlElement("w:fldChar")
    fc.set(qn("w:fldCharType"), "begin")
    r1._r.append(fc)

    r2 = _run()
    it = OxmlElement("w:instrText")
    it.set(qn("xml:space"), "preserve")
    it.text = instr
    r2._r.append(it)

    r3 = _run()
    fc = OxmlElement("w:fldChar")
    fc.set(qn("w:fldCharType"), "separate")
    r3._r.append(fc)

    r4 = _run()
    t = OxmlElement("w:t")
    t.text = "1"
    r4._r.append(t)

    r5 = _run()
    fc = OxmlElement("w:fldChar")
    fc.set(qn("w:fldCharType"), "end")
    r5._r.append(fc)


# ------------------------------------------------------------------ 排版
def style_run(run, size=10.5, bold=False, color=INK, font=FONT, italic=False):
    run.font.name = font
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.color.rgb = color
    rPr = run._element.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.append(rFonts)
    rFonts.set(qn("w:eastAsia"), font)
    rFonts.set(qn("w:ascii"), font)
    rFonts.set(qn("w:hAnsi"), font)


INLINE_RE = re.compile(r"\*\*(.+?)\*\*|`([^`]+)`")


def _emit_inline(p, text, size, color, bold):
    pos = 0
    for m in INLINE_RE.finditer(text):
        if m.start() > pos:
            r = p.add_run(text[pos:m.start()])
            style_run(r, size=size, bold=bold, color=color)
        if m.group(1) is not None:
            _emit_inline(p, m.group(1), size, color, True)
        else:
            r = p.add_run(m.group(2))
            style_run(r, size=size - 0.5, bold=bold, color=RGBColor(0x8A, 0x54, 0x2E), font=MONO)
        pos = m.end()
    if pos < len(text):
        r = p.add_run(text[pos:])
        style_run(r, size=size, bold=bold, color=color)


def add_inline(p, text, size=10.5, color=INK, base_bold=False):
    """支持 **粗体**、`代码`，以及两者嵌套。"""
    _emit_inline(p, text, size, color, base_bold)


def body_para(doc, spacing_after=4, line=1.42):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.space_before = Pt(0)
    pf.space_after = Pt(spacing_after)
    pf.line_spacing = line
    return p


def heading(doc, text, level):
    p = doc.add_paragraph(style="Heading 1" if level == 1 else ("Heading 2" if level == 2 else "Heading 3"))
    pf = p.paragraph_format
    pf.keep_with_next = True
    if level == 1:
        pf.space_before = Pt(18)
        pf.space_after = Pt(9)
        r = p.add_run(text)
        style_run(r, size=15.5, bold=True, color=TEAL)
        para_border(p, ("left",), "C86A2E", sz=18, space=8)
        pf.left_indent = Cm(0.3)
    elif level == 2:
        pf.space_before = Pt(12)
        pf.space_after = Pt(4)
        r = p.add_run(text)
        style_run(r, size=11.6, bold=True, color=RGBColor(0x1F, 0x4F, 0x4B))
    else:
        pf.space_before = Pt(9)
        pf.space_after = Pt(3)
        r = p.add_run(text)
        style_run(r, size=10.6, bold=True, color=RGBColor(0x8A, 0x54, 0x2E))
    return p


def add_bullet(doc, text, numbered=False):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.space_before = Pt(0)
    pf.space_after = Pt(3)
    pf.line_spacing = 1.42
    pf.left_indent = Cm(0.9)
    pf.first_line_indent = Cm(-0.55)
    pf.tab_stops.add_tab_stop(Cm(0.9))
    if numbered:
        m = re.match(r"^(\d+\.)\s+(.*)$", text)
        num, body = (m.group(1), m.group(2)) if m else ("·", text)
        r = p.add_run(num + "\u2002")
        style_run(r, size=10.2, bold=True, color=ORANGE)
        add_inline(p, body, size=10.5)
    else:
        box = re.match(r"^\[( |x|X)\]\s*(.*)$", text)
        if box:
            mark = "□" if box.group(1) == " " else "■"
            r = p.add_run(mark)
            style_run(r, size=10, bold=False, color=RGBColor(0x9A, 0x94, 0x8A))
            r = p.add_run("\t")
            style_run(r, size=10.5)
            add_inline(p, box.group(2), size=10.5)
            return p
        r = p.add_run("·")
        style_run(r, size=12, bold=True, color=RGBColor(0xC8, 0x6A, 0x2E))
        r = p.add_run("\t")
        style_run(r, size=10.5)
        add_inline(p, text, size=10.5)
    return p


def add_quote(doc, text):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.left_indent = Cm(0.4)
    pf.space_before = Pt(2)
    pf.space_after = Pt(4)
    pf.line_spacing = 1.5
    pf.keep_together = True
    add_inline(p, text, size=10.3, color=RGBColor(0x5E, 0x5A, 0x52))
    para_border(p, ("left",), "E0A16B", sz=18, space=10)
    para_shading(p, "FBF6EF")
    return p


def add_table(doc, rows):
    header, body = rows[0], rows[1:]
    ncol = len(header)
    table = doc.add_table(rows=1, cols=ncol)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    table_borders(table)
    cell_margins(table)

    widths = {2: [24, 76], 3: [18, 34, 48], 4: [12, 27, 30, 31],
              5: [10, 26, 19, 22, 23]}.get(ncol, [100 // ncol] * ncol)
    total = sum(widths)

    def fill(row, cells, is_head):
        for idx, text in enumerate(cells):
            cell = row.cells[idx]
            cell.width = Cm(TEXT_W * widths[idx] / total)
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.28
            add_inline(p, text, size=8.8, color=TEAL if is_head else INK, base_bold=is_head)
            if is_head:
                cell_bg(cell, "EDF4F2")
            elif idx == 0:
                cell_bg(cell, "FAF8F4")

    fill(table.rows[0], header, True)
    repeat_header(table.rows[0])
    for cells in body:
        r = table.add_row()
        fill(r, cells, False)
    keep = len(table.rows) <= 9
    for idx, row in enumerate(table.rows):
        cant_split(row)
        if keep and idx < len(table.rows) - 1:
            for cell in row.cells:
                for p in cell.paragraphs:
                    p.paragraph_format.keep_with_next = True
    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_after = Pt(2)
    spacer.paragraph_format.space_before = Pt(0)
    spacer.paragraph_format.line_spacing = 1.0
    r = spacer.add_run("")
    style_run(r, size=5)
    return table


def add_figure(doc, path, caption):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True
    run = p.add_run()
    run.add_picture(os.path.join(ROOT, "docs", path), width=Cm(13.2))
    cap = doc.add_paragraph()
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap.paragraph_format.space_before = Pt(0)
    cap.paragraph_format.space_after = Pt(10)
    add_inline(cap, caption, size=8.6, color=FAINT)


def add_code(doc, text):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.left_indent = Cm(0.3)
    pf.right_indent = Cm(0.2)
    pf.space_before = Pt(4)
    pf.space_after = Pt(8)
    pf.line_spacing = 1.02
    lines = text.split("\n")
    if len(lines) <= 24:
        pf.keep_together = True
    para_shading(p, "F8F5EF")
    para_border(p, ("left",), "D9CFBE", sz=12, space=6)
    for i, line in enumerate(lines):
        r = p.add_run(line if line else " ")
        style_run(r, size=8.0, color=RGBColor(0x3A, 0x37, 0x32), font=MONO)
        if i < len(lines) - 1:
            br = OxmlElement("w:br")
            r._r.append(br)
    return p


def page_break(doc):
    from docx.enum.text import WD_BREAK
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(0)
    p.add_run().add_break(WD_BREAK.PAGE)


def build_footer(section, text="小伴 · 产品需求文档 v0.3"):
    footer = section.footer
    p = footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(2)
    r = p.add_run(text + "　·　第 ")
    style_run(r, size=8, color=FAINT)
    add_field(p, " PAGE ")
    r = p.add_run(" 页")
    style_run(r, size=8, color=FAINT)
    para_border(p, ("top",), "E8E2D8", sz=4, space=6)


def build_cover(doc, blocks, meta=None):
    meta = meta or {}
    title, quote, table = "", "", None
    for b in blocks:
        if b[0] == "h1":
            title = b[1]
        elif b[0] == "quote":
            quote = b[1]
        elif b[0] == "table":
            table = b[1]

    for _ in range(2):
        sp = doc.add_paragraph()
        sp.paragraph_format.space_after = Pt(0)

    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(6)
    r = p.add_run(meta.get("label", "PRODUCT REQUIREMENTS DOCUMENT"))
    style_run(r, size=8, bold=True, color=RGBColor(0xC8, 0x6A, 0x2E))

    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.12
    r = p.add_run(title.replace("（精简版）", ""))
    style_run(r, size=22, bold=True, color=INK)

    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(2)
    r = p.add_run(meta.get("tag", "精简版 · v0.3"))
    style_run(r, size=10.5, color=TEAL, bold=True)

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(26)
    p.paragraph_format.space_after = Pt(26)
    para_border(p, ("bottom",), "E8E2D8", sz=6, space=1)
    r = p.add_run("")
    style_run(r, size=2)

    if quote:
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Cm(0.5)
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = 1.6
        para_border(p, ("left",), "C86A2E", sz=18, space=12)
        add_inline(p, quote, size=12, color=RGBColor(0x3A, 0x3A, 0x42))

    for _ in range(3):
        sp = doc.add_paragraph()
        sp.paragraph_format.space_after = Pt(0)

    if table:
        add_table(doc, table)

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10)
    add_inline(p, meta.get("note",
                           "本文档中的流程图使用 Mermaid 编写，可直接在 GitHub / VS Code 中渲染；"
                           "Word 版本已嵌入同一套流程的静态图。"), size=8.4, color=FAINT)
    page_break(doc)


def main():
    md_path = sys.argv[1] if len(sys.argv) > 1 else os.path.join("docs", "PRD.md")
    out_path = sys.argv[2] if len(sys.argv) > 2 else os.path.join("docs", "PRD.docx")
    if not os.path.isabs(md_path):
        md_path = os.path.join(ROOT, md_path)
    if not os.path.isabs(out_path):
        out_path = os.path.join(ROOT, out_path)

    with open(md_path, encoding="utf-8") as f:
        blocks = parse(f.read())

    meta = {b[1]: b[2] for b in blocks if b[0] == "meta"}
    doc = Document()

    # 基础样式
    normal = doc.styles["Normal"]
    normal.font.name = FONT
    normal.font.size = Pt(10.5)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)

    sec = doc.sections[0]
    sec.page_width = Cm(21)
    sec.page_height = Cm(29.7)
    sec.top_margin = Cm(2.1)
    sec.bottom_margin = Cm(2.0)
    sec.left_margin = Cm(2.2)
    sec.right_margin = Cm(2.2)
    sec.footer_distance = Cm(1.0)

    # 封面：第一个 hr 之前
    cover_end = next(i for i, b in enumerate(blocks) if b[0] == "hr")
    build_cover(doc, blocks[:cover_end], meta)
    body = [b for b in blocks[cover_end + 1:] if b[0] != "meta"]

    first_h1 = True
    for b in body:
        kind = b[0]
        if kind == "h1":
            if not first_h1:
                page_break(doc)
            first_h1 = False
            heading(doc, b[1], 1)
        elif kind == "h2":
            heading(doc, b[1], 1)
        elif kind == "h3":
            heading(doc, b[1], 2)
        elif kind == "h4":
            heading(doc, b[1], 3)
        elif kind == "p":
            p = body_para(doc)
            add_inline(p, b[1])
            if re.fullmatch(r"\*\*[^*]+\*\*", b[1]):
                p.paragraph_format.keep_with_next = True
        elif kind == "ul":
            for item in b[1]:
                add_bullet(doc, item, numbered=False)
            sp = doc.add_paragraph()
            sp.paragraph_format.space_after = Pt(0)
            sp.paragraph_format.line_spacing = 0.6
            sp.add_run("").font.size = Pt(2)
        elif kind == "ol":
            for item in b[1]:
                add_bullet(doc, item, numbered=True)
            sp = doc.add_paragraph()
            sp.paragraph_format.space_after = Pt(0)
            sp.paragraph_format.line_spacing = 0.6
            sp.add_run("").font.size = Pt(2)
        elif kind == "quote":
            add_quote(doc, b[1])
        elif kind == "table":
            add_table(doc, b[1])
        elif kind == "fig":
            add_figure(doc, b[1], b[2])
        elif kind == "code":
            add_code(doc, b[1])
        elif kind == "hr":
            pass

    build_footer(sec, meta.get("footer", "小伴 · 产品需求文档 v0.3"))
    doc.save(out_path)
    print("saved", out_path)


if __name__ == "__main__":
    main()
