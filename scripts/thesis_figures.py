"""论文配图：训练曲线、系统架构图、ER 图、业务流程图。"""
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.font_manager import FontProperties

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

OUT = BASE / "docs" / "images" / "thesis"
OUT.mkdir(parents=True, exist_ok=True)

# 中文字体
font = FontProperties(fname="C:/Windows/Fonts/simhei.ttf", size=10)
plt.rcParams['axes.unicode_minus'] = False


def training_curves():
    """从 runs/orange_orchard/results.csv 绘制训练曲线。"""
    import pandas as pd
    csv = BASE / "runs" / "orange_orchard" / "results.csv"
    df = pd.read_csv(csv).fillna(0)
    epochs = df["epoch"].values

    fig, axes = plt.subplots(2, 2, figsize=(10, 8))
    fig.suptitle("YOLOv8n 训练曲线（UNIPA Oranges 2000/400）", fontproperties=font, fontsize=14)

    # 损失
    ax = axes[0, 0]
    ax.plot(epochs, df["train/box_loss"], label="train box", linewidth=1.5)
    ax.plot(epochs, df["val/box_loss"], label="val box", linewidth=1.5)
    ax.set_xlabel("Epoch", fontproperties=font)
    ax.set_ylabel("Box Loss", fontproperties=font)
    ax.legend(prop=font)
    ax.grid(alpha=0.3)

    ax = axes[0, 1]
    ax.plot(epochs, df["train/cls_loss"], label="train cls", linewidth=1.5)
    ax.plot(epochs, df["val/cls_loss"], label="val cls", linewidth=1.5)
    ax.set_xlabel("Epoch", fontproperties=font)
    ax.set_ylabel("Cls Loss", fontproperties=font)
    ax.legend(prop=font)
    ax.grid(alpha=0.3)

    # 指标
    ax = axes[1, 0]
    ax.plot(epochs, df["metrics/precision(B)"], label="Precision", linewidth=1.5, color="C2")
    ax.plot(epochs, df["metrics/recall(B)"], label="Recall", linewidth=1.5, color="C3")
    ax.set_xlabel("Epoch", fontproperties=font)
    ax.set_ylabel("Precision / Recall", fontproperties=font)
    ax.legend(prop=font)
    ax.grid(alpha=0.3)

    ax = axes[1, 1]
    ax.plot(epochs, df["metrics/mAP50(B)"], label="mAP@50", linewidth=1.5, color="C4")
    ax.plot(epochs, df["metrics/mAP50-95(B)"], label="mAP@50-95", linewidth=1.5, color="C5")
    ax.set_xlabel("Epoch", fontproperties=font)
    ax.set_ylabel("mAP", fontproperties=font)
    ax.legend(prop=font)
    ax.grid(alpha=0.3)

    plt.tight_layout()
    plt.savefig(OUT / "fig-training-curves.png", dpi=150, bbox_inches="tight")
    plt.close()
    print("OK fig-training-curves.png")


def architecture():
    """系统分层架构图。"""
    fig, ax = plt.subplots(figsize=(10, 7))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 10)
    ax.axis("off")

    layers = [
        (8.5, "表现层", ["Jinja2 模板", "Chart.js", "原生 JavaScript", "移动端适配"], "lightblue"),
        (6.8, "业务层", ["15 个 Flask 蓝图", "登录/权限/表单校验", "果园/地块/巡检/影像/估产/采收/报表"], "lightgreen"),
        (5.0, "服务层", ["detector", "tracker", "weather", "yield_service", "brief", "llm", "stats"], "lightyellow"),
        (3.2, "数据层", ["SQLite（11 表）", "storage（原图/结果图/报表）"], "lightcoral"),
    ]

    for y, title, items, color in layers:
        rect = mpatches.FancyBboxPatch((0.5, y-0.6), 9, 1.2, boxstyle="round,pad=0.1",
                                       edgecolor="black", facecolor=color, linewidth=1.5)
        ax.add_patch(rect)
        ax.text(5, y+0.3, title, fontproperties=font, fontsize=12, ha="center", weight="bold")
        ax.text(5, y-0.2, " · ".join(items), fontproperties=font, fontsize=9, ha="center")

    ax.text(5, 9.5, "陈皮柑果园智慧管理系统架构", fontproperties=font, fontsize=14, ha="center", weight="bold")
    plt.savefig(OUT / "fig-architecture.png", dpi=150, bbox_inches="tight")
    plt.close()
    print("OK fig-architecture.png")


def er_diagram():
    """ER 图（简化版：核心表与主要关系）。"""
    fig, ax = plt.subplots(figsize=(11, 8))
    ax.set_xlim(0, 11)
    ax.set_ylim(0, 8)
    ax.axis("off")

    tables = [
        (1.5, 6.5, "orchards", ["id", "name", "area_mu", "variety", "expected_trees"]),
        (5, 6.5, "plots", ["id", "orchard_id FK", "name", "tree_count"]),
        (8.5, 6.5, "inspection_plans", ["id", "orchard_id FK", "plot_id FK", "status"]),
        (1.5, 4, "images", ["id", "plan_id FK", "stored_path", "sample_trees"]),
        (5, 4, "recognition_runs", ["id", "image_id FK", "total_count", "reviewed_count"]),
        (8.5, 4, "detections", ["id", "run_id FK", "class_name", "confidence"]),
        (1.5, 1.5, "yield_estimates", ["id", "plan_id FK", "est_fruit_count", "est_yield_kg"]),
        (5, 1.5, "harvest_records", ["id", "orchard_id FK", "plot_id FK", "actual_yield_kg"]),
        (8.5, 1.5, "users", ["id", "username", "role", "is_active"]),
    ]

    for x, y, name, fields in tables:
        rect = mpatches.FancyBboxPatch((x-0.7, y-0.5), 1.4, 0.9, boxstyle="round,pad=0.05",
                                       edgecolor="blue", facecolor="lightcyan", linewidth=1.2)
        ax.add_patch(rect)
        ax.text(x, y+0.25, name, fontproperties=font, fontsize=9, ha="center", weight="bold")
        ax.text(x, y-0.1, "\n".join(fields[:3]), fontproperties=font, fontsize=7, ha="center", va="top")

    # 关系线
    links = [
        ((2.2, 6.5), (4.3, 6.5)),  # orchards -> plots
        ((5.7, 6.5), (7.8, 6.5)),  # plots -> plans
        ((8.5, 5.9), (1.5, 4.5)),  # plans -> images
        ((2.2, 4), (4.3, 4)),      # images -> runs
        ((5.7, 4), (7.8, 4)),      # runs -> detections
        ((8.5, 5.9), (1.5, 2.0)),  # plans -> yields
        ((2.2, 6.5), (4.3, 1.5)),  # orchards -> harvest
    ]
    for (x1, y1), (x2, y2) in links:
        ax.annotate("", xy=(x2, y2), xytext=(x1, y1),
                    arrowprops=dict(arrowstyle="->", lw=1, color="gray"))

    ax.text(5.5, 7.5, "数据库 ER 图（简化）", fontproperties=font, fontsize=13, ha="center", weight="bold")
    plt.savefig(OUT / "fig-er-diagram.png", dpi=150, bbox_inches="tight")
    plt.close()
    print("OK fig-er-diagram.png")


def flow():
    """业务主流程图。"""
    fig, ax = plt.subplots(figsize=(9, 10))
    ax.set_xlim(0, 9)
    ax.set_ylim(0, 10)
    ax.axis("off")

    steps = [
        (4.5, 9.2, "果园/地块建档", "roundbox"),
        (4.5, 8.3, "创建巡检计划", "roundbox"),
        (4.5, 7.4, "上传巡检影像", "roundbox"),
        (4.5, 6.5, "YOLO 模型识别", "roundbox"),
        (4.5, 5.6, "人工复核（可选）", "roundbox"),
        (4.5, 4.7, "产量估算", "roundbox"),
        (4.5, 3.8, "实际采收登记", "roundbox"),
        (4.5, 2.9, "报表导出与归档", "roundbox"),
        (4.5, 2.0, "批次追溯与二维码", "roundbox"),
    ]

    for x, y, label, style in steps:
        rect = mpatches.FancyBboxPatch((x-1.2, y-0.3), 2.4, 0.6, boxstyle="round,pad=0.08",
                                       edgecolor="darkblue", facecolor="lightyellow", linewidth=1.5)
        ax.add_patch(rect)
        ax.text(x, y, label, fontproperties=font, fontsize=10, ha="center", va="center")

    for i in range(len(steps) - 1):
        ax.annotate("", xy=(steps[i+1][0], steps[i+1][1]+0.3),
                    xytext=(steps[i][0], steps[i][1]-0.3),
                    arrowprops=dict(arrowstyle="->", lw=2, color="black"))

    ax.text(4.5, 9.8, "业务主流程", fontproperties=font, fontsize=14, ha="center", weight="bold")
    plt.savefig(OUT / "fig-flow.png", dpi=150, bbox_inches="tight")
    plt.close()
    print("OK fig-flow.png")


if __name__ == "__main__":
    training_curves()
    architecture()
    er_diagram()
    flow()
