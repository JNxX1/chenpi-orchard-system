"""按学校参考模板生成完整毕业论文 DOCX。"""
from pathlib import Path
import sys

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from PIL import Image

BASE = Path(__file__).resolve().parent.parent
OUT = BASE / "docs" / "论文-陈皮柑果园智慧管理系统.docx"
IMG = BASE / "docs" / "images" / "thesis"
GREEN = "24452A"
ORANGE = "E8851E"
INK = RGBColor(0x1D, 0x1D, 0x1F)
MUTED = RGBColor(0x6E, 0x6E, 0x73)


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


def body(text, indent=True, size=10.5, bold=False, align=WD_ALIGN_PARAGRAPH.JUSTIFY,
         space_after=0, line=1.25, color=None):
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


def h1(text, page_break=True):
    p = doc.add_paragraph(style="Heading 1")
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    if page_break:
        p.paragraph_format.page_break_before = True
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(14)
    run = p.add_run(text)
    set_run_font(run, east="黑体", size=16, bold=True, color=INK)
    return p


def h2(text):
    p = doc.add_paragraph(style="Heading 2")
    p.paragraph_format.space_before = Pt(10)
    p.paragraph_format.space_after = Pt(5)
    run = p.add_run(text)
    set_run_font(run, east="黑体", size=12, bold=True, color=INK)
    return p


def h3(text):
    p = doc.add_paragraph(style="Heading 3")
    p.paragraph_format.space_before = Pt(7)
    p.paragraph_format.space_after = Pt(3)
    run = p.add_run(text)
    set_run_font(run, east="黑体", size=10.5, bold=True, color=INK)
    return p


def bullet(text):
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.line_spacing = 1.25
    p.paragraph_format.space_after = Pt(0)
    run = p.add_run(text)
    set_run_font(run, size=10.5)
    return p


def caption(text):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(3)
    p.paragraph_format.space_after = Pt(8)
    run = p.add_run(text)
    set_run_font(run, size=9, color=MUTED)
    return p


def table_caption(text):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_with_next = True
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(3)
    run = p.add_run(text)
    set_run_font(run, size=9, bold=True)
    return p


def shade(cell, fill):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), fill)
    tcPr.append(shd)


def table(headers, rows, widths=None, caption_text=None, font_size=8.8):
    if caption_text:
        table_caption(caption_text)
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    hdr = t.rows[0]
    for i, text in enumerate(headers):
        cell = hdr.cells[i]
        cell.text = ""
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run(text)
        set_run_font(run, east="黑体", size=font_size, bold=True, color=RGBColor(255, 255, 255))
        shade(cell, GREEN)
    trPr = hdr._tr.get_or_add_trPr()
    tblHeader = OxmlElement("w:tblHeader")
    tblHeader.set(qn("w:val"), "true")
    trPr.append(tblHeader)
    for row in t.rows:
        for cell in row.cells:
            for p in cell.paragraphs:
                p.paragraph_format.keep_with_next = True
    for r in rows:
        cells = t.add_row().cells
        for i, text in enumerate(r):
            cells[i].text = ""
            p = cells[i].paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER if i else WD_ALIGN_PARAGRAPH.LEFT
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
    doc.add_paragraph().paragraph_format.space_after = Pt(0)
    return t


def figure(name, cap, width=15.2):
    path = IMG / name
    if not path.exists():
        return
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(5)
    p.paragraph_format.space_after = Pt(2)
    run = p.add_run()
    run.add_picture(str(path), width=Cm(width))
    caption(cap)


def page_number_footer(section):
    footer = section.footer
    footer.is_linked_to_previous = False
    p = footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run()
    fld1 = OxmlElement("w:fldChar"); fld1.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText"); instr.set(qn("xml:space"), "preserve"); instr.text = "PAGE"
    fld2 = OxmlElement("w:fldChar"); fld2.set(qn("w:fldCharType"), "end")
    run._r.append(fld1); run._r.append(instr); run._r.append(fld2)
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
normal.paragraph_format.line_spacing = 1.25
normal.paragraph_format.space_after = Pt(0)

# ---------------- 封面 ----------------
p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_before = Pt(28)
r = p.add_run("广 东 交 通 职 业 技 术 学 院")
set_run_font(r, east="黑体", size=22, bold=True)

p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_before = Pt(18)
r = p.add_run("毕业设计（论文）")
set_run_font(r, east="黑体", size=28, bold=True)

p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_before = Pt(36)
r = p.add_run("陈皮柑果园智慧管理系统的设计与实现")
set_run_font(r, east="黑体", size=22, bold=True)

p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_before = Pt(8)
r = p.add_run("——面向巡检、识别、估产与追溯的本地化系统")
set_run_font(r, east="楷体", size=15, color=MUTED)

p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_before = Pt(40)
r = p.add_run("题目名称：陈皮柑果园智慧管理系统")
set_run_font(r, east="宋体", size=12)

# 封面信息表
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

p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_before = Pt(22)
r = p.add_run("设计期限：2026 年 10 月 至 2026 年 11 月")
set_run_font(r, size=11)

page_break()

# ---------------- 指导教师评语 ----------------
def comment_page(title, rows):
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(8)
    r = p.add_run("广东交通职业技术学院毕业设计（论文）")
    set_run_font(r, east="黑体", size=14, bold=True)
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(title)
    set_run_font(r, east="黑体", size=16, bold=True)
    p = doc.add_paragraph(); p.paragraph_format.space_before = Pt(12)
    r = p.add_run("学生姓名：白誉民　　学号：24137050201　　专业：人工智能技术应用")
    set_run_font(r, size=10.5)
    p = doc.add_paragraph()
    r = p.add_run("题目：陈皮柑果园智慧管理系统的设计与实现")
    set_run_font(r, size=10.5)
    table(["评价项目", "分值", "评分"], rows, widths=[7.5, 3.0, 4.5], font_size=9)
    p = doc.add_paragraph(); p.paragraph_format.space_before = Pt(8)
    r = p.add_run("评语：")
    set_run_font(r, east="黑体", size=11, bold=True)
    box = doc.add_table(rows=1, cols=1)
    box.style = "Table Grid"
    cell = box.cell(0, 0)
    cell.width = Cm(15)
    cell.text = "\n\n\n\n\n\n"
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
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
    ("表达与答辩表现", "20", ""),
])
page_break()

# ---------------- 摘要 ----------------
p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_after = Pt(10)
r = p.add_run("摘　要")
set_run_font(r, east="黑体", size=16, bold=True)

abstract = [
    "针对新会陈皮柑果园巡检记录分散、识别结果与人工复核混用、估产难以追溯、天气信息与农事安排脱节等问题，设计并实现了一套面向单机与局域网部署的果园智慧管理系统。系统以 Flask 和 SQLite 为后端，采用 Jinja2 与原生 JavaScript 构建界面，接入 YOLOv8 完成果实检测，并把果园、地块、巡检批次、影像、识别结果、人工复核、估产、采收和报表串成一条可追溯业务链。",
    "在基础业务闭环之外，系统做了四项增强：把天气预报转换为“宜/慎/停”的果园作业窗口，并据此为待执行巡检计划推荐日期；为每个巡检批次生成带签名的公开追溯页和二维码；根据数据库与天气缓存生成主动式今日简报，并在模型可用时改写成 AI 版；在点估产之外增加基于泊松计数近似的产量区间和可信度。大模型仅作为意图识别与语言组织层，模型先输出 JSON 意图，后端查数据库，再由模型表达；模型不可用时回退规则问答。",
    "系统包含 15 个 Flask 蓝图、11 张数据表和 143 条自动化测试。需要说明的是，当前检测模型为公开橙类果园数据训练的模型，不是新会陈皮柑专用模型；成熟度为颜色估算，大小为目标框相对大小，视频唯一数为近似跟踪值。本文将这些边界作为系统设计的一部分明确标注，而不是宣称不存在的精度。",
]
for text in abstract:
    body(text)
p = doc.add_paragraph(); p.paragraph_format.space_before = Pt(10)
r = p.add_run("关键词：")
set_run_font(r, east="黑体", size=10.5, bold=True)
r = p.add_run("陈皮柑；果园管理；YOLOv8；Flask；可追溯估产；本地大模型")
set_run_font(r, size=10.5)

page_break()

# ---------------- Abstract ----------------
p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_after = Pt(10)
r = p.add_run("Abstract")
set_run_font(r, east="Times New Roman", size=16, bold=True)

abstract_en = [
    "To address scattered inspection records, mixed model and manual counts, untraceable yield estimates, and the gap between weather information and orchard operations, this paper designs and implements a local orchard management system for Xinhui citrus orchards. The system uses Flask and SQLite, a Jinja2-based web interface, and a YOLOv8 detector, connecting orchards, plots, inspection batches, images, recognition results, manual review, yield estimation, harvest records and reports into one traceable workflow.",
    "Four enhancements are added: weather-driven work windows and inspection scheduling; a signed public batch traceability page with a QR code; a proactive daily brief generated from database and weather cache, rewritten by the model when available; and a yield interval with confidence based on a Poisson approximation. The large language model is used only for intent routing and language generation. The system contains 15 Flask blueprints, 11 tables and 143 automated tests. The detector is an orange-orchard model rather than a Xinhui citrus-specific model; maturity is a color estimate and size is a relative bounding-box measure. These limits are explicitly disclosed rather than overstated.",
]
for text in abstract_en:
    body(text, indent=False)
p = doc.add_paragraph(); p.paragraph_format.space_before = Pt(10)
r = p.add_run("Key words: ")
set_run_font(r, size=10.5, bold=True)
r = p.add_run("citrus orchard; orchard management; YOLOv8; Flask; traceable yield; local LLM")
set_run_font(r, size=10.5)

page_break()

# ---------------- 目录 ----------------
p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_after = Pt(10)
r = p.add_run("目　录")
set_run_font(r, east="黑体", size=16, bold=True)
toc_entries = [
    ("摘　要", 4, 0), ("Abstract", 5, 0),
    ("第一章　绪论", 1, 0), ("1.1　课题背景与意义", 1, 1),
    ("1.2　国内外研究现状", 1, 1), ("1.3　论文主要工作", 2, 1),
    ("1.4　论文结构安排", 2, 1),
    ("第二章　相关技术介绍", 3, 0), ("2.1　Flask 与 Jinja2", 3, 1),
    ("2.2　SQLite 与 SQLAlchemy", 3, 1), ("2.3　YOLOv8 与 OpenCV", 4, 1),
    ("2.4　本地大模型与 OpenAI 兼容接口", 4, 1), ("2.5　二维码与天气接口", 4, 1),
    ("第三章　系统分析与设计", 5, 0), ("3.1　系统功能需求", 5, 1),
    ("3.2　系统开发选型", 6, 1), ("3.3　总体架构设计", 6, 1),
    ("3.4　功能模块设计", 7, 1), ("3.5　界面设计", 8, 1),
    ("3.6　数据库设计", 8, 1),
    ("第四章　系统实现", 10, 0), ("4.1　登录、角色与权限", 10, 1),
    ("4.2　驾驶舱与 AI 今日简报", 10, 1), ("4.3　果园与地块管理", 11, 1),
    ("4.4　巡检计划、批次追溯与公开二维码", 12, 1), ("4.5　影像上传与归档", 14, 1),
    ("4.6　目标检测、实时识别与人工复核", 15, 1), ("4.7　估产、区间与采收", 17, 1),
    ("4.8　报表导出与 AI 摘要", 19, 1), ("4.9　天气作业窗口与 AI 解释", 22, 1),
    ("4.10　AI 助手与组合查询", 23, 1), ("4.11　系统管理、数据浏览与移动端", 24, 1),
    ("第五章　系统测试与结果分析", 26, 0), ("5.1　测试任务与原则", 26, 1),
    ("5.2　测试方法与用例", 26, 1), ("5.3　自动化测试结果", 26, 1),
    ("5.4　模型评估与边界", 27, 1), ("5.5　部署与场景验证", 28, 1),
    ("5.6　结果分析", 29, 1),
    ("第六章　总结与展望", 30, 0), ("6.1　工作总结", 30, 1),
    ("6.2　主要特色", 30, 1), ("6.3　不足与展望", 30, 1),
    ("致　谢", 31, 0), ("参考文献", 32, 0), ("附　录", 33, 0),
]
for text, page, level in toc_entries:
    p = doc.add_paragraph()
    p.paragraph_format.line_spacing = 1.0
    p.paragraph_format.left_indent = Cm(0.65 * level)
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.tab_stops.add_tab_stop(Cm(15.0), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
    run = p.add_run(text + "\t" + str(page))
    set_run_font(run, size=9.3, bold=(level == 0))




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

# ================= 第一章 =================
h1("第一章　绪论", page_break=False)
h2("1.1　课题背景与意义")
body("新会陈皮柑的种植管理具有明显的季节性和经验性。巡检、病虫害观察、果径与成熟度判断、产量预估和采收记录，长期依赖纸质表格、手机相册和口头交接。图片散落在不同设备中，识别结果与人工复核容易混在一起；估产往往只留下一个数字，难以回答“这个数字从哪来”；天气预警与打药、采收、巡检安排之间也缺少直接联系。")
body("随着轻量目标检测模型和本地大模型的发展，把这些环节做成一套可在普通 Windows 电脑上运行的本地系统具备了可行性。本文不追求替代农技人员，而是把“看得见的图片、算得出的估产、可追溯的记录、能执行的建议”放在同一个系统里，为毕业设计提供一个可运行、可验证、边界清楚的工程样本。")
body("本课题的意义体现在三个层面。业务层面，把果园、地块、巡检批次、影像、识别、复核、估产、采收和报表串成闭环，减少重复录入和信息断层；方法层面，把模型输出与人工复核分开保存，把点估产扩展为“区间 + 可信度”，让系统能够表达不确定性；工程层面，系统面向单机和局域网，提供零选项启动、完整打包、跨电脑部署和失败日志，降低成果复现门槛。")

h2("1.2　国内外研究现状")
body("目标检测在农业中的应用主要集中在果实检测、成熟度分类和产量预测。YOLO 系列因速度快、部署简单，被广泛用于果园果实计数；但公开模型多在特定数据集上训练，跨品种、跨光照的泛化能力有限。果园管理系统方面，已有研究多聚焦单一功能，如巡检记录、图像识别或报表导出，较少把识别、复核、估产、采收和追溯放在同一条数据链中。")
body("大模型在农业问答中的应用仍以通用聊天为主，容易出现“说得像真的、但没有数据依据”的问题。本文的切入点不是提出新的检测网络，而是围绕“可追溯”和“可执行”做系统层整合：天气→作业窗口→巡检排程，识别→复核→区间估产，批次→二维码→公开追溯页，数据库→主动简报。")

h2("1.3　论文主要工作")
for text in [
    "完成果园、地块、巡检计划、影像、识别、复核、估产、采收、报表和用户权限的业务闭环。",
    "接入 YOLOv8 完成真实推理，并实现图片、摄像头和视频逐帧检测；视频使用轻量跟踪给出近似唯一数。",
    "设计天气作业窗口与巡检排程，把天气从“展示”变成可执行建议。",
    "设计批次公开追溯页和带签名二维码，让未登录的路人也能查看批次汇总。",
    "设计主动式今日简报、报表 AI 摘要、复核建议和天气建议解释，并支持自然语言组合查询。",
    "完成 143 条自动化测试、完整打包和跨电脑启动脚本，并明确模型与数据边界。",
]:
    bullet(text)

h2("1.4　论文结构安排")
body("全文共六章。第一章介绍课题背景、意义、研究现状和主要工作；第二章介绍 Flask、SQLite、YOLOv8、大模型、二维码与天气接口等相关技术；第三章进行需求分析、系统选型、总体架构、功能模块、界面和数据库设计；第四章按业务模块说明系统实现并给出运行截图；第五章说明测试方法、功能测试、模型评估、部署验证和结果分析；第六章总结工作、特色与不足，并给出后续改进方向。")

# ================= 第二章 =================
h1("第二章　相关技术介绍")
h2("2.1　Flask 与 Jinja2")
body("Flask 是轻量级 Python Web 框架，路由、请求处理、模板渲染和扩展机制清晰，适合在普通 Windows 电脑上部署中小型业务系统。本系统按业务域拆分蓝图，把登录、驾驶舱、果园、地块、巡检、影像、识别结果、估产、采收、报表、助手和管理功能分开；Jinja2 负责服务端模板渲染，配合原生 JavaScript 完成筛选、图表、对话和异步 AI 摘要。")
body("选择 Flask 而不是更重的框架，主要考虑毕业设计的可维护性和部署成本：依赖少、启动快、代码路径短，出现问题时容易定位；同时可以通过 before_request 统一做登录和角色校验，避免只在页面上隐藏按钮。")

h2("2.2　SQLite 与 SQLAlchemy")
body("系统使用 SQLite 保存结构化数据，数据库文件位于 instance/orchard.db，图片、结果图和报表文件保存在 storage 目录。SQLite 无需独立数据库服务，适合单机或小团队演示；SQLAlchemy 提供模型定义、关联查询和事务管理，使果园、地块、计划、影像、识别、估产和采收之间的关系能够用对象方式表达。")
body("系统共设计 11 张表，覆盖用户、果园、地块、巡检计划、影像、识别批次、检测框、估产、采收、报表和天气缓存。每次识别保存检测框坐标、类别、置信度和结果图路径；每次估产保存输入参数、公式和结果，保证数值可回溯。")

h2("2.3　YOLOv8 与 OpenCV")
body("YOLOv8 是 Ultralytics 提供的单阶段目标检测模型，推理速度快、部署方式简单，适合果园果实检测场景。系统把模型加载、推理、结果解析和结果图绘制封装在 detector 服务中，进程内单例加载，避免每次请求重复读取权重；模型路径、置信度阈值、推理尺寸和设备均从配置读取。")
body("OpenCV 用于图像读取、颜色空间转换、结果图绘制和演示模式下的颜色轮廓检测。需要说明的是，当前权重为公开橙类果园数据训练的模型，不是新会陈皮柑专用模型；成熟度由检测框内颜色比例估算，大小由检测框相对面积划分，二者都不是模型分类结果，系统在页面、报表和论文中统一标注这一边界。")

h2("2.4　本地大模型与 OpenAI 兼容接口")
body("系统默认接入本机 Ollama 的 qwen3:8b，也支持任意 OpenAI 兼容接口。大模型不直接生成业务数字，而是承担三类任务：把用户问题解析成 JSON 意图；把后端查询到的事实组织成自然语言；在报表、复核和天气场景中做解释性文字。模型不可用、超时或返回格式错误时，系统自动回退到规则问答和规则摘要，核心业务不受影响。")
body("这种“模型在语言层、数据在数据库”的分工，是为了避免模型编造果园名称、日期和产量。问题中的“最近/最晚/最早”等时间语义由提示词示例和后端参数校验共同处理；组合查询则由模型选择查询类型和时间范围，后端执行真实 SQL。")

h2("2.5　二维码与天气接口")
body("批次二维码使用 qrcode 库生成 SVG，不依赖外部图片服务。二维码内容不是管理页地址，而是带 HMAC 签名的公开追溯地址；公开页无需登录，只展示批次汇总、识别统计、估产区间和采收，不暴露账号与原始图片。签名由 SECRET_KEY 生成，错误 token 返回 404。")
body("天气数据来自 Open-Meteo 免费接口，系统把未来 7 天预报转换为“宜/慎/停”的作业窗口，并缓存到数据库。驾驶舱只读缓存，天气页负责刷新；地点搜索先走 Open-Meteo 地理编码，查不到时由本地模型给出候选中心点，并明确标记“AI 推测，请确认”。")

table(["技术", "版本/来源", "在本系统中的作用"], [
    ("Python", "3.10", "后端运行环境"),
    ("Flask", "3.1.3", "Web 路由、蓝图、模板渲染"),
    ("SQLAlchemy", "2.0", "ORM、关联查询、事务"),
    ("SQLite", "3.x", "本地结构化数据存储"),
    ("Ultralytics YOLOv8", "预训练权重", "果实检测与结果图绘制"),
    ("OpenCV / NumPy", "4.x / 1.x", "图像处理、演示模式、跟踪"),
    ("Open-Meteo", "免费 API", "天气预报与地理编码"),
    ("qwen3:8b / OpenAI 兼容", "可选", "意图识别、语言组织、AI 解读"),
], widths=[4.2, 4.3, 7.2], caption_text="表 2-1  主要技术选型")

# ================= 第三章 =================
h1("第三章　系统分析与设计")
h2("3.1　系统功能需求")
body("系统面向果园管理员、普通用户和扫码访客三类角色。管理员负责建档、计划、影像、识别、复核、估产、采收、报表和用户管理；普通用户可以查看驾驶舱、天气、果园、影像、结果和报表，但不能调用管理员接口；扫码访客只能通过带签名的公开链接查看单个批次的汇总信息。")
table(["角色", "主要权限", "典型操作"], [
    ("管理员", "全部业务与用户管理", "建档、建计划、上传影像、识别、复核、估产、改排程、导出报表、管理用户"),
    ("普通用户", "查看与有限业务操作", "查看驾驶舱、天气、果园、影像、结果、报表；管理接口返回 403"),
    ("扫码访客", "公开批次只读", "通过签名链接查看批次汇总、识别统计、估产区间和采收"),
], widths=[3.0, 4.8, 7.5], caption_text="表 3-1  用户角色与权限")

body("功能需求可归纳为七个模块：驾驶舱与天气、果园与地块、巡检计划与批次、影像与识别、结果与复核、估产与采收、报表与追溯。每个模块都不是孤立页面，而是通过果园 ID、地块 ID、计划 ID 和影像 ID 互相关联。")
table(["模块", "核心需求"], [
    ("驾驶舱", "果园、地块、计划、影像、识别目标、估产、天气、AI 今日简报和图表"),
    ("果园/地块", "增删改查、面积、株数、品种、种植时间、经纬度、关联计划"),
    ("巡检计划", "批次、日期、负责人、方式、状态、进度；按天气建议改期"),
    ("影像管理", "多图上传、预览、归档、异常标记、重新识别、批量识别"),
    ("实时识别", "摄像头/图片/视频；逐帧检测；近似唯一数；不写库"),
    ("识别结果", "原图/结果图、检测框、类别、人工复核、筛选与统计"),
    ("估产/采收", "单株/地块/全园；公式、区间、可信度；实际采收对比"),
    ("报表/追溯", "巡检、分级、估产；Excel/PDF；公开批次页与二维码"),
    ("AI 助手", "意图识别、组合查询、数据库依据、报表/复核/天气 AI 解读"),
    ("系统管理", "用户、角色、启用/禁用、重置密码、数据浏览"),
], widths=[3.5, 11.8], caption_text="表 3-2  功能需求划分")

h2("3.2　系统开发选型")
body("系统以“普通 Windows 电脑可运行、零选项启动、失败可降级”为选型原则。后端使用 Python + Flask，数据库使用 SQLite，前端使用 Jinja2、原生 JavaScript 和 Chart.js，识别使用 Ultralytics YOLOv8 + OpenCV，报表使用 OpenPyXL 与 ReportLab，测试使用 pytest。大模型作为可选增强，不进入核心业务的强依赖。")
body("这一选型避免了为演示引入 Redis、MySQL、Node 构建链等额外服务，降低答辩现场和跨电脑部署的不确定性；代价是 SQLite 不适合高并发写入，系统定位为单机或小团队局域网使用。")

h2("3.3　总体架构设计")
body("系统采用分层结构：表现层负责页面、交互和图表；业务层按 Flask 蓝图拆分；服务层封装检测、跟踪、天气、估产、简报、报表和大模型；数据层由 SQLite 与 storage 文件目录组成。模型在进程内单例加载，报表和图片均落盘，数据库只保存路径和元数据。")
figure("fig-architecture.png", "图 3-1  系统分层架构", width=15.5)
table(["层次", "主要组成", "职责"], [
    ("表现层", "Jinja2、CSS、JavaScript、Chart.js", "页面、交互、图表、移动端适配"),
    ("业务层", "15 个 Flask 蓝图", "路由、权限、表单校验、业务流程"),
    ("服务层", "detector、tracker、weather、yield、brief、reports、llm", "推理、跟踪、天气规则、估产、简报、报表、问答"),
    ("数据层", "SQLite、storage", "结构化数据、原图、结果图、报表文件"),
], widths=[3.0, 7.3, 5.0], caption_text="表 3-3  系统分层")

h2("3.4　功能模块设计")
body("系统主线为：果园/地块建档 → 创建巡检计划/批次 → 上传巡检影像 → 模型识别 → 人工复核 → 产量估算 → 实际采收登记 → 报表导出与归档。批次是贯穿全流程的主键：影像、识别、复核、估产、追溯和二维码都围绕批次组织。")
figure("fig-flow.png", "图 3-2  业务主流程", width=10.5)
body("在主线之外，系统增加三条横向能力：天气作业窗口把预报转换为可执行建议；公开追溯页把批次链路开放给扫码访客；AI 层把数据库事实转成简报、摘要、复核建议和自然语言回答。横向能力都遵循“规则/数据先行、模型润色、失败回退”的原则。")

h2("3.5　界面设计")
body("界面采用 iOS 风格卡片、分组列表和移动端底部 Tab Bar。桌面端使用固定侧栏，移动端自动切换为底部导航；长表格默认收起 7 行，支持本表筛选和展开；登录页使用毛玻璃、动态光晕和按钮流光；全站加入卡片入场、数字滚动和按钮涟漪，并在系统开启“减少动态效果”时关闭动画。")
body("界面设计的目标不是追求装饰，而是让答辩现场和果园现场都能快速找到入口：驾驶舱回答“今天要做什么”，批次页回答“这批影像到哪一步”，追溯页回答“这批果从哪来”。")

h2("3.6　数据库设计")
body("数据库共 11 张表。一个果园包含多个地块和巡检计划；一个计划包含多张影像；一张影像有多次识别批次；一次识别包含多个检测框；估产记录关联果园、地块和计划；采收记录关联果园和地块；报表记录保存导出文件；天气缓存按经纬度保存预报。")
table(["表名", "作用", "关键字段"], [
    ("users", "用户与角色", "username、password_hash、role、enabled"),
    ("orchards", "果园", "name、code、area、variety、latitude、longitude"),
    ("plots", "地块", "orchard_id、label、area、tree_count"),
    ("inspection_plans", "巡检计划/批次", "orchard_id、plot_id、planned_date、status"),
    ("images", "影像", "plan_id、file_path、status、is_abnormal、tree_samples"),
    ("recognition_runs", "识别批次", "image_id、mode、total_count、reviewed_count"),
    ("detections", "检测框", "run_id、class_name、confidence、bbox、maturity"),
    ("yield_estimates", "估产", "plan_id、level、formula、est_yield_kg"),
    ("harvest_records", "实际采收", "orchard_id、year、actual_yield_kg"),
    ("reports", "报表归档", "report_type、fmt、file_path"),
    ("weather_cache", "天气缓存", "location_key、payload、fetched_at"),
], widths=[4.0, 4.0, 8.0], caption_text="表 3-4  数据库表总体设计")
figure("fig-er-diagram.png", "图 3-3  数据库 ER 图（简化）", width=14.5)
body("关键设计原则有四条。第一，原始与复核分离：模型结果保存在 recognition_runs.total_count，人工复核保存在 reviewed_count，统计时使用有效值，但原始值仍可追溯。第二，演示与真实分离：is_demo、mode 和提示文案共同标记演示数据。第三，参数可追溯：估产保存样本果数、样本树数、目标树数、校正系数、单果重、公式和时间。第四，失败可降级：天气失败用缓存，模型失败回退规则问答或明确失败。")


def code_block(text):
    t = doc.add_table(rows=1, cols=1)
    t.style = "Table Grid"
    cell = t.cell(0, 0)
    cell.text = ""
    for i, line in enumerate(text.split("\n")):
        p = cell.paragraphs[0] if i == 0 else cell.add_paragraph()
        p.paragraph_format.line_spacing = 1.0
        p.paragraph_format.space_after = Pt(0)
        run = p.add_run(line)
        set_run_font(run, east="等线", size=8.5, latin="Consolas")
    shade(cell, "F5F6F2")
    doc.add_paragraph().paragraph_format.space_after = Pt(0)



def code_block(text):
    t = doc.add_table(rows=1, cols=1)
    t.style = "Table Grid"
    cell = t.cell(0, 0)
    cell.text = ""
    for i, line in enumerate(text.split("\n")):
        p = cell.paragraphs[0] if i == 0 else cell.add_paragraph()
        p.paragraph_format.line_spacing = 1.0
        p.paragraph_format.space_after = Pt(0)
        run = p.add_run(line)
        set_run_font(run, east="等线", size=8.5, latin="Consolas")
    shade(cell, "F5F6F2")
    doc.add_paragraph().paragraph_format.space_after = Pt(0)

# ================= 第四章 =================
h1("第四章　系统实现")
h2("4.1　登录、角色与权限")
body("系统使用 Flask session 保存登录状态，密码以 PBKDF2 哈希保存，不存储明文。登录成功后可进入驾驶舱；普通用户与管理员共用页面，但管理接口在 before_request 中统一校验角色，普通用户直接访问管理员端点返回 403，而不是仅靠隐藏菜单。")
body("登录页使用果园实景背景、毛玻璃卡片和按钮流光，既作为系统入口，也在答辩时第一屏建立视觉印象。首次登录强制修改初始密码，用户管理页支持启用/禁用、重置密码和角色调整。")
figure("01-login.png", "图 4-1  系统登录页", width=14.2)

h2("4.2　驾驶舱与 AI 今日简报")
body("驾驶舱汇总果园、地块、巡检计划、影像、识别目标、估产、天气和最近巡检记录，并用 Chart.js 展示类别、每日识别、计划状态和地块估产。所有数字来自数据库，数据库为空时显示空状态，不使用固定数字伪装实时数据。")
body("AI 今日简报采用“规则版先渲染、模型版异步替换”的方式：页面先显示待执行巡检、待识别影像、异常点位和当天天气窗口；前端再请求 /api/ai-brief，模型只能使用后端给出的事实改写 3—4 条提醒。模型不可用或超时则保留规则版，卡片上明确标注“规则版”或“AI 生成 · 模型名”。")
figure("24-ai-brief.png", "图 4-2  驾驶舱与 AI 今日简报", width=15.2)

h2("4.3　果园与地块管理")
body("果园管理支持新增、查询、编辑和删除，记录名称、编号、区域、面积、品种、种植时间、种植密度、预计株数和备注，并可设置经纬度。天气定位提供地点搜索和常用地点快捷按钮，无需手工输入坐标；删除有地块、计划或估产的果园时会被约束拦截，避免破坏业务记录。")
body("地块与果园真实关联，记录地块编号、面积、株数、品种和备注。驾驶舱的地块巡检覆盖率和地块估产图都来自地块与计划的真实关联，而不是前端写死。")
figure("03-orchards.png", "图 4-3  果园管理列表", width=15.2)
figure("05-plots.png", "图 4-4  地块管理与地块图片", width=15.2)

h2("4.4　巡检计划、批次追溯与公开二维码")
body("巡检计划即影像采集批次，记录名称、果园、地块、计划日期、负责人、巡检方式和状态。计划详情汇总批次影像、识别进度、估产与采收，并按时间顺序展示批次链路。计划状态由人工推进，进度由实际影像和识别记录计算。")
body("每个批次生成带 HMAC 签名的公开追溯地址。二维码不再指向登录后的管理页，而是 /plans/t/<批次ID>/<token>；扫码者无需账号即可查看批次汇总、识别统计、估产区间和采收，但看不到账号、原始图片和内部导航。错误 token 返回 404；修改 SECRET_KEY 后旧二维码失效。二维码地址优先使用 PUBLIC_BASE_URL，未配置时若当前为 localhost 会自动换成本机局域网 IP。")
figure("06-plans.png", "图 4-5  巡检计划列表", width=15.2)
figure("07-plan-detail.png", "图 4-6  巡检批次详情与二维码", width=15.2)
figure("23-public-trace.png", "图 4-7  手机扫码公开追溯页（无需登录）", width=6.4)

h2("4.5　影像上传与归档")
body("影像管理支持 JPG/JPEG/PNG 单张和多张上传、预览、查询、归档、异常标记和重新识别。上传时校验扩展名、MIME、大小和文件名，使用安全生成的文件名，原图与结果图分别存储；每张图可填写覆盖的样本树数，供后续估产使用。")
body("上传后可以选择立即自动识别，也可以稍后批量识别。识别失败会保存错误状态和错误信息，不会把失败记录伪装成成功；重复识别会产生新的 recognition_run，保留历史结果，便于对比模型版本和参数。")
figure("08-upload.png", "图 4-8  影像上传页", width=15.2)
figure("09-images.png", "图 4-9  影像归档与预览", width=15.2)

h2("4.6　目标检测、实时识别与人工复核")
body("检测服务从配置读取模型路径、置信度阈值、推理尺寸和设备，进程内单例加载。对每张图片保存检测框坐标、类别、置信度和结果图路径，并按框面积占比给出相对大小，按框内颜色给出成熟度估算。页面明确提示：成熟度不是模型分类，大小不是真实果径。")
body("实时识别支持摄像头、图片和视频。视频在浏览器本地播放，按约 5 帧/秒抓帧上传；后端对相邻帧检测框做 IoU 与速度预测匹配，连续命中不少于 3 帧才确认为一个跟踪目标，并分配连续编号。页面展示本帧总数、跟踪唯一数、最后一帧、最高帧和平均帧，不把每帧数量直接累加。该唯一数是近似值，遮挡、镜头移动和目标进出画面会造成重复或漏计。")
body("识别结果页按果园、地块、批次、时间和类别筛选，展示原图、结果图、检测框明细、类别统计、成熟度和相对大小。人工复核果数单独保存，不覆盖模型原始结果；统计时同时保留原始值和有效值，避免“复核后原始结果消失”。")
figure("10-image-detail.png", "图 4-10  单图识别详情与检测框", width=10.5)
figure("11-live.png", "图 4-11  实时识别与视频逐帧检测", width=15.2)
figure("12-results.png", "图 4-12  识别结果统计与人工复核", width=15.2)

h2("4.7　估产、区间与采收")
body("估产支持单株、地块和全园三个层级，保存数据来源、统计范围、样本果数、样本树数、目标树数、校正系数、平均单果重、公式和时间。系统按采集方式选择公式，避免把整地块统计结果再次乘以树木数造成重复计算；缺少参数时给出明确提示，而不是用默认值悄悄补齐。")
body("在点估产之外，系统按泊松计数近似估计抽样波动。设样本果数为 f、样本树数为 t、目标树数为 T、校正系数为 c、单果重为 w（g），则预计产量为 Y=(f/t)×T×c×w/1000；标准误近似为 SE=sqrt(f)/t×T×c×w/1000，区间为 Y±1.96×SE。根据相对半宽把可信度分为高（≤10%）、中（≤20%）、低（>20%）。该区间只反映抽样波动，不包含遮挡、校正系数和单果重误差，不能写成严格置信区间。")
code_block("Y  = (f / t) * T * c * w / 1000\nSE = sqrt(f) / t * T * c * w / 1000\nlow, high = Y - 1.96 * SE, Y + 1.96 * SE")
body("采收记录按果园、地块和年份登记实际产量与均价，估产详情和报表中展示“估产 vs 实际采收”的偏差，帮助后续调整校正系数。")
figure("13-yield-new.png", "图 4-13  新建估产", width=13.5)
figure("14-yield-detail.png", "图 4-14  估产区间与可信度", width=15.2)
figure("15-harvest.png", "图 4-15  实际采收登记与对比", width=15.2)

h2("4.8　报表导出与 AI 摘要")
body("报表中心支持巡检报告、果实分级统计报表和估产报告，输出 Excel 与 PDF。报表数值直接取自数据库，演示数据和演示模式在报表中显式标注；导出记录自动归档，可重复下载。Excel 采用深绿标题带、橙色章节条、隔行底色、数字右对齐、冻结窗格和打印页眉页脚；PDF 增加封面、KPI 概览、橙色分隔线、章节表头和页码，保证中文正常显示。")
body("报表页提供 AI 摘要按钮。后端把报表标题、统计范围、章节、明细行数和警告交给模型，要求只根据事实写 120—220 字分析，不得新增数字、名称和日期；模型不可用时返回规则摘要。摘要与报表数值分离，避免模型改写业务数据。")
figure("16-reports.png", "图 4-16  报表中心与导出记录", width=15.2)
figure("27-report-pdf-cover.png", "图 4-17  PDF 报表封面", width=10.5)
figure("28-report-pdf-body.png", "图 4-18  PDF 报表正文与表格", width=12.5)

h2("4.9　天气作业窗口与 AI 解释")
body("天气页展示当前天气、未来 7 天预报、整体风险、物候阶段、逐条风险数值和农事建议。系统把降水、降水概率、风速、最高温和最低温转换为“宜/慎/停”的作业窗口，并给出当天优先动作和原因；巡检计划侧只对未来 7 天待执行/进行中的计划推荐第一个宜作业日，管理员可一键改期。该推荐是规则型建议，不宣称最优排程。")
body("每个计划旁提供 AI 解释按钮。模型只根据计划、当天窗口、建议日期和原因写不超过 120 字的解释，不能改变日期和天气结论；这样既能让答辩时讲清“为什么建议周六去 A01”，又不会让模型替代规则。")
figure("18-weather.png", "图 4-19  天气预警与作业窗口", width=15.2)

h2("4.10　AI 助手与组合查询")
body("助手不是让模型直接编数据。用户提问后，模型先输出 JSON 意图（最近/最早巡检计划、未完成巡检、估产、估产排名、计划统计、识别统计、异常、概况、病害知识或 unknown），后端按意图查询数据库，再把事实交给模型组织语言。模型不可用或意图无法识别时，回退关键词规则和数据库上下文。")
body("为支持“上个月哪个果园估产最高”“这个月有多少巡检计划”这类组合问题，系统增加 yield_ranking 和 plan_stats 意图：模型选择查询类型和时间范围，后端执行真实 SQL。回答前显示“理解：估产排名”等标签，回答后可展开数据库依据；聊天记录按用户保存在 localStorage，切换页面或刷新后仍保留。")
code_block("{\"intent\":\"yield_ranking\",\"period\":\"last_month\",\"limit\":3}\n# 后端：按 created_at 过滤 -> 每果园取最新记录 -> 按产量排序")
figure("19-assistant.png", "图 4-20  业务助手、意图标签与数据库依据", width=15.2)

h2("4.11　系统管理、数据浏览与移动端")
body("用户管理支持新增、编辑、启用/禁用、重置密码和角色调整；数据浏览提供只读表结构和记录查看，便于答辩时证明数据真实落库，但只对管理员开放。系统还提供完整打包、跨电脑启动、打开数据库和高级工具四个 BAT。")
body("启动脚本会按“现有 .venv → 全局 Python 3.10—3.12 → 新建 .venv”的顺序复用环境，服务默认监听 0.0.0.0，并在终端打印本机地址和当前主网卡局域网地址，手机与电脑在同一 Wi-Fi 即可访问。移动端自动切换底部导航，驾驶舱、果园、计划、影像和天气均可正常浏览。")
figure("20-admin-users.png", "图 4-21  用户与角色管理", width=12.0)
figure("21-database.png", "图 4-22  数据库只读浏览", width=11.5)
figure("22-mobile-dashboard.png", "图 4-23  手机端驾驶舱", width=5.6)



# ================= 第五章 =================
h1("第五章　系统测试与结果分析")
h2("5.1　测试任务与原则")
body("测试的任务是验证系统在真实数据、异常输入和模型缺失条件下是否仍能完成核心业务闭环，并确认报表、追溯、AI 和部署功能没有破坏主流程。测试遵循四条原则：以数据库实际状态为准，不以页面“看起来正常”代替断言；核心计算与权限必须有自动化测试；模型、天气和外部接口失败必须有降级路径；测试数据使用临时数据库和临时目录，不污染正式数据。")
body("测试分为单元测试、接口测试、页面测试和部署脚本静态检查。pytest 使用临时 SQLite 和临时上传目录构造果园、地块、计划、图片和识别记录；requests 对真实 HTTP 服务做端到端自检；Chrome Headless 用于桌面和手机尺寸截图检查。")

h2("5.2　测试方法与用例")
body("功能测试覆盖登录、权限、果园与地块 CRUD、计划状态、影像上传校验、模型缺失回退、人工复核、估产公式、报表导出、公开追溯、天气规则、AI 回退和打包脚本。表 5-1 给出主要测试用例，表 5-2 给出自动化测试分布。")
table(["编号", "测试内容", "预期结果"], [
    ("T01", "正确账号登录 / 错误密码", "成功进入驾驶舱 / 提示错误且不建立会话"),
    ("T02", "普通用户访问管理员接口", "返回 403，不执行写操作"),
    ("T03", "上传合法 JPG 与伪造扩展名文件", "合法文件入库 / 非法文件被拒绝"),
    ("T04", "无模型时自动识别", "回退 OpenCV 演示模式，结果标记演示"),
    ("T05", "人工复核果数", "保存复核值，模型原始值不被覆盖"),
    ("T06", "单株/地块/全园估产", "公式、区间、可信度与数据库一致"),
    ("T07", "Excel / PDF 导出", "文件可打开，中文正常，数值与页面一致"),
    ("T08", "公开追溯页错误 token", "返回 404；正确 token 免登录可看"),
], widths=[1.5, 7.0, 6.8], caption_text="表 5-1  主要功能测试用例")

h2("5.3　自动化测试结果")
body("最近一次全量执行结果为 143 passed，覆盖 13 个测试文件。测试数量不是目标，重点是每个测试都对应一个真实业务约束：例如无模型时不得伪造 YOLO 结果、普通用户不得调用管理员接口、PDF 必须包含中文字体、打包前后数据库 SHA256 必须一致。")
table(["测试文件", "条数", "覆盖重点"], [
    ("test_management.py", "5", "果园/地块/计划 CRUD 与约束"),
    ("test_images.py", "10", "上传、校验、识别回退、归档"),
    ("test_analysis.py", "27", "估产、区间、报表、助手、追溯、公开页"),
    ("test_auth.py", "8", "登录、密码、跳转、禁用"),
    ("test_database.py", "5", "数据浏览、导出、非法表名"),
    ("test_web.py", "7", "首页、实时识别、坏图"),
    ("test_features.py", "5", "成熟度、采收、覆盖"),
    ("test_yolo_integration.py", "1", "真实推理链路（无权重跳过）"),
    ("test_weather.py", "36", "解析、缓存、规则、作业窗口、AI 地理编码"),
    ("test_roles.py", "21", "注册、角色、403、管理员保护"),
    ("test_portable.py", "6", "打包、账号、SHA256、校验"),
    ("test_tracker.py", "2", "跟踪 ID、唯一数、会话"),
    ("test_deploy_scripts.py", "10", "BAT、文档、镜像、venv 修复、局域网 URL"),
], widths=[4.5, 1.6, 9.2], caption_text="表 5-2  自动化测试分布（合计 143 条）")

h2("5.4　模型评估与边界")
body("系统展示的模型指标为 P=0.807、R=0.736、mAP50=0.801，来自模型训练/验证资料，不是本文在陈皮柑独立测试集上的复测结果。当前权重为公开橙类果园数据训练的模型，可检测树上橙黄色柑橘；成熟度为框内颜色估算，大小为目标框相对面积，二者都不是模型分类或真实果径。")
figure("fig-training-curves.png", "图 5-1  YOLOv8 训练损失与验证指标曲线", width=13.5)
table(["指标", "数值", "说明"], [
    ("Precision", "0.807", "模型卡/验证资料"),
    ("Recall", "0.736", "模型卡/验证资料"),
    ("mAP50", "0.801", "模型卡/验证资料"),
    ("成熟度", "颜色估算", "青/转色/成熟，不是分类头输出"),
    ("大小", "相对框面积", "不代表真实果径"),
    ("视频唯一数", "近似跟踪", "无人工逐果 ground truth"),
], widths=[3.2, 4.3, 7.8], caption_text="表 5-3  模型指标与能力边界")
body("因此，本文不把模型包装成“陈皮柑专用检测”，也不把颜色估算写成成熟度分类精度。系统在页面、报表、论文和答辩中都保留这一边界说明；这既是学术诚信要求，也是后续用陈皮柑数据微调的基线。")

h2("5.5　部署与场景验证")
body("系统提供 4 个 BAT：启动系统、打包整个系统、打开数据库和高级工具。启动脚本按“现有 .venv → 全局 Python 3.10—3.12 → 新建 .venv”复用环境，服务默认监听 0.0.0.0，并在终端打印本机和当前主网卡局域网地址；手机与电脑在同一 Wi-Fi 即可访问。完整包包含数据库、storage、模型、.env、runtime 和代码，排除 .venv、dist、素材和 tmp。")
body("浏览器实际播放 9 秒巡检视频，页面分析约 27—28 帧，跟踪唯一数约 51—52，最后一帧 30—32 个；该结果用于验证链路和界面，不作为精度指标。天气作业窗口、巡检改期、公开二维码、报表导出和 AI 摘要均通过接口/页面测试与截图检查。")
body("在模型不可用、天气接口超时、AI 接口超时和错误 token 四类异常下，系统分别回退到 OpenCV 演示、天气缓存、规则问答/规则摘要和 404，不出现白屏或假数据。")

h2("5.6　结果分析")
body("从功能完成度看，系统已经覆盖任务书 P1—P4 的全部硬性要求，并在天气排程、公开追溯、区间估产、AI 简报/摘要/复核/解释和自然语言组合查询上做了扩展。从工程完成度看，143 条自动化测试、完整打包、跨电脑启动、局域网地址打印和失败日志，使系统具备答辩现场演示和交付条件。")
body("从研究深度看，系统的主要不足是模型专用性和真实数据验证：没有陈皮柑独立测试集、没有真实果园完整季节试验、没有逐果 ground truth，SQLite 也不适合高并发生产环境。这些问题不是再增加页面能解决的，而是后续模型微调、真实试用和部署复测的重点。")

# ================= 第六章 =================
h1("第六章　总结与展望")
h2("6.1　工作总结")
body("本文完成了一套可运行、可打包、可追溯的陈皮柑果园智慧管理系统。系统以巡检批次为主线，把果园建档、影像采集、YOLO 识别、人工复核、估产、采收和报表串成闭环；在基础功能之上，增加天气作业窗口与巡检排程、公开批次二维码、主动式今日简报、报表 AI 摘要、复核建议、天气解释和组合查询，提升了系统的可执行性、可解释性和演示完整度。")
body("系统最终包含 15 个 Flask 蓝图、11 张数据表、143 条自动化测试和完整 Windows 分发脚本。所有业务数字来自数据库，模型只负责检测和语言组织；模型、天气和 AI 失败都有明确降级路径。")

h2("6.2　主要特色")
for text in [
    "业务闭环完整：不是单点识别演示，而是从建档到报表、从批次到公开追溯的可追溯链路。",
    "边界诚实：原始/复核、演示/真实、模型能力与近似值都在系统中标注。",
    "天气进入决策：作业窗口和巡检改期把天气从展示变成行动。",
    "估产表达不确定性：点估计 + 泊松近似区间 + 可信度。",
    "批次可追溯：带签名的公开页让路人扫码即可查看，不需要账号。",
    "AI 有事实依据：简报、摘要、复核、天气解释和组合查询都以数据库事实为输入，失败回退规则。",
    "本地优先：SQLite、本地模型、本地 LLM，零选项启动与完整打包。",
]:
    bullet(text)

h2("6.3　不足与展望")
body("当前系统仍有四类不足。第一，检测模型不是陈皮柑专用模型，成熟度和大小只是估算；后续应采集新会陈皮柑数据，建立独立训练/验证/测试集，报告可复现的 P/R/mAP 和混淆矩阵。第二，未在真实果园开展完整季节试验，视频唯一数没有逐果 ground truth；后续应选择一个果园、一个批次做人工对照。第三，部署只在开发机和少量环境验证，仍需在第三台干净 Windows 电脑和弱网环境下复测首次安装。第四，SQLite 适合单机/小团队，不是高并发生产架构；如果扩展到多园区，需要服务端数据库、对象存储和任务队列。")
body("后续工作优先级为：用陈皮柑数据微调并建立独立测试集；增加图像质量门控和复核优先级；在干净 Windows/弱网环境复测部署；把手机表格改成卡片式并验证 Safari；在真实果园开展小范围试用，建立人工逐果 ground truth；在具备硬件和坐标数据后再考虑无人机、GPS 和正射影像。")

# ================= 致谢 =================
h1("致　谢")
body("本课题从选题、需求分析、系统实现到论文撰写，得到了指导教师的耐心指导。老师在任务书解读、模型边界、系统演示和论文规范方面提出了许多关键意见，使我没有把“能跑通”当成“已完成”，也避免了对模型能力的夸大。")
body("感谢信息与人工智能学院的各位老师在学习期间给予的帮助，感谢同学在界面体验、测试和答辩演练中的反馈。感谢开源社区提供 Flask、SQLAlchemy、Ultralytics、OpenCV、ReportLab、OpenPyXL、Chart.js 等工具，使这套系统能够在普通 Windows 电脑上完成从识别到报表的完整闭环。")
body("最后感谢家人一直以来的支持。由于个人能力和时间有限，系统中仍有不足，恳请各位老师批评指正。")

# ================= 参考文献 =================
h1("参考文献")
refs = [
    "[1] Redmon J, Divvala S, Girshick R, et al. You Only Look Once: Unified, Real-Time Object Detection[C]. CVPR, 2016: 779-788.",
    "[2] Jocher G, Chaurasia A, Qiu J. Ultralytics YOLOv8 Documentation[EB/OL]. https://docs.ultralytics.com/models/yolov8/, 2026.",
    "[3] Grinberg M. Flask Web Development: Developing Web Applications with Python[M]. 2nd ed. O'Reilly Media, 2018.",
    "[4] SQLAlchemy Authors. SQLAlchemy 2.0 Documentation[EB/OL]. https://docs.sqlalchemy.org/, 2026.",
    "[5] Open-Meteo. Weather Forecast API Documentation[EB/OL]. https://open-meteo.com/en/docs, 2026.",
    "[6] Qwen Team. Qwen Technical Report[R]. 2023.",
    "[7] ISO/IEC 18004:2015. Information technology — Automatic identification and data capture techniques — QR Code bar code symbology specification[S]. 2015.",
    "[8] Fielding R T. Architectural Styles and the Design of Network-based Software Architectures[D]. University of California, Irvine, 2000.",
    "[9] Python Software Foundation. Python 3.10 Documentation[EB/OL]. https://docs.python.org/3.10/, 2026.",
    "[10] 李航. 统计学习方法[M]. 2版. 北京: 清华大学出版社, 2019.",
    "[11] 周志华. 机器学习[M]. 北京: 清华大学出版社, 2016.",
    "[12] 农业农村部. 柑橘生产技术规程: NY/T 975—2021[S]. 北京: 中国农业出版社, 2021.",
]
for ref in refs:
    p = doc.add_paragraph()
    p.paragraph_format.line_spacing = 1.2
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.left_indent = Pt(21)
    p.paragraph_format.first_line_indent = Pt(-21)
    run = p.add_run(ref)
    set_run_font(run, size=9.5)

# ================= 附录 =================
h1("附　录")
h2("附录 A　启动与访问")
body("Windows 下双击“启动系统.bat”，终端会打印本机地址和局域网地址；手机与电脑在同一 Wi-Fi/热点即可访问。首次安装如被防火墙拦截，使用“高级工具.bat → [5] 允许手机访问”。只想本机访问时可在 .env 设置 HOST=127.0.0.1。")
h2("附录 B　测试命令")
body("在项目根目录执行 python -m pytest -q，最近一次结果为 143 passed。只验证估产、报表、助手、追溯和公开页时，可执行 python -m pytest -q tests/test_analysis.py。")
h2("附录 C　模型与数据边界")
body("检测权重为公开橙类果园数据训练的模型，不是新会陈皮柑专用模型；模型卡指标 P=0.807、R=0.736、mAP50=0.801 不是本文独立复测结果。成熟度为颜色估算，大小为目标框相对面积，视频唯一数为近似跟踪值。系统截图中的演示数据、演示模式均在页面或报表中标注。")

# ---------------- 保存 ----------------
settings = doc.settings.element
update = OxmlElement("w:updateFields")
update.set(qn("w:val"), "true")
settings.append(update)
doc.core_properties.title = "陈皮柑果园智慧管理系统的设计与实现"
doc.core_properties.author = "白誉民"
doc.core_properties.subject = "广东交通职业技术学院毕业设计（论文）"

if OUT.exists():
    backup = OUT.with_name("论文-陈皮柑果园智慧管理系统_旧版.docx")
    if not backup.exists():
        import shutil
        shutil.copy2(OUT, backup)
doc.save(OUT)
print("saved", OUT)
print("paragraphs", len(doc.paragraphs), "tables", len(doc.tables), "images", len(doc.inline_shapes))
