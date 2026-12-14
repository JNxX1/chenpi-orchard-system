# =============================================================================
# services/reports.py —— 报表生成（Excel + PDF）
#
# 分两层，互不干扰：
#   ① 内容层：build() 查库，产出纯 dict {title, meta, sections:[{header, rows}]}，
#      三种报表各有一个 builder（巡检 / 分级 / 估产）
#   ② 输出层：to_excel() 用 openpyxl 填格子；to_pdf() 用 reportlab 排版
# 所以加一种输出格式（比如 Word），只要再写一个函数，内容层不用动。
#
# 中文 PDF 的关键：_register_font() 注册 Windows 系统字体，否则全是方框。
# 所有数值来自数据库；含演示数据时在 warnings 里显式标注。
# =============================================================================
import re
import uuid
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (CondPageBreak, HRFlowable, PageBreak, Paragraph,
                                SimpleDocTemplate, Spacer, Table, TableStyle)

from ..extensions import db
from ..models import ImageRecord, InspectionPlan, Orchard, YieldEstimate
from . import stats
from .storage import resolve

# 报表类型 → 中文标题
REPORT_TYPES = {"inspection": "巡检报告", "grading": "果实分级统计报表", "yield": "估产报告"}
PDF_FONT = "CNFont"            # PDF 标题字体（黑体）
PDF_BODY = "CNSong"            # PDF 正文字体（宋体，缺省回退黑体）
# 中文字体候选：找不到任何一个就报错，绝不用默认字体生成满屏方框
_FONT_FILES = ["C:/Windows/Fonts/simhei.ttf", "C:/Windows/Fonts/simsun.ttc",
               "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc"]


class ReportError(ValueError):
    """报表参数错误（类型不存在、果园/批次不存在、没有字体等），路由捕获后 flash。"""
    pass


# 单元格/PDF 用的统一格式化：None→“—”，时间格式化，浮点去掉多余 0
def _f(v, digits=2):
    if v is None:
        return "—"
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(v, float) and not v.is_integer():
        return f"{v:.{digits}f}"
    return str(int(v)) if isinstance(v, float) else str(v)


# ---------------- 报表内容构建（与输出格式无关） ----------------

# 内容层入口：只产数据（标题、meta、各章节的 header/rows），不关心 Excel 还是 PDF
def build(report_type, orchard_id=None, plan_id=None, date_from=None, date_to=None):
    """返回 {title, meta: [(k,v)], sections: [{title, header, rows, note}], warnings: []}。"""
    if report_type not in REPORT_TYPES:
        raise ReportError("报表类型无效")
    orchard = db.session.get(Orchard, orchard_id) if orchard_id else None
    plan = db.session.get(InspectionPlan, plan_id) if plan_id else None
    if orchard_id and not orchard:
        raise ReportError("果园不存在")
    if plan_id and not plan:
        raise ReportError("巡检计划不存在")
    scope = plan.name if plan else (orchard.name if orchard else "全部果园")
    rep = {"title": f"{REPORT_TYPES[report_type]}——{scope}",
           "meta": [("统计范围", scope), ("生成时间", datetime.now().strftime("%Y-%m-%d %H:%M"))],
           "sections": [], "warnings": []}
    if date_from or date_to:
        rep["meta"].append(("识别时间区间", f"{date_from or '不限'} 至 {date_to or '不限'}"))
    rows = stats.latest_runs_query(orchard_id=orchard_id, plan_id=plan_id,
                                   date_from=date_from, date_to=date_to).all()
    summary = stats.summarize(rows)
    if summary["demo_images"]:
        rep["warnings"].append(f"其中 {summary['demo_images']} 张图片的识别结果来自 OpenCV 演示模式"
                               "（非深度学习模型），数值仅用于流程演示。")
    BUILDERS[report_type](rep, orchard_id, plan, rows, summary)
    return rep


# 三种报表的章节构建器：都往 rep["sections"] 里 append 章节
class _Builders:
    @staticmethod
    def inspection(rep, orchard_id, plan, rows, summary):
        """巡检报告：计划执行情况、识别汇总、异常点位、影像明细。"""
        q = InspectionPlan.query
        if plan:
            q = q.filter_by(id=plan.id)
        elif orchard_id:
            q = q.filter_by(orchard_id=orchard_id)
        plans = q.order_by(InspectionPlan.planned_date).all()
        prow = []
        for p in plans:
            pg = p.progress()
            prow.append([p.name, p.orchard.name, p.plot.label if p.plot else "全园",
                         _f(p.planned_date), p.owner or "—", p.method, p.status,
                         pg["total"], pg["recognized"], f"{pg['percent']}%"])
        rep["sections"].append({"title": "一、巡检计划执行情况",
                                "header": ["计划", "果园", "地块", "计划日期", "负责人", "方式",
                                           "状态", "影像数", "已识别", "进度"], "rows": prow})
        rep["sections"].append({"title": "二、识别结果汇总", "header": ["指标", "数值"], "rows": [
            ["已识别影像数", summary["images"]], ["模型检测目标总数", summary["model_total"]],
            ["人工复核后目标总数", summary["effective_total"]],
            ["经人工复核影像数", summary["reviewed_images"]]]})
        ab = ImageRecord.query.join(InspectionPlan).filter(ImageRecord.is_abnormal.is_(True))
        if plan:
            ab = ab.filter(InspectionPlan.id == plan.id)
        elif orchard_id:
            ab = ab.filter(InspectionPlan.orchard_id == orchard_id)
        rep["sections"].append({"title": "三、异常点位标记", "header": ["影像", "所属计划", "备注"],
                                "rows": [[i.original_name, i.plan.name, i.remark or ""] for i in ab.all()],
                                "note": "无异常标记影像"})
        detail = [[img.original_name, p.name, run.mode_label, run.total_count,
                   _f(run.reviewed_count), _f(run.created_at)] for run, img, p in rows]
        rep["sections"].append({"title": "四、影像识别明细",
                                "header": ["影像", "计划", "识别方式", "模型数", "复核数", "识别时间"],
                                "rows": detail})

    @staticmethod
    def grading(rep, orchard_id, plan, rows, summary):
        """果实分级统计：按类别、相对大小、颜色估算成熟度、批次交叉统计。"""
        total = sum(summary["class_counts"].values())
        rep["sections"].append({"title": "一、按模型类别统计（模型原始结果）",
                                "header": ["类别", "数量", "占比"],
                                "rows": [[k, v, f"{v * 100 / total:.1f}%"]
                                         for k, v in summary["class_counts"].items()],
                                "note": "暂无识别数据"})
        st = sum(summary["size_counts"].values())
        rep["sections"].append({"title": "二、相对大小等级统计", "header": ["等级", "数量", "占比"],
                                "rows": [[k, v, f"{v * 100 / st:.1f}%"]
                                         for k, v in summary["size_counts"].items()],
                                "note": "暂无识别数据"})
        rep["warnings"].append("大小等级按检测框像素面积占整幅图像的比例划分，属于相对大小，"
                               "不代表真实果径。")
        mt = sum(summary.get("maturity_counts", {}).values())
        rep["sections"].append({"title": "三、成熟度分布（颜色估算）",
                                "header": ["成熟度", "数量", "占比"],
                                "rows": [[k, v, f"{v * 100 / mt:.1f}%"]
                                         for k, v in summary.get("maturity_counts", {}).items()],
                                "note": "暂无识别数据"})
        rep["warnings"].append("成熟度按检测框内橙黄色/绿色像素比例估算（青/转色/成熟），"
                               "属于颜色判断，不是模型分类结果，仅供现场参考。")
        per_plan = {}
        for run, _img, p in rows:
            d = per_plan.setdefault(p.name, {})
            for k, v in (run.class_counts or {}).items():
                d[k] = d.get(k, 0) + v
        classes = list(summary["class_counts"])
        rep["sections"].append({"title": "四、按巡检批次分类统计", "header": ["批次"] + classes + ["合计"],
                                "rows": [[n] + [d.get(c, 0) for c in classes] + [sum(d.values())]
                                         for n, d in per_plan.items()], "note": "暂无识别数据"})

# 估产报告：因为要带公式和偏差对比，单独写一个函数而不是放进 _Builders
def _yield_builder(rep, orchard_id, plan, rows, summary):
    q = YieldEstimate.query
    if plan:
        q = q.filter_by(plan_id=plan.id)
    elif orchard_id:
        q = q.filter_by(orchard_id=orchard_id)
    items = q.order_by(YieldEstimate.id).all()
    rep["warnings"] = [w for w in rep["warnings"] if "演示模式" not in w]
    if any(y.is_demo for y in items):
        rep["warnings"].append("标记“演示”的估产记录基于演示数据或演示模式识别结果，仅供流程演示。")
    rep["sections"].append({"title": "一、估产记录", "header": [
        "编号", "层级", "果园", "地块", "批次", "样本果数", "样本树数", "株均可见果",
        "目标树数", "校正系数", "单果重(g)", "预计果数", "预计产量(kg)", "演示"], "rows": [
        [y.id, y.level, y.orchard.name, y.plot.label if y.plot else "—", y.plan.name if y.plan else "—",
         y.sample_fruit_count, y.sample_tree_count, _f(y.avg_fruit_per_tree), y.target_tree_count,
         _f(y.correction_factor), _f(y.avg_fruit_weight_g), _f(y.est_fruit_count, 0),
         _f(y.est_yield_kg), "是" if y.is_demo else ""] for y in items], "note": "暂无估产记录"})
    breakdown = {}
    for y in items:
        for k, v in (y.class_breakdown or {}).items():
            breakdown.setdefault(y.id, []).append(f"{k}:{v:.0f}")
    rep["sections"].append({"title": "二、分级产量拆分（按识别类别比例）", "header": ["估产编号", "各类别预计果数"],
                            "rows": [[k, "，".join(v)] for k, v in breakdown.items()],
                            "note": "无类别拆分数据"})
    from .yield_service import FORMULA
    rep["sections"].append({"title": "三、估产公式", "header": ["说明"], "rows": [[FORMULA]]})
    compare = stats.harvest_compare()
    rep["sections"].append({
        "title": "四、估产与实际采收对比（全部果园）",
        "header": ["年份", "全园估产(kg)", "实际采收(kg)", "估产偏差"],
        "rows": [[r["year"], _f(r["estimate"]), _f(r["actual"]),
                  "—" if r["diff"] is None else f"{r['diff']:+.1f}%"] for r in compare],
        "note": "暂无实际采收记录，可在「采收记录」登记后重新导出"})


# 报表类型 → 构建函数（build() 用它分发）
BUILDERS = {"inspection": _Builders.inspection, "grading": _Builders.grading, "yield": _yield_builder}


# ---------------- 输出 ----------------

INK = colors.HexColor("#1D1D1F")
MUTED = colors.HexColor("#6E6E73")
GREEN = colors.HexColor("#24452A")
ORANGE = colors.HexColor("#E8851E")
LINE = colors.HexColor("#D9D9D2")
ZEBRA = colors.HexColor("#FAFAF7")
SOFT = colors.HexColor("#F5F6F2")
DANGER_BG = colors.HexColor("#FDEEF0")
DANGER_FG = colors.HexColor("#8F241D")


# 生成文件路径：reports/年月/类型_时间_随机6位.xlsx|pdf，保证永不重名
def _out_path(report_type, fmt):
    rel = f"reports/{datetime.now():%Y%m}/{report_type}_{datetime.now():%Y%m%d_%H%M%S}_{uuid.uuid4().hex[:6]}.{fmt}"
    full = resolve(rel)
    full.parent.mkdir(parents=True, exist_ok=True)
    return rel, full


# 判断一个值是不是数字（含千分位/百分号），用来决定 Excel 里右对齐还是居中
def _numeric(value):
    s = str(value).strip()
    return bool(re.fullmatch(r"-?[\d,]+(\.\d+)?%?", s)) if s else False


# ---------------- Excel ----------------
# Excel 输出：填格子 + 设样式（标题条、meta、说明、章节表头、斑马纹、冻结窗格、打印设置）
def to_excel(rep, report_type):
    rel, full = _out_path(report_type, "xlsx")
    wb = Workbook()
    ws = wb.active
    ws.title = "报表"
    ws.sheet_view.showGridLines = False
    ws.sheet_view.zoomScale = 90

    thin = Side(style="thin", color="D9D9D2")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    head_fill = PatternFill("solid", fgColor="24452A")
    section_fill = PatternFill("solid", fgColor="E8851E")
    zebra_fill = PatternFill("solid", fgColor="FAFAF7")
    meta_fill = PatternFill("solid", fgColor="F5F6F2")
    warn_fill = PatternFill("solid", fgColor="FFF4E5")
    title_fill = PatternFill("solid", fgColor="1D1D1F")

    ncols = max([len(s["header"]) for s in rep["sections"]] or [1])
    ncols = max(4, ncols)
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=ncols)
    title_cell = ws.cell(1, 1, rep["title"])
    title_cell.font = Font(bold=True, size=18, color="FFFFFF")
    title_cell.fill = title_fill
    title_cell.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 38

    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=ncols)
    sub = ws.cell(2, 1, "陈皮柑果园智慧管理系统 · 自动生成报表 · 数据来自系统数据库")
    sub.font = Font(size=9.5, color="6E6E73")
    sub.fill = meta_fill
    sub.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[2].height = 22

    row = 4
    for k, v in rep["meta"]:
        label = ws.cell(row, 1, k)
        label.font = Font(bold=True, size=10, color="6E6E73")
        label.fill = meta_fill
        ws.merge_cells(start_row=row, start_column=2, end_row=row, end_column=ncols)
        val = ws.cell(row, 2, v)
        val.font = Font(size=10, color="1D1D1F")
        val.alignment = Alignment(horizontal="left", vertical="center")
        row += 1

    for w in rep["warnings"]:
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=ncols)
        c = ws.cell(row, 1, "重要说明：" + w)
        c.font = Font(size=9.5, color="8F241D")
        c.fill = warn_fill
        c.alignment = Alignment(wrap_text=True, vertical="center")
        ws.row_dimensions[row].height = 34
        row += 1

    for sec in rep["sections"]:
        row += 1
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=ncols)
        cell = ws.cell(row, 1, sec["title"])
        cell.font = Font(bold=True, size=11.5, color="FFFFFF")
        cell.fill = section_fill
        cell.alignment = Alignment(horizontal="left", vertical="center")
        ws.row_dimensions[row].height = 26
        row += 1

        for j, h in enumerate(sec["header"], 1):
            c = ws.cell(row, j, h)
            c.font = Font(bold=True, size=10, color="FFFFFF")
            c.fill = head_fill
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            c.border = border
        ws.row_dimensions[row].height = 27
        row += 1

        if not sec["rows"]:
            ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=ncols)
            ws.cell(row, 1, sec.get("note", "无数据")).font = Font(color="6E6E73", italic=True)
            row += 1
            continue

        for idx, r in enumerate(sec["rows"]):
            for j, v in enumerate(r, 1):
                c = ws.cell(row, j, v)
                c.font = Font(size=10, color="1D1D1F")
                c.border = border
                numeric = _numeric(v)
                c.alignment = Alignment(horizontal="right" if numeric else "center",
                                        vertical="center", wrap_text=True)
                if idx % 2 == 1:
                    c.fill = zebra_fill
            ws.row_dimensions[row].height = 22
            row += 1

    for j in range(1, ncols + 1):
        longest = 0
        for row_cells in ws.iter_rows(min_col=j, max_col=j):
            for c in row_cells:
                if c.value is not None:
                    longest = max(longest, len(str(c.value)))
        ws.column_dimensions[get_column_letter(j)].width = min(38, max(12, longest * 1.25 + 2))

    ws.freeze_panes = "A4"
    ws.print_options.horizontalCentered = True
    ws.page_setup.paperSize = 9
    ws.page_setup.orientation = "landscape" if ncols >= 9 else "portrait"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.oddHeader.center.text = "陈皮柑果园智慧管理系统"
    ws.oddHeader.center.size = 9
    ws.oddHeader.center.color = "6E6E73"
    ws.oddFooter.left.text = "自动生成 · 数据以系统数据库为准"
    ws.oddFooter.left.size = 8
    ws.oddFooter.right.text = "第 &P 页 / &N 页"
    ws.oddFooter.right.size = 8
    ws.sheet_properties.tabColor = "E8851E"
    wb.save(full)
    return rel


# ---------------- PDF ----------------
# 注册中文字体：标题用黑体，正文优先宋体；都找不到就报 ReportError（宁可不生成也不出方框）
def _register_font():
    if PDF_BODY in pdfmetrics.getRegisteredFontNames():
        return
    head = next((f for f in _FONT_FILES if Path(f).exists()), None)
    if not head:
        raise ReportError("未找到可用的中文字体（需要 simhei.ttf 或 simsun.ttc）")
    pdfmetrics.registerFont(TTFont(PDF_FONT, head))
    song = "C:/Windows/Fonts/simsun.ttc"
    if Path(song).exists():
        try:
            pdfmetrics.registerFont(TTFont(PDF_BODY, song, subfontIndex=0))
            return
        except Exception:
            pass
    pdfmetrics.registerFont(TTFont(PDF_BODY, head))


# PDF 段落样式：标题/副标题/章节条/正文/注释/警告，字号与行距统一在这里
def _styles():
    base = dict(fontName=PDF_BODY)
    return {
        "title": ParagraphStyle("title", fontName=PDF_FONT, fontSize=19, textColor=INK,
                                leading=25, alignment=TA_LEFT, spaceBefore=0, spaceAfter=2),
        "subtitle": ParagraphStyle("subtitle", fontName=PDF_BODY, fontSize=9.5, textColor=MUTED,
                                   leading=15, alignment=TA_LEFT),
        "h2": ParagraphStyle("h2", fontName=PDF_FONT, fontSize=12, textColor=colors.white,
                             leading=17, backColor=GREEN, borderPadding=(5, 8, 5, 8),
                             spaceBefore=9, spaceAfter=7),
        "body": ParagraphStyle("body", parent=ParagraphStyle("b", **base), fontSize=10.5,
                               leading=16, textColor=INK),
        "note": ParagraphStyle("note", parent=ParagraphStyle("n", **base), fontSize=9,
                               leading=14, textColor=MUTED, spaceBefore=4),
        "warn": ParagraphStyle("warn", parent=ParagraphStyle("w", **base), fontSize=9.5,
                               leading=15, textColor=DANGER_FG),
    }


# 每页页眉页脚：页眉（从第二页起）写系统名 + 横线；页脚写单位信息与“第 N 页”
def _draw_page(cv, doc, with_header):
    cv.saveState()
    if with_header:
        cv.setFillColor(MUTED)
        cv.setFont(PDF_FONT, 8)
        cv.drawString(18 * mm, doc.pagesize[1] - 12 * mm, "陈皮柑果园智慧管理系统 · 自动生成报表")
        cv.setStrokeColor(LINE)
        cv.setLineWidth(0.6)
        cv.line(18 * mm, doc.pagesize[1] - 14 * mm, doc.pagesize[0] - 18 * mm, doc.pagesize[1] - 14 * mm)
    cv.setStrokeColor(LINE)
    cv.setLineWidth(0.6)
    cv.line(18 * mm, 15 * mm, doc.pagesize[0] - 18 * mm, 15 * mm)
    cv.setFillColor(MUTED)
    cv.setFont(PDF_BODY, 8)
    cv.drawString(18 * mm, 9.5 * mm, "广东交通职业技术学院 · 人工智能技术应用专业 · 毕业设计")
    cv.drawRightString(doc.pagesize[0] - 18 * mm, 9.5 * mm, f"第 {doc.page} 页")
    cv.restoreState()


# 自动算列宽：看表头和内容长度给每列一个权重，再按总宽度按比例分配（6~26 之间钳制）
def _col_widths(header, rows, width):
    n = len(header)
    weights = []
    for i in range(n):
        vals = [str(r[i]) for r in rows[:25] if i < len(r)]
        longest = max((len(v) for v in vals), default=6)
        header_w = len(str(header[i])) * 1.25
        weights.append(max(6, min(26, max(header_w, longest * 0.95))))
    total = sum(weights) or 1
    return [width * w / total for w in weights]


# 把一章数据变成 reportlab 表格：列多自动缩小字号、表头深绿、隔行浅底、跨页重复表头
def _table(sec, width, styles):
    ncols = len(sec["header"])
    small = ncols >= 9
    fs = 8.8 if small else 10
    cell = ParagraphStyle("c", fontName=PDF_BODY, fontSize=fs, leading=fs + 3.2,
                          textColor=INK, alignment=TA_CENTER)
    head = ParagraphStyle("h", fontName=PDF_FONT, fontSize=fs + 0.2, leading=fs + 3.6,
                          textColor=colors.white, alignment=TA_CENTER)
    data = [[Paragraph(_esc(h), head) for h in sec["header"]]]
    for r in sec["rows"]:
        data.append([Paragraph(_esc(c), cell) for c in r])
    table = Table(data, colWidths=_col_widths(sec["header"], sec["rows"], width), repeatRows=1)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), GREEN),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("GRID", (0, 0), (-1, -1), 0.35, LINE),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, GREEN),
    ]
    for i in range(1, len(data)):
        if i % 2 == 0:
            style.append(("BACKGROUND", (0, i), (-1, i), ZEBRA))
    table.setStyle(TableStyle(style))
    return table


# PDF 输出：封面页（标题+KPI）→ 正文各章节 → doc.build() 真正排版落盘
def to_pdf(rep, report_type):
    _register_font()
    styles = _styles()
    maxcols = max([len(s["header"]) for s in rep["sections"]] or [1])
    pagesize = landscape(A4) if maxcols >= 10 else A4
    rel, full = _out_path(report_type, "pdf")
    doc = SimpleDocTemplate(str(full), pagesize=pagesize,
                            leftMargin=16 * mm, rightMargin=16 * mm,
                            topMargin=16 * mm, bottomMargin=18 * mm,
                            title=rep["title"], author="陈皮柑果园智慧管理系统",
                            subject=rep["title"])
    width = pagesize[0] - 32 * mm

    cover_kicker = ParagraphStyle("ck", fontName=PDF_BODY, fontSize=9, leading=14,
                                  textColor=ORANGE, spaceAfter=7)
    cover_title = ParagraphStyle("ct", fontName=PDF_FONT, fontSize=25, leading=34,
                                 textColor=INK, spaceAfter=8)
    cover_meta = ParagraphStyle("cm", fontName=PDF_BODY, fontSize=10.5, leading=17,
                                textColor=MUTED)
    cover_note = ParagraphStyle("cn", fontName=PDF_BODY, fontSize=8.5, leading=13,
                                textColor=MUTED)
    kpi_num = ParagraphStyle("kn", fontName=PDF_FONT, fontSize=18, leading=22,
                             textColor=GREEN)
    kpi_label = ParagraphStyle("kl", fontName=PDF_BODY, fontSize=8.5, leading=12,
                               textColor=MUTED, alignment=TA_CENTER)
    kpi_num_center = ParagraphStyle("knc", parent=kpi_num, alignment=TA_CENTER)

    meta_parts = [f"{k}：{v}" for k, v in rep["meta"]
                  if not (k == "统计范围" and v in rep["title"])]
    sections = rep["sections"]
    total_rows = sum(len(s.get("rows") or []) for s in sections)

    kpi = Table([
        [Paragraph(str(len(sections)), kpi_num_center),
         Paragraph(str(total_rows), kpi_num_center),
         Paragraph("自动", kpi_num_center)],
        [Paragraph("数据章节", kpi_label), Paragraph("明细行", kpi_label),
         Paragraph("生成方式", kpi_label)],
    ], colWidths=[width / 3] * 3)
    kpi.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), SOFT),
        ("BOX", (0, 0), (-1, -1), 0.4, LINE),
        ("INNERGRID", (0, 0), (-1, -1), 0.3, LINE),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))

    story = [
        Spacer(1, 9 * mm),
        Paragraph("CHENPI ORCHARD  /  SMART FARM REPORT", cover_kicker),
        Paragraph(_esc(rep["title"]), cover_title),
        HRFlowable(width="100%", thickness=2, color=ORANGE, spaceBefore=0, spaceAfter=7),
        Paragraph(_esc("　·　".join(meta_parts)), cover_meta),
        Spacer(1, 8 * mm),
        kpi,
        Spacer(1, 8 * mm),
        Paragraph("本报告由陈皮柑果园智慧管理系统自动生成；所有数值来自数据库，"
                  "风险提示与演示标记见正文说明。", cover_note),
        PageBreak(),
        Paragraph(_esc(rep["title"]), styles["title"]),
        Paragraph(_esc("　·　".join(meta_parts)), styles["subtitle"]),
        Spacer(1, 2 * mm),
        HRFlowable(width="100%", thickness=1.2, color=ORANGE,
                   spaceBefore=0, spaceAfter=5 * mm),
    ]

    if rep["warnings"]:
        warn_cells = [[Paragraph("重要说明", ParagraphStyle(
            "wt", fontName=PDF_FONT, fontSize=9, leading=14, textColor=DANGER_FG))]]
        for w in rep["warnings"]:
            warn_cells.append([Paragraph(_esc(w), styles["warn"])])
        wt = Table(warn_cells, colWidths=[width])
        wt.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), DANGER_BG),
            ("LINEBEFORE", (0, 0), (0, -1), 3, colors.HexColor("#C0392B")),
            ("BOX", (0, 0), (-1, -1), 0.3, colors.HexColor("#F2C4C9")),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story += [wt, Spacer(1, 4 * mm)]

    for sec in sections:
        story.append(CondPageBreak(34 * mm))
        story.append(Paragraph(_esc(sec["title"]), styles["h2"]))
        if sec["rows"]:
            story.append(_table(sec, width, styles))
        else:
            story.append(Paragraph(_esc(sec.get("note", "暂无数据")), styles["note"]))
        story.append(Spacer(1, 3 * mm))

    doc.build(story, onFirstPage=lambda c, d: _draw_page(c, d, False),
              onLaterPages=lambda c, d: _draw_page(c, d, True))
    return rel


# reportlab 的 Paragraph 会把 & < > 当标签，所以内容必须先转义
def _esc(v):
    return str(v).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")