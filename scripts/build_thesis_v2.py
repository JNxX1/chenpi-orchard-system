# -*- coding: utf-8 -*-
"""生成毕业论文 DOCX（v2：中文正文 + 流程说明 + 核心代码 + 最新系统截图）。

内容在 scripts/thesis_content.py 里，本文件只负责排版：
- 封面 / 评语页 / 摘要 / 目录 / 正文 / 致谢 / 参考文献 / 附录
- 代码块：Consolas 等宽 + 浅底 + 左侧色条，按“代码 X-Y”编号
- 目录页码由 tools/toc_pages.json 提供（先出稿 → 转 PDF 量页码 → 再出稿）
"""
import json
import sys
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor, Emu
from PIL import Image

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "scripts"))

OUT = BASE / "docs" / "论文-陈皮柑果园智慧管理系统.docx"
IMG = BASE / "docs" / "images" / "v2"
TOC_MAP = BASE / "tools" / "toc_pages.json"

GREEN = "24452A"
ORANGE = "E8851E"
INK = RGBColor(0x1D, 0x1D, 0x1F)
MUTED = RGBColor(0x6E, 0x6E, 0x73)
CODE_BG = "F6F7F5"


def set_run_font(run, east="宋体", size=10.5, bold=None, color=None, latin="Times New Roman"):
    run.font.name = latin
    run.font.size = Pt(size)
    if bold is not None:
        run.font.bold = bold
    if color is not None:
        run.font.color.rgb = color
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:eastAsia"), east)


def shade_par(p, fill):
    pPr = p._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    pPr.append(shd)


def par_border(p, left=False, top=False, bottom=False, color=GREEN, sz=18):
    pPr = p._p.get_or_add_pPr()
    pBdr = OxmlElement("w:pBdr")
    for side, on in (("left", left), ("top", top), ("bottom", bottom)):
        if not on:
            continue
        el = OxmlElement("w:" + side)
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), str(sz if side == "left" else 6))
        el.set(qn("w:space"), "4" if side == "left" else "2")
        el.set(qn("w:color"), color)
        pBdr.append(el)
    pPr.append(pBdr)


def body(text, indent=True, size=10.5, bold=False, align=WD_ALIGN_PARAGRAPH.JUSTIFY,
         space_after=0, line=1.3, color=None):
    p = doc.add_paragraph()
    p.alignment = align
    pf = p.paragraph_format
    pf.line_spacing = line
    pf.space_after = Pt(space_after)
    pf.space_before = Pt(0)
    if indent:
        pf.first_line_indent = Pt(21)
    run = p.add_run(text)
    set_run_font(run, size=size, bold=bold, color=color)
    return p


def h1(text):
    p = doc.add_paragraph(style="Heading 1")
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.page_break_before = True
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(14)
    run = p.add_run(text)
    set_run_font(run, east="黑体", size=16, bold=True, color=INK)


def h2(text):
    p = doc.add_paragraph(style="Heading 2")
    p.paragraph_format.space_before = Pt(11)
    p.paragraph_format.space_after = Pt(5)
    p.paragraph_format.keep_with_next = True
    run = p.add_run(text)
    set_run_font(run, east="黑体", size=12, bold=True, color=INK)


def h3(text):
    p = doc.add_paragraph(style="Heading 3")
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True
    run = p.add_run(text)
    set_run_font(run, east="黑体", size=10.5, bold=True, color=INK)


def bullet(text):
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.line_spacing = 1.3
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.first_line_indent = Pt(0)
    run = p.add_run(text)
    set_run_font(run, size=10.5)


def caption(text, size=9):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(3)
    p.paragraph_format.space_after = Pt(9)
    run = p.add_run(text)
    set_run_font(run, size=size, color=MUTED)


def table_caption(text):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_with_next = True
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(3)
    run = p.add_run(text)
    set_run_font(run, size=9, bold=True)


def shade(cell, fill):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), fill)
    tcPr.append(shd)


def table(headers, rows, widths=None, caption_text=None, font_size=8.8, left_cols=None):
    if caption_text:
        table_caption(caption_text)
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    tblPr = t._tbl.tblPr
    layout = OxmlElement("w:tblLayout")
    layout.set(qn("w:type"), "fixed")
    tblPr.append(layout)
    if widths:
        for i, w in enumerate(widths):
            t.columns[i].width = Cm(w)
    left_cols = set(left_cols if left_cols is not None else [0])
    hdr = t.rows[0]
    for i, text in enumerate(headers):
        cell = hdr.cells[i]
        cell.text = ""
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(0)
        run = p.add_run(text)
        set_run_font(run, east="黑体", size=font_size, bold=True, color=RGBColor(255, 255, 255))
        shade(cell, GREEN)
    trPr = hdr._tr.get_or_add_trPr()
    tblHeader = OxmlElement("w:tblHeader")
    tblHeader.set(qn("w:val"), "true")
    trPr.append(tblHeader)
    for r in rows:
        cells = t.add_row().cells
        for i, text in enumerate(r):
            cells[i].text = ""
            p = cells[i].paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.05
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT if i in left_cols else WD_ALIGN_PARAGRAPH.CENTER
            run = p.add_run(str(text))
            set_run_font(run, size=font_size)
    for row in t.rows:
        for cell in row.cells:
            for p in cell.paragraphs:
                p.paragraph_format.keep_with_next = True
    if widths:
        for i, w in enumerate(widths):
            for row in t.rows:
                row.cells[i].width = Cm(w)
                row.cells[i]._tc.get_or_add_tcPr().append(_tcw(w))
    doc.add_paragraph().paragraph_format.space_after = Pt(0)
    return t


def _tcw(cm):
    tcW = OxmlElement("w:tcW")
    tcW.set(qn("w:w"), str(int(cm * 567)))
    tcW.set(qn("w:type"), "dxa")
    return tcW


def figure(name, cap, width=15.2):
    path = IMG / name
    if not path.exists():
        print("MISSING FIG", name)
        return
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.keep_with_next = True
    run = p.add_run()
    run.add_picture(str(path), width=Cm(width))
    caption(cap)


WARNINGS = []


def _vwidth(s):
    """按等宽字体估算显示宽度：中文与全角符号占 2 格。"""
    return sum(2 if ord(ch) > 0x2E80 else 1 for ch in s)


BREAK_CHARS = " ，、；,)]}"


def _wrap_smart(line, limit=88):
    """超宽代码行按显示宽度折行，尽量在空格/标点处断开，续行缩进 4 格。"""
    if _vwidth(line) <= limit:
        return [line]
    parts, rest = [], line
    while _vwidth(rest) > limit and len(rest) > 8:
        w, cut = 0, 0
        for i, ch in enumerate(rest):
            w += 2 if ord(ch) > 0x2E80 else 1
            if w > limit:
                cut = i
                break
        if cut <= 8:
            cut = 8
        window_start = max(0, cut - 16)
        best = -1
        for i, ch in enumerate(rest[window_start:cut]):
            if ch in BREAK_CHARS:
                best = window_start + i + 1
        if best > 6:
            cut = best
        parts.append(rest[:cut].rstrip())
        rest = "    " + rest[cut:].lstrip()
    parts.append(rest)
    return parts


def code(cap, path, start, end, note=None, max_len=88):
    """按行号从真实源码取代码，保证论文里的代码与系统一致。"""
    src = (BASE / path).read_text(encoding="utf-8").splitlines()
    lines = src[start - 1:end]
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(7)
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.keep_with_next = True
    run = p.add_run("代码 " + cap.split("　")[0] + "　")
    set_run_font(run, east="黑体", size=9, bold=True)
    run = p.add_run(cap.split("　", 1)[1] if "　" in cap else "")
    set_run_font(run, east="黑体", size=9, bold=True)
    run = p.add_run("（" + path + "）")
    set_run_font(run, size=8.5, color=MUTED)
    rendered = []
    for line in lines:
        line = line.replace("\t", "    ").rstrip()
        if _vwidth(line) > max_len:
            WARNINGS.append(f"{path} 折行：{line[:50]}")
        rendered.extend(_wrap_smart(line, max_len))
    total = len(rendered)
    keep_all = total <= 20   # 短代码块整体不跨页；长代码块允许自然分页，避免半页空白
    for i, line in enumerate(rendered):
        p = doc.add_paragraph()
        pf = p.paragraph_format
        pf.left_indent = Cm(0.38)
        pf.first_line_indent = Pt(0)
        pf.space_before = Pt(0)
        pf.space_after = Pt(0)
        pf.line_spacing = Pt(10.4)
        pf.keep_with_next = keep_all and i < total - 1
        shade_par(p, CODE_BG)
        par_border(p, left=True, top=(i == 0), bottom=(i == total - 1))
        run = p.add_run(line if line else " ")
        set_run_font(run, east="宋体", size=8.0, latin="Consolas")
    if note:
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Cm(0.42)
        p.paragraph_format.space_before = Pt(2)
        p.paragraph_format.space_after = Pt(9)
        run = p.add_run(note)
        set_run_font(run, size=8.5, color=MUTED)
    else:
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(4)
        p.paragraph_format.line_spacing = Pt(6)


def page_number_footer(section):
    footer = section.footer
    footer.is_linked_to_previous = False
    p = footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run()
    fld1 = OxmlElement("w:fldChar")
    fld1.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = "PAGE"
    fld2 = OxmlElement("w:fldChar")
    fld2.set(qn("w:fldCharType"), "end")
    run._r.append(fld1)
    run._r.append(instr)
    run._r.append(fld2)
    set_run_font(run, size=9, color=MUTED)


def page_break():
    doc.add_page_break()


doc = Document()
sec = doc.sections[0]
sec.page_width = Cm(21)
sec.page_height = Cm(29.7)
sec.left_margin = Cm(3)
sec.right_margin = Cm(3)
sec.top_margin = Cm(2.5)
sec.bottom_margin = Cm(2.5)

normal = doc.styles["Normal"]
normal.font.name = "Times New Roman"
normal.font.size = Pt(10.5)
normal.element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
normal.paragraph_format.line_spacing = 1.3
normal.paragraph_format.space_after = Pt(0)

from thesis_content import DOC, ABSTRACT, KEYWORDS, TITLE, SUBTITLE  # noqa: E402

# ---------------- 封面 ----------------
p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_before = Pt(30)
r = p.add_run("广 东 交 通 职 业 技 术 学 院")
set_run_font(r, east="黑体", size=22, bold=True)

p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_before = Pt(18)
r = p.add_run("毕业设计（论文）")
set_run_font(r, east="黑体", size=28, bold=True)

p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_before = Pt(38)
r = p.add_run(TITLE)
set_run_font(r, east="黑体", size=22, bold=True)

p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_before = Pt(9)
r = p.add_run(SUBTITLE)
set_run_font(r, east="楷体", size=15, color=MUTED)

p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_before = Pt(40)
r = p.add_run("题目名称：陈皮柑果园智慧管理系统")
set_run_font(r, east="宋体", size=12)

info = [
    ("学　　院", "信息与人工智能学院"),
    ("专　　业", "人工智能技术应用"),
    ("班　　级", "2 班"),
    ("学生姓名", "白誉民"),
    ("学　　号", "24137050201"),
    ("指导教师", "________________"),
    ("完成日期", "2026 年 11 月"),
]
t = doc.add_table(rows=len(info), cols=2)
t.alignment = WD_TABLE_ALIGNMENT.CENTER
for i, (k, v) in enumerate(info):
    for j, text in enumerate((k, v)):
        cell = t.cell(i, j)
        cell.text = ""
        pp = cell.paragraphs[0]
        pp.alignment = WD_ALIGN_PARAGRAPH.CENTER if j == 0 else WD_ALIGN_PARAGRAPH.LEFT
        rr = pp.add_run(text)
        set_run_font(rr, size=12, bold=(j == 0))
        cell.width = Cm(4.2 if j == 0 else 8.0)

p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_before = Pt(24)
r = p.add_run("设计期限：2026 年 10 月 至 2026 年 11 月")
set_run_font(r, size=11)
page_break()


# ---------------- 评语页 ----------------
def comment_page(title, rows):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(8)
    r = p.add_run("广东交通职业技术学院毕业设计（论文）")
    set_run_font(r, east="黑体", size=14, bold=True)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(title)
    set_run_font(r, east="黑体", size=16, bold=True)
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(12)
    r = p.add_run("学生姓名：白誉民　　学号：24137050201　　专业：人工智能技术应用")
    set_run_font(r, size=10.5)
    p = doc.add_paragraph()
    r = p.add_run("题目：陈皮柑果园智慧管理系统的设计与实现")
    set_run_font(r, size=10.5)
    table(["评价项目", "分值", "评分"], rows, widths=[7.5, 3.0, 4.5], font_size=9)
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(8)
    r = p.add_run("评语：")
    set_run_font(r, east="黑体", size=11, bold=True)
    box = doc.add_table(rows=1, cols=1)
    box.style = "Table Grid"
    cell = box.cell(0, 0)
    cell.width = Cm(15)
    cell.text = "\n\n\n\n\n\n"
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p.paragraph_format.space_before = Pt(14)
    r = p.add_run("签名：________________　　日期：______ 年 ____ 月 ____ 日")
    set_run_font(r, size=10.5)


comment_page("指导教师评语", [
    ("选题与任务完成情况", "20", ""),
    ("系统功能与工作量", "25", ""),
    ("技术路线与实现质量", "25", ""),
    ("论文结构与规范性", "20", ""),
    ("创新性与应用价值", "10", ""),
])
page_break()
comment_page("答辩评语", [
    ("系统演示与功能完成度", "30", ""),
    ("技术问题回答", "25", ""),
    ("论文质量与规范", "25", ""),
    ("答辩表现", "20", ""),
])
page_break()

# ---------------- 摘要 ----------------
p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_after = Pt(10)
r = p.add_run("摘　要")
set_run_font(r, east="黑体", size=16, bold=True)
for text in ABSTRACT:
    body(text)
p = doc.add_paragraph()
p.paragraph_format.space_before = Pt(10)
r = p.add_run("关键词：")
set_run_font(r, east="黑体", size=10.5, bold=True)
r = p.add_run(KEYWORDS)
set_run_font(r, size=10.5)
page_break()

# ---------------- 目录 ----------------
p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_after = Pt(10)
r = p.add_run("目　录")
set_run_font(r, east="黑体", size=16, bold=True)

pages = {}
if TOC_MAP.exists():
    try:
        pages = json.loads(TOC_MAP.read_text(encoding="utf-8"))
    except Exception:
        pages = {}

entries = [("摘　要", 0, 0)]
for item in DOC:
    if item[0] in ("h1", "h2"):
        entries.append((item[1], 0 if item[0] == "h1" else 1, 0))
entries += [("致　谢", 0, 0), ("参考文献", 0, 0), ("附　录", 0, 0)]

for text, level, _ in entries:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.line_spacing = 1.45
    p.paragraph_format.left_indent = Cm(0.72 * level)
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.tab_stops.add_tab_stop(Cm(15.0), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
    num = pages.get(text, "")
    run = p.add_run(text + "\t" + str(num))
    set_run_font(run, size=9.6 if level == 0 else 9.2, bold=(level == 0))
page_break()

# ---------------- 正文分节 ----------------
body_sec = doc.add_section(WD_SECTION.NEW_PAGE)
body_sec.page_width = Cm(21)
body_sec.page_height = Cm(29.7)
body_sec.left_margin = Cm(3)
body_sec.right_margin = Cm(3)
body_sec.top_margin = Cm(2.5)
body_sec.bottom_margin = Cm(2.5)
body_sec.header.is_linked_to_previous = False
body_sec.footer.is_linked_to_previous = False
hp = body_sec.header.paragraphs[0]
hp.alignment = WD_ALIGN_PARAGRAPH.CENTER
hr = hp.add_run("陈皮柑果园智慧管理系统")
set_run_font(hr, size=9, color=MUTED)
page_number_footer(body_sec)
sectPr = body_sec._sectPr
pgNumType = OxmlElement("w:pgNumType")
pgNumType.set(qn("w:start"), "1")
sectPr.append(pgNumType)


def render(item):
    kind = item[0]
    if kind == "h1":
        h1(item[1])
    elif kind == "h2":
        h2(item[1])
    elif kind == "h3":
        h3(item[1])
    elif kind == "p":
        body(item[1])
    elif kind == "pn":  # 不缩进段落
        body(item[1], indent=False)
    elif kind == "b":
        for line in item[1]:
            bullet(line)
    elif kind == "code":
        code(**item[1])
    elif kind == "fig":
        figure(**item[1])
    elif kind == "tbl":
        opts = dict(item[1])
        opts["headers"] = opts.pop("header")
        table(**opts)
    elif kind == "cap":
        caption(item[1])
    elif kind == "formula":
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(6)
        p.paragraph_format.space_after = Pt(6)
        run = p.add_run(item[1])
        set_run_font(run, size=10.5, latin="Cambria Math")
    elif kind == "pb":
        page_break()
    else:
        raise ValueError(kind)


first_h1 = True
for item in DOC:
    if item[0] == "h1" and first_h1:
        # 第一章不再额外分页（已在新节开头）
        p = doc.add_paragraph(style="Heading 1")
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(6)
        p.paragraph_format.space_after = Pt(14)
        run = p.add_run(item[1])
        set_run_font(run, east="黑体", size=16, bold=True, color=INK)
        first_h1 = False
        continue
    render(item)

# ---------------- 致谢 / 参考文献 / 附录 ----------------
from thesis_content import ACK, REFS, APPENDIX  # noqa: E402

h1("致　谢")
for text in ACK:
    body(text)

h1("参考文献")
for i, ref in enumerate(REFS, 1):
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Cm(0.95)
    p.paragraph_format.first_line_indent = Cm(-0.95)
    p.paragraph_format.line_spacing = 1.25
    p.paragraph_format.space_after = Pt(2)
    run = p.add_run(f"[{i}] {ref}")
    set_run_font(run, size=9.5)

h1("附　录")
for title, lines in APPENDIX:
    h2(title)
    for text in lines:
        body(text)

doc.save(str(OUT))
print("saved", OUT, "paragraphs", len(doc.paragraphs))
for w in WARNINGS:
    print("LONG", w)
