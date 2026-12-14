# =============================================================================
# services/yield_service.py —— 可解释估产公式
#
# 公式（同时也是存进数据库的 formula 字段原文）：
#   样本平均可见果数 = 样本检测果数 ÷ 样本树数
#   预计总果数       = 样本平均可见果数 × 目标树数 × 校正系数
#   预计产量(kg)     = 预计总果数 × 平均单果重(g) ÷ 1000
#
# 两个容易讲错的概念：
#   · “样本树数”是样本影像实际覆盖的树数（上传时按图填），所以不会再乘一次树数；
#   · “校正系数”补偿遮挡/背面看不见的果（≈ 可见率的倒数），默认 1.0 表示不校正。
# =============================================================================
from ..models import ImageRecord
from .stats import latest_runs_query

# 公式原文：入库、页面、报表都显示这一串，保证口径可追溯
FORMULA = ("样本平均可见果数 = 样本检测果数 ÷ 样本树数；"
           "预计总果数 = 样本平均可见果数 × 目标树数 × 校正系数；"
           "预计产量(kg) = 预计总果数 × 平均单果重(g) ÷ 1000")


class YieldError(ValueError):
    """参数不合法（树数为 0、系数为负等），路由捕获后 flash 给用户。"""
    pass


# 纯计算：不查库、不写库，方便单测；返回株均果数、预计总果数、预计产量
def compute(sample_fruit_count, sample_tree_count, target_tree_count,
            correction_factor, avg_fruit_weight_g):
    if sample_fruit_count is None or sample_fruit_count < 0:
        raise YieldError("样本检测果数无效")
    if not sample_tree_count or sample_tree_count <= 0:
        raise YieldError("样本树数必须大于 0（请在影像中填写每图覆盖的样本树数，或手动输入）")
    if not target_tree_count or target_tree_count <= 0:
        raise YieldError("目标树数必须大于 0（请完善地块株数或果园预计株数）")
    if correction_factor is None or correction_factor <= 0:
        raise YieldError("校正系数必须大于 0")
    if not avg_fruit_weight_g or avg_fruit_weight_g <= 0:
        raise YieldError("平均单果重必须大于 0")
    avg = sample_fruit_count / sample_tree_count              # 株均可见果数
    est_count = avg * target_tree_count * correction_factor    # 放大到目标树数并校正
    return {"avg_fruit_per_tree": round(avg, 4), "est_fruit_count": round(est_count, 2),
            # 克 → 公斤：除以 1000；保留 3 位小数
            "est_yield_kg": round(est_count * avg_fruit_weight_g / 1000, 3)}


# 从某批次的识别结果里汇总样本：只统计填了 sample_trees 的图，并记录跳过了哪些图
def collect_samples(plan_id, source="reviewed"):
    """汇总某巡检批次每张图片最新一次成功识别结果。

    source=reviewed：有人工复核数时用复核数，否则用模型数；source=model：只用模型原始数。
    只有填写了 sample_trees 的图片才计入样本。
    """
    rows = latest_runs_query(plan_id=plan_id).all()      # 每张图最新一次成功识别
    fruit = trees = used = demo = 0
    skipped, classes = [], {}
    for run, img, _plan in rows:
        if not img.sample_trees:                         # 没填样本树数 → 无法折算，跳过
            skipped.append(img.original_name)
            continue
        fruit += run.effective_count if source == "reviewed" else run.total_count
        trees += img.sample_trees
        used += 1
        demo += run.mode != "yolo"                       # 演示模式张数，用于页面提示
        for k, v in (run.class_counts or {}).items():
            classes[k] = classes.get(k, 0) + v
    total_images = ImageRecord.query.filter_by(plan_id=plan_id).count()
    return {"fruit": fruit, "trees": trees, "images": used, "skipped": skipped,
            "unrecognized": total_images - len(rows),    # 还没识别成功的张数
            "demo_images": demo,
            "class_counts": classes}


# 按类别占比拆分预计果数（如 orange 占 100%），用于报表“分级产量拆分”章节
def class_breakdown(class_counts, est_fruit_count):
    total = sum(class_counts.values())
    if not total:                                        # 没有类别数据就返回空，避免除零
        return {}
    return {k: round(est_fruit_count * v / total, 2) for k, v in class_counts.items()}


# 目标树数自动取值：单株固定 1；地块取地块株数；全园取果园预计株数（没有就把地块株数加总）
def target_trees_for(level, orchard, plot):
    if level == "单株":
        return 1
    if level == "地块":
        return plot.tree_count if plot else None
    return orchard.expected_trees or orchard.plot_tree_total or None
