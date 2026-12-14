# -*- coding: utf-8 -*-
"""重绘论文与答辩 PPT 用的结构图（统一配色，绿色/橙色系）。"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.patches as mp
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties

BASE = Path(__file__).resolve().parent.parent
OUT = BASE / "docs" / "images" / "v2"
OUT.mkdir(parents=True, exist_ok=True)

HEI = "C:/Windows/Fonts/simhei.ttf"
f_title = FontProperties(fname=HEI, size=14)
f_box = FontProperties(fname=HEI, size=11)
f_sub = FontProperties(fname=HEI, size=8.6)
f_tiny = FontProperties(fname=HEI, size=7.8)
f_layer = FontProperties(fname=HEI, size=12)

INK = "#1D1D1F"
GREEN = "#24452A"
ORANGE = "#E8851E"
SOFT = "#F6F7F3"
WARM = "#FDF3E7"
LEAF = "#EFF5EE"
LINE = "#C9D0C4"
GREY = "#6E6E73"


def canvas(w, h):
    fig, ax = plt.subplots(figsize=(w, h))
    ax.set_xlim(0, w)
    ax.set_ylim(0, h)
    ax.axis("off")
    return fig, ax


def box(ax, x, y, w, h, title, sub=None, fc=SOFT, ec=LINE, tc=INK, lw=1.2):
    ax.add_patch(mp.FancyBboxPatch((x, y), w, h,
                                   boxstyle="round,pad=0.015,rounding_size=0.08",
                                   facecolor=fc, edgecolor=ec, linewidth=lw, zorder=2))
    if sub:
        ax.text(x + w / 2, y + h * 0.66, title, ha="center", va="center",
                fontproperties=f_box, color=tc, zorder=3)
        ax.text(x + w / 2, y + h * 0.27, sub, ha="center", va="center",
                fontproperties=f_tiny, color=GREY, zorder=3)
    else:
        ax.text(x + w / 2, y + h / 2, title, ha="center", va="center",
                fontproperties=f_box, color=tc, zorder=3)


def arrow(ax, p1, p2, color=GREEN, lw=1.6, ls="-"):
    ax.annotate("", xy=p2, xytext=p1,
                arrowprops=dict(arrowstyle="-|>", color=color, lw=lw, linestyle=ls,
                                shrinkA=0, shrinkB=0, mutation_scale=12), zorder=1)


# ---------------------------------------------------------------- 架构图
def architecture():
    W, H = 10.4, 6.4
    fig, ax = canvas(W, H)
    layers = [
        ("表现层", "Jinja2 模板与卡片式界面　·　Chart.js 图表　·　原生 JavaScript 交互　·　移动端底部导航"),
        ("业务层", "15 个 Flask 蓝图　·　登录会话与角色校验　·　表单校验/分页/筛选　·　REST：/api/charts、/api/ai-brief"),
        ("服务层", "detector 检测　·　tracker 跟踪　·　weather 规则　·　yield_service 估产　·　brief/llm 问答　·　reports 报表"),
        ("数据层", "SQLite（11 张表，instance/orchard.db）　·　storage/originals 原图　·　storage/reports 报表归档"),
    ]
    y = 4.95
    for name, items in layers:
        ax.add_patch(mp.FancyBboxPatch((1.5, y), 8.6, 0.92,
                                       boxstyle="round,pad=0.015,rounding_size=0.08",
                                       facecolor=SOFT, edgecolor=LINE, linewidth=1.1))
        ax.add_patch(mp.FancyBboxPatch((0.3, y), 1.05, 0.92,
                                       boxstyle="round,pad=0.015,rounding_size=0.08",
                                       facecolor=GREEN, edgecolor=GREEN))
        ax.text(0.825, y + 0.46, name, ha="center", va="center",
                fontproperties=f_layer, color="white")
        ax.text(1.72, y + 0.46, items, ha="left", va="center",
                fontproperties=f_sub, color=INK)
        y -= 1.22
    ax.text(W / 2, 6.05, "系统分层架构", ha="center", fontproperties=f_title, color=INK)
    fig.savefig(OUT / "fig2-1-architecture.png", dpi=170, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("fig2-1")


# ---------------------------------------------------------------- 主流程
def main_flow():
    W, H = 11.2, 5.4
    fig, ax = canvas(W, H)
    w, h = 2.25, 0.74
    xs = [0.45, 3.1, 5.75, 8.4]
    upper = ["果园建档", "地块建档", "巡检计划/批次", "影像上传与校验"]
    lower = ["报表导出与归档", "产量估算与采收", "人工复核", "YOLO 目标检测"]
    for i, label in enumerate(upper):
        box(ax, xs[i], 3.55, w, h, label)
        if i:
            arrow(ax, (xs[i - 1] + w, 3.92), (xs[i], 3.92))
    arrow(ax, (9.52, 3.55), (9.52, 2.95))
    for i, label in enumerate(lower):
        box(ax, xs[i], 2.2, w, h, label)
    for i in range(3):
        arrow(ax, (xs[i] + w, 2.57), (xs[i + 1], 2.57))
    box(ax, 0.45, 0.6, 4.9, 0.95, "天气作业窗口 → 巡检排程建议",
        "Open-Meteo 预报 + 风险规则 → 宜/慎/停", fc=WARM, ec=ORANGE)
    box(ax, 5.85, 0.6, 4.8, 0.95, "批次公开追溯页 + 签名二维码",
        "HMAC 签名 · 免登录只读汇总", fc=LEAF, ec=GREEN)
    arrow(ax, (2.6, 1.55), (2.6, 2.2), color=ORANGE, ls="--", lw=1.2)
    arrow(ax, (8.9, 2.2), (8.9, 1.55), color=GREEN, ls="--", lw=1.2)
    ax.text(W / 2, 5.0, "业务主流程（以巡检批次为主线）", ha="center",
            fontproperties=f_title, color=INK)
    fig.savefig(OUT / "fig2-2-flow.png", dpi=170, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("fig2-2")


# ---------------------------------------------------------------- ER
def er():
    W, H = 11.4, 8.1
    fig, ax = canvas(W, H)
    ax.text(W / 2, 7.72, "数据库 ER 图（11 张表，简化）", ha="center",
            fontproperties=f_title, color=INK)
    T = [
        ("users", 0.35, 5.9, ["id", "username", "role"]),
        ("orchards", 3.0, 5.9, ["id", "name", "area_mu"]),
        ("plots", 5.65, 5.9, ["orchard_id", "name", "tree_count"]),
        ("inspection_plans", 8.3, 5.9, ["orchard_id", "plot_id", "status"]),
        ("images", 8.3, 4.25, ["plan_id", "stored_path", "sample_trees"]),
        ("recognition_runs", 5.65, 4.25, ["image_id", "mode", "total_count"]),
        ("detections", 3.0, 4.25, ["run_id", "class_name", "confidence"]),
        ("yield_estimates", 0.35, 4.25, ["plan_id", "level", "est_yield_kg"]),
        ("harvest_records", 0.35, 2.5, ["orchard_id", "year", "actual_yield_kg"]),
        ("reports", 3.35, 2.5, ["report_type", "fmt", "file_path"]),
        ("weather_cache", 6.35, 2.5, ["location_key", "payload", "fetched_at"]),
    ]
    w, h = 2.55, 1.25
    for name, x, y, fields in T:
        ax.add_patch(mp.FancyBboxPatch((x, y), w, h,
                                       boxstyle="round,pad=0.01,rounding_size=0.05",
                                       facecolor=SOFT, edgecolor=LINE, linewidth=1.1))
        ax.add_patch(mp.Rectangle((x, y + h - 0.32), w, 0.32, facecolor=GREEN, edgecolor=GREEN))
        ax.text(x + w / 2, y + h - 0.16, name, ha="center", va="center",
                fontproperties=f_sub, color="white")
        ax.text(x + 0.14, y + h - 0.45, "\n".join(fields), ha="left", va="top",
                fontproperties=f_tiny, color=INK, linespacing=1.6)
    links = [
        ((9.57, 5.9), (9.57, 5.5)),   # plans -> images
        ((8.3, 4.85), (8.2, 4.85)),   # images -> runs
        ((5.65, 4.85), (5.5, 4.85)),  # runs -> detections
        ((1.62, 4.25), (1.62, 3.75)), # 估产 -> 采收对比
    ]
    for p1, p2 in links:
        arrow(ax, p1, p2, color="#94A394", lw=1.0)
    ax.text(W / 2, 1.25,
            "外键关系：orchards → plots → inspection_plans → images → recognition_runs → detections；\n"
            "inspection_plans → yield_estimates；orchards → harvest_records。",
            ha="center", va="center", fontproperties=f_tiny, color=GREY, linespacing=1.6)
    ax.text(W / 2, 0.72,
            "recognition_runs 保留模型原始结果，reviewed_count 保存人工复核值；\n"
            "yield_estimates 保存公式与输入参数，保证数值可回溯。",
            ha="center", va="center", fontproperties=f_tiny, color=GREY, linespacing=1.6)
    fig.savefig(OUT / "fig2-3-er.png", dpi=170, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("fig2-3")


# ---------------------------------------------------------------- 竖向流程
def flow_figure(name, title, steps, side=None, note=None):
    n = len(steps)
    bh, gap = 0.66, 0.42
    top = 0.95 + (n - 1) * (bh + gap) + bh
    H = top + 0.75 + (0.55 if note else 0.15)
    W = 9.0 if side else 6.4
    fig, ax = canvas(W, H)
    ax.text(W / 2, H - 0.42, title, ha="center", fontproperties=f_title, color=INK)
    bw = 3.7
    cx = 1.6 if side else (W - bw) / 2
    y = top - bh
    for i, step in enumerate(steps):
        label, sub = step if isinstance(step, tuple) else (step, None)
        fc, ec = SOFT, LINE
        if sub and any(k in sub for k in ("失败", "回退", "降级", "不可用")):
            fc, ec = WARM, ORANGE
        box(ax, cx, y, bw, bh, label, sub, fc=fc, ec=ec)
        if i < n - 1:
            arrow(ax, (cx + bw / 2, y), (cx + bw / 2, y - gap))
        if side and i < len(side):
            ax.text(cx + bw + 0.28, y + bh / 2, side[i], ha="left", va="center",
                    fontproperties=f_tiny, color=GREY)
        y -= (bh + gap)
    if note:
        ax.text(W / 2, 0.34, note, ha="center", fontproperties=f_tiny, color=GREY)
    fig.savefig(OUT / name, dpi=170, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(name)


def detect_flow():
    flow_figure(
        "fig3-1-detect-flow.png", "YOLOv8 检测流程",
        [("读取配置与模型状态", "MODEL_PATH / CONF / IMGSZ / DEVICE"),
         ("进程内单例加载权重", "按文件 mtime 命中缓存，避免重复加载"),
         ("图像预处理与推理", "model.predict(conf, iou, imgsz, device)"),
         ("解析检测框", "类别 / 置信度 / xyxy 坐标"),
         ("相对大小与成熟度", "框面积占比 + 框内 HSV 颜色"),
         ("绘制结果图并落盘", "storage/results/YYYYMM/xxx.jpg"),
         ("写入识别批次与检测框", "recognition_runs + detections"),
         ("人工复核", "reviewed_count 单独保存，不覆盖原始值")],
        side=["每次请求前检查", "首次加载约 1-3 秒", "GPU/CPU 自动选择",
              "支持批量与逐帧", "非模型分类，页面标注", "原图与结果图分开存",
              "失败也记录原因", "统计时使用有效值"],
        note="边界：模型为橙类果园数据训练，成熟度与大小均为估算值")


def ai_flow():
    flow_figure(
        "fig4-1-ai-flow.png", "AI 智能分析流程",
        [("用户自然语言提问", "聊天框 / 首页简报 / 报表按钮"),
         ("意图识别（模型输出 JSON）", "PLANNER_PROMPT · 11 类意图"),
         ("后端执行数据库查询", "SQLAlchemy 按意图与时间范围取数"),
         ("生成结构化事实", "数量 / 名称 / 日期 / 区间"),
         ("模型组织语言", "SYSTEM_PROMPT 限制不得编造"),
         ("返回回答 + 依据", "意图标签 · 数据库依据可展开"),
         ("失败降级", "模型不可用 → 规则问答 / 规则摘要")],
        side=["最多 500 字", "temperature=0, fmt=json", "真实 SQL，不经模型",
              "只输出事实行", "纯文本、无 Markdown", "可复制、可追问", "页面提示原因"],
        note="原则：模型只做“意图理解 + 语言组织”，业务数字全部来自数据库")


def weather_flow():
    flow_figure(
        "fig5-1-weather-flow.png", "天气作业窗口流程",
        [("确定果园定位", "经纬度 / 默认位置（新会）"),
         ("读取天气缓存", "weather_cache 按经纬度键"),
         ("缓存过期则请求接口", "Open-Meteo 7 天预报（超时 8 秒）"),
         ("接口失败回退旧缓存", "页面标注“缓存可能已过期”"),
         ("解析逐日要素", "降水 / 概率 / 风速 / 温度 / 湿度"),
         ("规则评估风险等级", "IMPACT_RULES → 低 / 中 / 高"),
         ("生成宜 / 慎 / 停窗口", "含优先动作与触发原因"),
         ("巡检排程建议", "首个宜作业日 + 一键改期"),
         ("AI 解释（可选）", "只解释，不改变日期与结论")],
        side=["默认 22.4585,113.0325", "30 分钟内直接复用", "免费、无需密钥",
              "不使用模拟数据", "WMO 天气代码转中文", "阈值集中配置、可测试",
              "每天 3 条任务", "仅未来 7 天计划", "≤120 字"],
        note="边界：规则型建议，不宣称最优排程；物候阶段按月份估算")


def report_flow():
    flow_figure(
        "fig6-1-report-flow.png", "报表生成流程",
        [("选择报表类型与范围", "巡检 / 分级 / 估产 · 果园 / 批次 / 日期"),
         ("按范围查询最新识别结果", "每张影像取最新一次成功识别"),
         ("汇总指标与章节", "计划执行 / 识别汇总 / 异常 / 明细"),
         ("标注演示与风险", "演示模式、异常点位显式写入"),
         ("Excel 导出", "深绿标题带 + 隔行底色 + 冻结窗格"),
         ("PDF 导出", "封面 + KPI + 中文字体注册"),
         ("归档并记录", "reports 表保存路径、参数、时间"),
         ("AI 摘要（可选）", "只读事实，不新增数字")],
        side=["参数可回溯", "避免重复累计", "章节结构统一", "不只写成功数据",
              "12 列以内自动适配", "避免中文乱码", "可重复下载", "120-220 字"],
        note="报表数值与页面一致；导出文件落盘到 storage/reports/YYYYMM")


if __name__ == "__main__":
    architecture()
    main_flow()
    er()
    detect_flow()
    ai_flow()
    weather_flow()
    report_flow()
