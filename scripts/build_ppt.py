# -*- coding: utf-8 -*-
"""生成答辩 PPT（16:9）。结构图全部用 PPT 原生形状绘制，字号可控、投影清晰。"""
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn as _qn
from pptx.util import Inches, Pt

BASE = Path(__file__).resolve().parent.parent
IMG = BASE / "docs" / "images" / "v2"
OUT = BASE / "docs" / "答辩PPT-陈皮柑果园智慧管理系统.pptx"

GREEN = RGBColor(0x24, 0x45, 0x2A)
ORANGE = RGBColor(0xE8, 0x85, 0x1E)
INK = RGBColor(0x1D, 0x1D, 0x1F)
GREY = RGBColor(0x6E, 0x6E, 0x73)
LIGHT = RGBColor(0xF4, 0xF6, 0xF1)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
LINE = RGBColor(0xCF, 0xD5, 0xC8)
PALE = RGBColor(0xD8, 0xE2, 0xD2)
CREAM = RGBColor(0xFD, 0xF3, 0xE7)
FONT = "微软雅黑"

prs = Presentation()
prs.slide_width = Inches(13.333)
prs.slide_height = Inches(7.5)
BLANK = prs.slide_layouts[6]
TOTAL = []
W = 13.333


def _font(run, size, bold=False, color=INK, name=FONT):
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    run.font.name = name


def textbox(slide, x, y, w, h, text, size=14, bold=False, color=INK, align=PP_ALIGN.LEFT,
            anchor=MSO_ANCHOR.TOP, line=1.25):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = 0
    tf.margin_right = 0
    tf.margin_top = 0
    tf.margin_bottom = 0
    for i, line_text in enumerate(text.split("\n")):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = line
        r = p.add_run()
        r.text = line_text
        _font(r, size, bold, color)
    return box


def rect(slide, x, y, w, h, fill=None, line=None, shape=MSO_SHAPE.ROUNDED_RECTANGLE,
         line_w=1.0, dash=False, adj=0.1):
    shp = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        try:
            shp.adjustments[0] = adj
        except Exception:
            pass
    if fill is None:
        shp.fill.background()
    else:
        shp.fill.solid()
        shp.fill.fore_color.rgb = fill
    if line is None:
        shp.line.fill.background()
    else:
        shp.line.color.rgb = line
        shp.line.width = Pt(line_w)
        if dash:
            from pptx.enum.dml import MSO_LINE_DASH_STYLE
            shp.line.dash_style = MSO_LINE_DASH_STYLE.DASH
    shp.shadow.inherit = False
    style_el = shp._element.find(_qn("p:style"))
    if style_el is not None:
        shp._element.remove(style_el)
    shp.text_frame.word_wrap = True
    return shp


def blank():
    s = prs.slides.add_slide(BLANK)
    bg = s.background.fill
    bg.solid()
    bg.fore_color.rgb = WHITE
    TOTAL.append(s)
    return s


def footer(slide):
    rect(slide, 0.62, 6.98, 12.1, 0.015, fill=LINE, shape=MSO_SHAPE.RECTANGLE)
    textbox(slide, 0.62, 7.05, 7.0, 0.26, "陈皮柑果园智慧管理系统 · 毕业设计答辩", size=9, color=GREY)
    textbox(slide, 11.9, 7.05, 0.8, 0.26, f"{len(TOTAL):02d}", size=9, color=GREY, align=PP_ALIGN.RIGHT)


def slide_title(slide, title, kicker=None):
    rect(slide, 0.62, 0.58, 0.09, 0.46, fill=ORANGE, shape=MSO_SHAPE.RECTANGLE)
    textbox(slide, 0.85, 0.52, 11.6, 0.6, title, size=26, bold=True, color=INK)
    if kicker:
        textbox(slide, 0.85, 1.08, 11.8, 0.34, kicker, size=12.5, color=GREY)
    footer(slide)


def fit(slide, name, x, y, bw, bh, frame=True, caption=None, cap_size=9.5):
    path = IMG / name
    if not path.exists():
        print("MISSING", name)
        return None
    iw, ih = Image.open(path).size
    scale = min(bw / iw, bh / ih)
    w, h = iw * scale, ih * scale
    px = x + (bw - w) / 2
    py = y + (bh - h) / 2
    if frame:
        rect(slide, px - 0.035, py - 0.035, w + 0.07, h + 0.07, fill=None, line=LINE, line_w=0.75)
    slide.shapes.add_picture(str(path), Inches(px), Inches(py), Inches(w), Inches(h))
    if caption:
        textbox(slide, x, y + bh + 0.06, bw, 0.26, caption, size=cap_size, color=GREY, align=PP_ALIGN.CENTER)
    return w, h


def flow(slide, steps, x, y, w, step_h=0.5, gap=0.15, title_size=13, sub_size=9.5):
    """纵向单列流程：序号 + 标题 + 说明 + 向下箭头。"""
    for i, (title, sub) in enumerate(steps):
        yy = y + i * (step_h + gap)
        d = 0.3
        rect(slide, x, yy + (step_h - d) / 2, d, d, fill=GREEN, shape=MSO_SHAPE.OVAL)
        textbox(slide, x, yy + (step_h - d) / 2 + 0.035, d, 0.22, str(i + 1),
                size=9.5, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
        box_x = x + d + 0.13
        box_w = w - (box_x - x)
        rect(slide, box_x, yy, box_w, step_h, fill=LIGHT, line=LINE, line_w=0.9)
        if sub:
            textbox(slide, box_x + 0.15, yy + 0.045, box_w - 0.3, 0.26, title,
                    size=title_size, bold=True, color=INK)
            textbox(slide, box_x + 0.15, yy + step_h - 0.24, box_w - 0.3, 0.22, sub,
                    size=sub_size, color=GREY)
        else:
            textbox(slide, box_x + 0.15, yy + step_h / 2 - 0.13, box_w - 0.3, 0.26, title,
                    size=title_size, bold=True, color=INK)
        if i < len(steps) - 1:
            rect(slide, box_x + 0.4, yy + step_h + 0.01, 0.13, gap - 0.02,
                 fill=RGBColor(0x9A, 0xAA, 0x94), shape=MSO_SHAPE.DOWN_ARROW)


def note_card(slide, x, y, w, h, head, body, fill=LIGHT, head_color=GREEN, size=10):
    rect(slide, x, y, w, h, fill=fill)
    textbox(slide, x + 0.18, y + 0.12, w - 0.36, 0.28, head, size=size + 2, bold=True, color=head_color)
    textbox(slide, x + 0.18, y + 0.44, w - 0.36, h - 0.55, body, size=size, color=INK, line=1.35)


def section_slide(num, title, subs):
    s = blank()
    rect(s, 0, 0, W, 7.5, fill=GREEN, shape=MSO_SHAPE.RECTANGLE)
    textbox(s, 0.95, 2.1, 2.4, 1.4, num, size=76, bold=True, color=RGBColor(0x4E, 0x71, 0x4F))
    textbox(s, 0.95, 3.2, 10.5, 0.9, title, size=34, bold=True, color=WHITE)
    rect(s, 1.0, 4.28, 1.6, 0.06, fill=ORANGE, shape=MSO_SHAPE.RECTANGLE)
    textbox(s, 0.98, 4.5, 10.0, 0.9, subs, size=13, color=PALE, line=1.5)
    footer(s)
    return s


# ============================================================ 1 封面
s = blank()
rect(s, 0, 0, W, 7.5, fill=RGBColor(0xFA, 0xFA, 0xF8), shape=MSO_SHAPE.RECTANGLE)
rect(s, 0, 0, 0.22, 7.5, fill=GREEN, shape=MSO_SHAPE.RECTANGLE)
s.shapes.add_picture(str(IMG / "cover-band.jpg"), Inches(8.62), Inches(0),
                     width=Inches(4.72), height=Inches(7.5))
rect(s, 8.56, 0, 0.06, 7.5, fill=ORANGE, shape=MSO_SHAPE.RECTANGLE)
textbox(s, 0.95, 0.72, 7.4, 0.4, "广东交通职业技术学院 · 信息与人工智能学院 · 2026 届", size=12, color=GREY)
textbox(s, 0.95, 1.5, 7.9, 1.5, "陈皮柑果园智慧管理系统\n设计与实现", size=38, bold=True, color=INK, line=1.1)
rect(s, 0.97, 3.1, 1.5, 0.06, fill=ORANGE, shape=MSO_SHAPE.RECTANGLE)
textbox(s, 0.95, 3.32, 7.5, 0.9,
        "面向 YOLO 检测、大模型分析、天气作业窗口与报表导出的本地化系统",
        size=14.5, color=GREY, line=1.35)
textbox(s, 0.95, 4.2, 7.6, 0.4, "专业：人工智能技术应用　　姓名：白誉民　　学号：24137050201",
        size=12.5, color=INK)
rect(s, 0.95, 4.95, 7.5, 1.75, fill=None, line=RGBColor(0xC9, 0xD0, 0xC4), dash=True)
textbox(s, 1.12, 5.06, 7.1, 0.3, "小组成员分工（答辩前自行填写）", size=11, bold=True, color=GREEN)
textbox(s, 1.12, 5.42, 7.1, 1.1,
        "成员 A（学号）：______________________　负责 ____________________\n"
        "成员 B（学号）：______________________　负责 ____________________\n"
        "成员 C（学号）：______________________　负责 ____________________",
        size=10.5, color=GREY, line=1.5)

# ============================================================ 2 目录
s = blank()
slide_title(s, "汇报结构", "按论文顺序：先把系统讲清楚，再讲四个重点模块，最后给结果与边界")
items = [
    ("01", "选题背景与系统设计", "为什么做、做成什么样"),
    ("02", "重点一 · YOLOv8 检测", "模型、推理、跟踪、复核"),
    ("03", "重点二 · 大模型分析", "意图 → 查库 → 表达"),
    ("04", "重点三 · 天气作业窗口", "预报 → 宜/慎/停 → 排程"),
    ("05", "重点四 · 报表导出", "Excel / PDF / 归档"),
    ("06", "支撑功能与测试", "其余模块、143 条测试、边界"),
]
for i, (num, title, sub) in enumerate(items):
    col, row = i % 2, i // 2
    x = 0.86 + col * 6.05
    y = 1.72 + row * 1.72
    rect(s, x, y, 5.6, 1.42, fill=LIGHT)
    textbox(s, x + 0.24, y + 0.26, 0.9, 0.8, num, size=26, bold=True, color=ORANGE)
    textbox(s, x + 1.12, y + 0.3, 4.3, 0.45, title, size=15.5, bold=True, color=INK)
    textbox(s, x + 1.12, y + 0.86, 4.3, 0.35, sub, size=11, color=GREY)

# ============================================================ 3 背景
s = blank()
slide_title(s, "为什么要做这套系统", "陈皮柑种植管理的四个断点")
for i, (head, body) in enumerate([("记录散", "纸质表格 + 手机相册 + 口头交接"),
                                  ("数不准", "人工数果、人工估产，没有依据"),
                                  ("排不明", "天气预警与打药、采收、巡检脱节"),
                                  ("报不齐", "每个阶段手工合并多张表格")]):
    x = 0.86 + i * 3.06
    rect(s, x, 1.9, 2.82, 1.95, fill=LIGHT)
    textbox(s, x + 0.26, 2.06, 2.3, 0.5, head, size=20, bold=True, color=GREEN)
    textbox(s, x + 0.26, 2.66, 2.35, 1.05, body, size=12, color=GREY, line=1.35)
textbox(s, 0.86, 4.12, 11.8, 0.5,
        "目标：把「看得见的图片、算得出的估产、可追溯的记录、能执行的建议、拿得出手的报告」放进一套系统",
        size=14, bold=True, color=INK)
for i, (k, v) in enumerate([("检测", "YOLOv8 真实推理"), ("决策", "天气 → 作业窗口"), ("表达", "大模型 + 报表")]):
    x = 0.86 + i * 4.03
    rect(s, x, 4.9, 3.72, 1.35, fill=GREEN)
    textbox(s, x + 0.3, 5.02, 3.0, 0.45, k, size=17, bold=True, color=WHITE)
    textbox(s, x + 0.3, 5.56, 3.1, 0.4, v, size=12, color=PALE)

# ============================================================ 4 架构（原生）
s = blank()
slide_title(s, "系统总体设计", "四层架构：页面只管展示，业务只管流程，服务封装能力，数据落盘可备份")
layers = [
    ("表现层", "Jinja2 模板与卡片式界面　·　Chart.js 图表　·　原生 JavaScript 交互　·　移动端底部导航"),
    ("业务层", "15 个 Flask 蓝图　·　登录会话与角色校验　·　表单校验与分页筛选　·　REST：/api/charts、/api/ai-brief"),
    ("服务层", "detector 检测　·　tracker 跟踪　·　weather 天气规则　·　yield_service 估产　·　brief / llm 问答　·　reports 报表"),
    ("数据层", "SQLite（11 张表，instance/orchard.db）　·　storage 原图　·　storage 结果图　·　storage 报表归档"),
]
y = 1.68
for name, items in layers:
    rect(s, 0.86, y, 1.35, 1.02, fill=GREEN)
    textbox(s, 0.86, y + 0.3, 1.35, 0.4, name, size=13.5, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
    rect(s, 2.34, y, 10.1, 1.02, fill=LIGHT, line=LINE, line_w=0.9)
    textbox(s, 2.56, y + 0.14, 9.7, 0.75, items, size=11.5, color=INK, line=1.4)
    y += 1.16
textbox(s, 0.86, 6.42, 11.6, 0.35,
        "模型在进程内单例加载；报表与图片全部落盘，数据库只存路径与元数据 —— 备份时复制数据库 + storage 即可。",
        size=10.5, color=GREY)

# ============================================================ 5 业务主线（原生）
s = blank()
slide_title(s, "一条主线：从建档到报表", "主线单向：每一步的产出是下一步的输入；三条横向能力挂在主线旁边")
flow(s, [
    ("果园 / 地块建档", "名称、面积、品种、株数；坐标供天气模块使用"),
    ("创建巡检批次", "计划日期、负责人、方式；批次是贯穿全程的主键"),
    ("上传巡检影像", "校验格式与大小，原图与结果图分开存"),
    ("YOLO 目标检测", "逐目标保存类别、置信度、坐标、相对大小、颜色成熟度"),
    ("人工复核", "复核值单独保存，模型原始值不覆盖"),
    ("产量估算 → 实际采收", "点估计 + 泊松区间；采收后回填真实产量做对比"),
    ("报表导出与归档", "巡检 / 分级 / 估产三类，Excel 与 PDF"),
], 0.86, 1.62, 7.5, step_h=0.55, gap=0.14, title_size=12.5, sub_size=9)
for head, body, fill, yy in [
    ("天气作业窗口", "挂在「创建巡检批次」旁\n预报 → 宜/慎/停 → 建议改期", CREAM, 1.95),
    ("公开追溯二维码", "挂在「检测完成」旁\n扫码免登录看批次汇总", LIGHT, 3.6),
    ("AI 分析", "挂在「复核 / 报表」旁\n简报、摘要、问答都基于库内事实", LIGHT, 5.25),
]:
    note_card(s, 8.72, yy, 3.75, 1.45, head, body, fill=fill, size=9.5)

# ============================================================ 6 数据库（原生）
s = blank()
slide_title(s, "数据库设计：11 张表，主线只用 6 张", "外键把「果园 → 地块 → 批次 → 影像 → 识别 → 检测框」串起来")
tables = [
    ("orchards", "id · name · area_mu · variety"),
    ("plots", "orchard_id · name · tree_count"),
    ("inspection_plans", "orchard_id · plot_id · status"),
    ("images", "plan_id · stored_path · sample_trees"),
    ("recognition_runs", "image_id · mode · total_count"),
    ("detections", "run_id · class_name · confidence"),
]
for i, (name, cols) in enumerate(tables):
    col, row = i % 3, i // 3
    x = 0.86 + col * 3.95
    y = 1.66 + row * 1.4
    rect(s, x, y, 3.6, 1.16, fill=LIGHT, line=LINE, line_w=0.9)
    rect(s, x, y, 3.6, 0.38, fill=GREEN, adj=0.18)
    textbox(s, x + 0.16, y + 0.06, 3.2, 0.28, name, size=12, bold=True, color=WHITE)
    textbox(s, x + 0.16, y + 0.48, 3.3, 0.6, cols, size=9.5, color=INK, line=1.35)
textbox(s, 0.86, 4.5, 11.6, 0.35,
        "其余 5 张：yield_estimates 估产 · harvest_records 采收 · reports 报表归档 · weather_cache 天气缓存 · users 用户",
        size=10, color=GREY)
for i, (head, body) in enumerate([
    ("原始与复核分离", "total_count 与 reviewed_count 分开存，统计用有效值"),
    ("演示与真实分离", "is_demo、mode 与页面标注一起标记演示数据"),
    ("参数可追溯", "估产保存公式与全部输入，任何数字都能复算"),
    ("失败可降级", "天气用缓存，模型不可用回退规则问答"),
]):
    x = 0.86 + i * 3.02
    rect(s, x, 5.05, 2.85, 1.35, fill=WHITE, line=LINE, line_w=0.9)
    textbox(s, x + 0.16, 5.17, 2.5, 0.28, head, size=11.5, bold=True, color=GREEN)
    textbox(s, x + 0.16, 5.53, 2.55, 0.78, body, size=9, color=GREY, line=1.3)

# ============================================================ 7 章节 01
section_slide("01", "YOLOv8 果实检测模块", "模型单例加载 · 逐目标落库 · 视频逐帧跟踪 · 人工复核分离")

# ============================================================ 8 检测流程（原生）
s = blank()
slide_title(s, "检测流程：从一张巡检图到可统计的数字", "七个环节，每一步都能追溯到具体图片与模型版本")
flow(s, [
    ("读取配置与模型状态", "MODEL_PATH / CONF / IMGSZ / DEVICE，缺权重直接给提示"),
    ("进程内单例加载权重", "按文件 mtime 命中缓存，换权重文件无需重启服务"),
    ("图像预处理与推理", "model.predict(conf=0.25, iou=0.45, imgsz=640, device)"),
    ("解析检测框", "类别、置信度、xyxy 坐标逐条取出"),
    ("相对大小与成熟度", "框面积占整图比例 + 框内 HSV 橙色占比（不是模型分类）"),
    ("绘制结果图并落盘", "storage/results/年月/随机名.jpg，原图不动"),
    ("写入数据库 + 人工复核", "recognition_runs / detections；复核值单独保存"),
], 0.86, 1.6, 7.35, step_h=0.58, gap=0.13, title_size=12.5, sub_size=9)
note_card(s, 8.55, 1.7, 3.9, 1.45, "单例加载的意义", "第一次加载 1—3 秒，之后每张图只需毫秒级；换模型不用重启。", size=9.5)
note_card(s, 8.55, 3.35, 3.9, 1.5, "失败也记录", "识别失败会写入 error_message 与状态，不会把失败伪装成成功。", size=9.5)
note_card(s, 8.55, 5.05, 3.9, 1.4, "能力边界", "成熟度是颜色估算、大小是相对面积，页面与报表都标注。", size=9.5)

# ============================================================ 9 核心代码
s = blank()
slide_title(s, "核心实现：两段关键代码", "完整代码见论文第三章「代码 3-1 ~ 3-8」，均摘自真实源码")
rows = [
    ("代码 3-2　进程内单例加载",
     "def get_yolo_model():\n    mtime = p.stat().st_mtime\n    with _lock:\n        if cached and cached[0] == mtime:\n            return cached[1]\n        model = YOLO(path)\n        _cache[path] = (mtime, model)"),
    ("代码 3-4　推理与检测框解析",
     "r = model.predict(img, conf=0.25,\n                   iou=0.45, imgsz=640,\n                   verbose=False, device=dev)[0]\nfor xyxy, conf, cls in zip(\n        r.boxes.xyxy.cpu().numpy(), ...):\n    dets.append({...})"),
]
for i, (title, code) in enumerate(rows):
    x = 0.86 + i * 6.05
    rect(s, x, 1.66, 5.7, 3.55, fill=RGBColor(0xF6, 0xF7, 0xF5), line=LINE)
    textbox(s, x + 0.24, 1.8, 5.2, 0.34, title, size=12.5, bold=True, color=GREEN)
    tb = s.shapes.add_textbox(Inches(x + 0.24), Inches(2.24), Inches(5.2), Inches(2.8))
    tf = tb.text_frame
    tf.word_wrap = True
    for j, line in enumerate(code.split("\n")):
        p = tf.paragraphs[0] if j == 0 else tf.add_paragraph()
        p.line_spacing = 1.35
        r = p.add_run()
        r.text = line
        _font(r, 11, False, INK, "Consolas")
rect(s, 0.86, 5.4, 11.9, 1.0, fill=LIGHT)
textbox(s, 1.1, 5.55, 11.4, 0.7,
        "关键点：模型只在进程内加载一次，单张识别从「十几秒」降到毫秒级；推理参数全部来自配置，换权重文件无需重启服务。",
        size=11.5, color=INK, line=1.3)

# ============================================================ 10 实测一
s = blank()
slide_title(s, "实测一：单图 98 个目标，检测框逐条可查", "A23_20250310_2.jpg（1600×2676）· 设备 GPU · conf 0.25")
fit(s, "08-detect-stage.jpg", 0.86, 1.66, 3.05, 4.35, caption="识别画面（检测框 + 置信度）")
fit(s, "11-detect-table.jpg", 4.15, 1.66, 8.6, 3.15, caption="检测框明细：类别 / 置信度 / 坐标 / 面积占比 / 相对大小 / 颜色成熟度")
for i, (num, label) in enumerate([("98", "单图目标数"), ("3109", "单图耗时 ms"),
                                  ("9475", "全库目标总数"), ("38", "实时单帧 ms")]):
    x = 4.15 + i * 2.2
    rect(s, x, 5.32, 2.0, 0.86, fill=LIGHT)
    textbox(s, x + 0.14, 5.4, 1.7, 0.42, num, size=17, bold=True, color=ORANGE)
    textbox(s, x + 0.14, 5.84, 1.8, 0.28, label, size=8.5, color=GREY)

# ============================================================ 11 实测二
s = blank()
slide_title(s, "实测二：视频给的是唯一数，不是帧数相加", "80 帧巡检视频 · 浏览器逐帧上传 · 轻量 IoU 跟踪")
fit(s, "15-live-video.jpg", 0.86, 1.66, 8.6, 4.75, caption="图 3-5　视频逐帧检测与跟踪唯一数")
rect(s, 9.75, 1.72, 2.85, 4.55, fill=LIGHT)
textbox(s, 9.95, 1.86, 2.5, 0.3, "本次实测", size=12, bold=True, color=GREEN)
textbox(s, 9.95, 2.26, 2.5, 3.9,
        "分析帧数　38\n跟踪唯一数　16\n最高一帧　17\n最后一帧　14\n平均 14.9 个/帧\n帧率　3.8 fps",
        size=10.5, color=INK, line=1.5)
textbox(s, 9.95, 5.35, 2.55, 0.85,
        "遮挡、镜头移动、目标进出画面会造成重复或漏计，页面已标注为近似值。",
        size=8.5, color=GREY, line=1.3)

# ============================================================ 12 章节 02
section_slide("02", "大模型智能分析模块", "模型在语言层 · 数据在数据库 · 失败可回退")

# ============================================================ 13 AI 流程（原生）
s = blank()
slide_title(s, "核心思路：模型不碰业务数字", "六步走：提问 → 意图 → 查库 → 事实 → 表达 → 依据；任何一步失败都不产生假数据")
flow(s, [
    ("用户用自然语言提问", "聊天框、首页简报按钮、报表 AI 摘要"),
    ("模型输出 JSON 意图", "11 类意图 + 参数；temperature=0，格式受 JSON 约束"),
    ("后端执行真实 SQL", "按意图与时间范围查询，模型不接触数据库"),
    ("整理成结构化事实", "数量、名称、日期、区间，逐行给出"),
    ("模型组织语言", "只允许使用事实；纯文本、无 Markdown"),
    ("返回回答 + 依据", "页面显示意图标签，可展开「数据库依据」逐条核对"),
], 0.86, 1.6, 7.35, step_h=0.6, gap=0.16, title_size=12.5, sub_size=9)
note_card(s, 8.55, 1.7, 3.9, 1.95, "举例：上个月哪个果园估产最高",
          '{"intent":"yield_ranking",\n "period":"last_month","limit":3}\n后端：过滤 → 每园取最新 → 排序', size=9)
note_card(s, 8.55, 3.85, 3.9, 1.35, "为什么模型编不了", "它拿到的只有事实行，没有编造名称与日期的空间。", size=9.5)
note_card(s, 8.55, 5.38, 3.9, 1.15, "失败怎么办", "模型不可用 → 规则问答，并提示原因。", size=9.5)

# ============================================================ 14 产出①
s = blank()
slide_title(s, "产出①：驾驶舱「AI 今日简报」", "规则版先显示，模型改写后异步替换并标注来源")
fit(s, "06-ai-brief-ai.jpg", 0.86, 1.72, 11.9, 2.4, caption="图层标注「AI 生成 · qwen3:8b · 依据数据库」，四条提醒都对应真实记录")
for i, (head, body) in enumerate([
    ("事实在前", "待执行巡检 / 待识别影像 / 异常点位 / 当日窗口"),
    ("长度受限", "标题 22 字、正文 45 字，不能新增数字与日期"),
    ("失败可回退", "模型不可用则保留规则版，不产生假数据"),
]):
    note_card(s, 0.86 + i * 4.03, 4.62, 3.72, 1.25, head, body, size=9.5)
rect(s, 0.86, 6.1, 11.9, 0.72, fill=LIGHT)
textbox(s, 1.08, 6.22, 11.4, 0.5,
        "简报在驾驶舱首屏，点任意一条可跳到对应页面：巡检计划、待识别影像、异常结果、天气预警。",
        size=10.5, color=INK)

# ============================================================ 15 产出②
s = blank()
slide_title(s, "产出②：业务助手先查库、再说话", "问题「还有哪些巡检任务没完成」")
fit(s, "29-assistant-chat-card.jpg", 0.86, 1.66, 5.5, 4.9, caption="图 4-3　意图标签 + 回答 + 数据库依据")
textbox(s, 6.75, 1.8, 5.9, 0.4, "回答里能看到的四样东西", size=14, bold=True, color=GREEN)
for i, (head, body) in enumerate([
    ("意图标签", "「理解：未完成巡检」—— 模型只负责分类，不负责数字"),
    ("事实回答", "52 个未完成计划，按批次分组列出名称与日期"),
    ("数据库依据", "展开可见 53 行查询结果，可逐条与页面核对"),
    ("追问建议", "基于当前意图推荐下一个问题，便于现场演示"),
]):
    y = 2.32 + i * 1.02
    textbox(s, 6.75, y, 5.9, 0.3, head, size=12.5, bold=True, color=GREEN)
    textbox(s, 6.75, y + 0.3, 5.9, 0.34, body, size=10.5, color=GREY)
textbox(s, 6.75, 6.0, 5.9, 0.5, "模型停掉时：回答退化为规则查询结果，并提示「AI 暂不可用」原因。",
        size=10, color=GREY, line=1.3)

# ============================================================ 16 产出③④
s = blank()
slide_title(s, "产出③④：报表摘要与天气解释", "两处都是「后端给结论，模型只写话」")
fit(s, "25-reports-ai.jpg", 0.86, 1.74, 11.9, 1.55, caption="报表 AI 摘要：只依据报表事实写 120—220 字，不新增数字")
fit(s, "22-weather-ai-explain.jpg", 0.86, 4.05, 11.9, 2.1,
    caption="天气 AI 解释：解释「为什么建议改期」，不改动日期与天气结论")
textbox(s, 0.86, 6.55, 11.9, 0.35,
        "两处都保留原始数据与规则结果：关掉模型，页面仍然给出规则摘要与规则文案。",
        size=10, color=GREY)

# ============================================================ 17 章节 03
section_slide("03", "天气作业窗口模块", "把「天气预报」翻译成「今天该不该下地、先去哪块地」")

# ============================================================ 18 天气流程（原生）
s = blank()
slide_title(s, "天气怎么变成行动", "Open-Meteo 7 天预报 → 风险规则 → 宜/慎/停 → 排程建议")
flow(s, [
    ("确定果园定位", "果园经纬度；未设置时回落到新会默认位置"),
    ("读天气缓存", "30 分钟内直接复用，不重复请求接口"),
    ("请求 Open-Meteo 7 天预报", "超时 8 秒；失败回退旧缓存并标注「可能已过期」"),
    ("解析逐日要素", "降水、降水概率、风速、最高/最低温、湿度"),
    ("规则评估风险等级", "暴雨 / 干旱 / 高温 / 低温 / 大风 / 高湿病害 → 低·中·高"),
    ("生成宜 / 慎 / 停窗口", "一句结论 + 两条优先动作 + 触发原因"),
    ("巡检排程建议", "首个「宜」作业日 + 一键改期（管理员确认）"),
], 0.86, 1.6, 7.35, step_h=0.58, gap=0.13, title_size=12.5, sub_size=9)
note_card(s, 8.55, 1.7, 3.9, 1.4, "阈值集中一处", "IMPACT_RULES 里配置，测试直接引用，不会出现文档与代码两套阈值。", size=9.5)
note_card(s, 8.55, 3.3, 3.9, 1.35, "判定顺序", "先雨 → 再风 → 后温度，取最严格的那一级。", size=9.5)
note_card(s, 8.55, 4.85, 3.9, 1.6, "不装作最优", "这是规则型建议，不宣称替代农技判断；改期由人确认后才写库。", size=9.5)

# ============================================================ 19 天气实测
s = blank()
slide_title(s, "实测：12 月 1 日 · 新会 · 中风险", "当前 19℃ / 湿度 90% / 风速 5.4 km/h；未来三天均「宜」")
fit(s, "18-weather-now.jpg", 0.86, 1.66, 6.25, 2.7,
    caption="当前天气与整体影响：19℃ / 湿度 90% / 中风险 / 两条风险依据")
textbox(s, 0.86, 4.85, 6.25, 1.95,
        "· 风险全部由规则算出：7 天累计降水 3.0 mm、最高温 31℃ → 干旱（中）；\n"
        "  湿度 90%、均温 25.2℃ → 高湿病害（中）\n"
        "· 每条风险都给「触发依据 + 农事建议」，不只给一个等级\n"
        "· 物候阶段按月份估算，页面已标注；整体风险与高风险天数一并给出",
        size=10, color=INK, line=1.45)
fit(s, "19-weather-window.jpg", 7.4, 1.7, 5.15, 1.3, caption="作业窗口：每天一句结论 + 两条优先动作")
fit(s, "21-weather-plans.jpg", 7.4, 3.75, 5.15, 1.1, caption="受影响计划：对齐窗口，给出建议日期与改期按钮")
textbox(s, 7.4, 5.5, 5.15, 1.3,
        "改期需要管理员点确认才写库；规则只给建议，\n不宣称是最优排程。",
        size=10, color=GREY, line=1.4)

# ============================================================ 20 章节 04
section_slide("04", "报表导出模块", "巡检 / 分级 / 估产三类报表 · Excel 与 PDF 双格式 · 自动归档")

# ============================================================ 21 报表流程（原生）
s = blank()
slide_title(s, "报表：内容与格式分离", "先构建与格式无关的报表字典，再交给 Excel / PDF 两个渲染器")
flow(s, [
    ("选择报表类型与范围", "巡检 / 分级 / 估产 × 果园 / 批次 / 日期区间"),
    ("取范围内最新识别结果", "每张影像只取最新一次成功识别，避免重复累计"),
    ("汇总指标与章节", "计划执行 / 识别汇总 / 异常点位 / 影像明细"),
    ("标注演示与风险", "演示模式、异常点位写进警告区，不只写成功数据"),
    ("Excel / PDF 渲染", "标题带、章节条、隔行底色、中文字体、跨页表头"),
    ("归档并记录", "reports 表保存路径、参数与时间，可重复下载"),
], 0.86, 1.62, 7.35, step_h=0.62, gap=0.16, title_size=12.5, sub_size=9)
note_card(s, 8.55, 1.7, 3.9, 1.35, "取数口径", "统计用「有复核用复核、无复核用模型」的有效值，原始值仍保留。", size=9.5)
note_card(s, 8.55, 3.2, 3.9, 1.5, "PDF 三个细节", "封面 + KPI；中文字体注册；章节前 CondPageBreak 防孤行。", size=9.5)
note_card(s, 8.55, 4.85, 3.9, 1.55, "Excel 三个细节", "深绿表头、隔行底色、数字右对齐、冻结窗格、打印页码。", size=9.5)

# ============================================================ 22 PDF 成品
s = blank()
slide_title(s, "成品一：PDF 报表（可直接打印）", "巡检报告——A04 春梢期巡检：4 个章节、8 行明细、3 页")
fit(s, "44-pdf-cover.jpg", 0.86, 1.7, 5.75, 4.4, caption="封面：标题、统计范围、生成时间、3 格 KPI")
fit(s, "45-pdf-body.jpg", 6.85, 1.7, 5.75, 4.4, caption="正文：章节条 + 跨页表头 + 页码，中文正常")
textbox(s, 0.86, 6.35, 11.9, 0.4,
        "同一份数据在页面、PDF、Excel 三处完全一致；导出后写入 reports 表，可重复下载。",
        size=10, color=GREY)

# ============================================================ 23 Excel 成品
s = blank()
slide_title(s, "成品二：Excel 报表（可直接筛选）", "果园级巡检报告：深绿表头、隔行底色、数字右对齐、冻结窗格")
fit(s, "46-excel.jpg", 0.86, 1.66, 11.9, 3.85, caption="图 6-5　Excel 排版：标题带 + 章节条 + 表头 + 隔行底色")
for i, (k, v) in enumerate([("取数", "每张影像最新一次成功识别"), ("样式", "12—38 字符自适应列宽"),
                            ("打印", "横向/纵向自动切换，带页码"), ("归档", "按年月存盘，记录参数")]):
    x = 0.86 + i * 3.02
    rect(s, x, 5.92, 2.85, 0.9, fill=LIGHT)
    textbox(s, x + 0.16, 5.98, 1.0, 0.3, k, size=10.5, bold=True, color=GREEN)
    textbox(s, x + 0.16, 6.28, 2.55, 0.45, v, size=9, color=GREY, line=1.2)

# ============================================================ 24 支撑①
s = blank()
slide_title(s, "支撑功能①：登录、建档、批次", "这些页面决定了检测与报表有没有数据可用")
fit(s, "01-login.jpg", 0.86, 1.72, 3.75, 3.6, caption="登录：PBKDF2 哈希、角色校验")
fit(s, "33-orchards.jpg", 4.78, 1.72, 3.75, 3.6, caption="果园与地块建档：面积、品种、株数、坐标")
fit(s, "30-plan-detail.jpg", 8.7, 1.72, 3.75, 3.6, caption="批次详情：进度、影像、二维码")
textbox(s, 0.86, 5.85, 11.6, 0.9,
        "权限在 before_request 统一校验：普通用户访问管理接口直接 403，不只靠隐藏菜单；"
        "删除有业务数据的果园会被约束拦截。",
        size=10.5, color=GREY, line=1.4)

# ============================================================ 25 支撑②
s = blank()
slide_title(s, "支撑功能②：估产、追溯、移动端", "估产给区间与可信度；批次二维码让路人也能看汇总")
fit(s, "39-yield-detail.jpg", 0.86, 1.68, 5.7, 3.95, caption="估产详情：公式、参数、区间与可信度")
fit(s, "32-public-trace.jpg", 6.85, 1.68, 2.45, 4.5, caption="扫码公开追溯（免登录）")
fit(s, "43-mobile-dashboard.jpg", 9.55, 1.68, 2.45, 4.5, caption="手机端驾驶舱")
textbox(s, 0.86, 6.1, 5.9, 0.8,
        "估产：样本平均可见果数 × 目标树数 × 校正系数；区间用泊松近似，可信度分高/中/低。",
        size=9.5, color=GREY, line=1.35)

# ============================================================ 26 测试与指标
s = blank()
slide_title(s, "系统测试与模型指标", "143 条自动化测试全部通过；模型指标如实标注来源与边界")
rect(s, 0.86, 1.7, 5.4, 4.55, fill=LIGHT)
textbox(s, 1.08, 1.84, 4.9, 0.32, "自动化测试：143 passed / 13 个文件", size=12, bold=True, color=GREEN)
tests = [("test_weather", 36), ("test_analysis", 27), ("test_roles", 21),
         ("test_images", 10), ("test_deploy_scripts", 10), ("test_auth", 8),
         ("test_web", 7), ("test_portable", 6), ("其他 5 个文件", 18)]
for i, (name, v) in enumerate(tests):
    y = 2.3 + i * 0.42
    textbox(s, 1.08, y, 1.9, 0.28, name, size=8.5, color=INK)
    rect(s, 3.0, y + 0.05, 2.5 * v / 36, 0.2, fill=ORANGE, shape=MSO_SHAPE.RECTANGLE)
    textbox(s, 3.06 + 2.5 * v / 36, y, 0.5, 0.28, str(v), size=8.5, color=GREY)
rect(s, 6.55, 1.7, 6.1, 4.55, fill=LIGHT)
textbox(s, 6.78, 1.84, 5.6, 0.32, "模型指标（验证集，非陈皮柑独立测试）", size=12, bold=True, color=GREEN)
textbox(s, 6.78, 2.28, 5.6, 3.7,
        "Precision　　0.807\nRecall　　　 0.736\nmAP50　　　0.801\n\n"
        "训练数据：Oranges in the field（UNIPA）\n5025 张果园实拍，CC BY-NC 3.0\n\n"
        "边界：成熟度 = 颜色估算；大小 = 相对框面积；\n视频唯一数 = 近似跟踪",
        size=10.5, color=INK, line=1.5)
textbox(s, 0.86, 6.45, 11.9, 0.35,
        "四类异常均有降级路径：无模型 → 演示模式；天气超时 → 缓存；AI 超时 → 规则问答/摘要；错误 token → 404",
        size=9.5, color=GREY)

# ============================================================ 27 不足
s = blank()
slide_title(s, "不足与改进方向", "把边界讲清楚，比把数字吹大更有价值")
cols = [
    ("模型专用性", "权重是公开橙类果园数据训练，不是陈皮柑专用", "采集本地数据 → 独立训练/验证/测试集 → 成熟度做分类头"),
    ("真实数据验证", "没有完整季节试验，视频唯一数无逐果真值", "选一个果园一个批次做人工对照，建立 ground truth"),
    ("部署复测", "仅在开发机与少量环境验证", "干净 Windows + 弱网复测首次安装"),
    ("架构上限", "SQLite 适合单机与小团队", "多园区场景换服务端数据库、对象存储与任务队列"),
]
for i, (head, now, plan) in enumerate(cols):
    y = 1.72 + i * 1.24
    rect(s, 0.86, y, 11.9, 1.08, fill=LIGHT)
    textbox(s, 1.08, y + 0.3, 2.1, 0.45, head, size=12.5, bold=True, color=GREEN)
    textbox(s, 3.25, y + 0.16, 4.55, 0.8, "现状：" + now, size=10, color=GREY, line=1.3)
    textbox(s, 7.95, y + 0.16, 4.6, 0.8, "改进：" + plan, size=10, color=INK, line=1.3)

# ============================================================ 28 总结
s = blank()
rect(s, 0, 0, W, 7.5, fill=GREEN, shape=MSO_SHAPE.RECTANGLE)
textbox(s, 0.95, 0.9, 9.0, 0.6, "总结", size=32, bold=True, color=WHITE)
rect(s, 1.0, 1.66, 1.4, 0.05, fill=ORANGE, shape=MSO_SHAPE.RECTANGLE)
pts = [
    ("一条主线", "果园建档 → 巡检批次 → 影像 → 检测 → 复核 → 估产 → 采收 → 报表"),
    ("四个重点", "YOLO 检测 / 大模型分析 / 天气作业窗口 / 报表导出"),
    ("可验证", "143 条自动化测试、9475 个检测目标、报表数值与页面一致"),
    ("有边界", "模型能力、估算值、演示数据全部在系统中标注"),
]
for i, (k, v) in enumerate(pts):
    y = 2.1 + i * 1.05
    textbox(s, 0.98, y, 2.2, 0.45, k, size=15, bold=True, color=ORANGE)
    textbox(s, 3.3, y + 0.02, 9.0, 0.5, v, size=13, color=WHITE)
textbox(s, 0.95, 6.35, 10.0, 0.5, "谢谢各位老师，请批评指正", size=16, bold=True, color=PALE)
footer(s)

TMP = OUT.with_name(OUT.stem + "__tmp.pptx")
prs.save(str(TMP))
import os
import time

done = False
for _ in range(6):
    try:
        os.replace(str(TMP), str(OUT))
        done = True
        break
    except PermissionError:
        time.sleep(2)
print(("saved " if done else "LOCKED ") + str(OUT) + " slides " + str(len(prs.slides._sldIdLst)))
