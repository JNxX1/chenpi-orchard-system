# =============================================================================
# routes/yields.py —— 产量估算（单株 / 地块 / 全园）
#
# 估产的核心不是“算一个数”，而是**每个数都能复算**：
#   数据来源批次、样本果数、样本树数、目标树数、校正系数、单果重、公式原文，全部入库。
# 公式实现在 services/yield_service.py（compute / collect_samples / target_trees_for）。
# =============================================================================
from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for

from ..extensions import db
from ..models import YIELD_LEVELS, InspectionPlan, Orchard, Plot, YieldEstimate
from ..services import stats
from ..services import yield_service as ys
from ..utils import FormError, get_choice, get_float, get_int, get_str

bp = Blueprint("yields", __name__, url_prefix="/yields")


@bp.route("/")
def index():
    """估产列表：按果园/层级筛选；同时算月度趋势和“估产 vs 实收”对比。"""
    query = YieldEstimate.query
    oid = request.args.get("orchard_id", type=int)
    level = request.args.get("level", "")
    if oid:
        query = query.filter_by(orchard_id=oid)
    if level in YIELD_LEVELS:                     # 白名单校验，非法层级忽略
        query = query.filter_by(level=level)
    return render_template("yields/index.html", items=query.order_by(YieldEstimate.id.desc()).all(),
                           orchards=Orchard.query.all(), levels=YIELD_LEVELS, oid=oid, level=level,
                           trend=stats.yield_trend(),        # 月度合计 + 环比同比
                           harvest=stats.harvest_compare())   # 按年估产 vs 实收偏差


@bp.route("/samples/<int:plan_id>")
def samples(plan_id):
    """前端预填样本数据用：选好批次后，页面 fetch 这个接口自动填样本果数/树数。"""
    plan = db.get_or_404(InspectionPlan, plan_id)
    data = ys.collect_samples(plan_id, request.args.get("source", "reviewed"))  # 默认用复核后口径
    data.update(orchard_id=plan.orchard_id, plot_id=plan.plot_id,
                plot_trees=plan.plot.tree_count if plan.plot else None,
                # 目标树数兜底：先看果园预计株数，没有就把地块株数加起来
                orchard_trees=plan.orchard.expected_trees or plan.orchard.plot_tree_total or None)
    return jsonify(data)


@bp.route("/new", methods=["GET", "POST"])
def create():
    """新建估产：选层级与批次 → 取样本 → 算 → 入库（参数和公式一起存）。"""
    plans = InspectionPlan.query.order_by(InspectionPlan.id.desc()).all()
    if request.method == "POST":
        form = request.form
        try:
            # ① 选层级（单株/地块/全园）和数据来源批次
            level = get_choice(form, "level", "估产层级", YIELD_LEVELS)
            plan = db.session.get(InspectionPlan, get_int(form, "plan_id", "数据来源批次", required=True))
            if not plan:
                raise FormError("巡检批次不存在")
            source = get_choice(form, "count_source", "计数来源", ["reviewed", "model"], "reviewed")
            orchard = plan.orchard
            plot = None
            # ② 地块级才要求选地块，且必须属于该果园
            if level == "地块":
                plot = db.session.get(Plot, get_int(form, "plot_id", "地块") or plan.plot_id or 0)
                if not plot or plot.orchard_id != orchard.id:
                    raise FormError("地块级估产需选择该果园下的地块")
            # ③ 从批次影像里统计样本（果数、树数、类别分布、演示张数）
            sample = ys.collect_samples(plan.id, source)
            fruit = get_int(form, "sample_fruit_count", "样本果数")
            trees = get_int(form, "sample_tree_count", "样本树数")
            fruit = sample["fruit"] if fruit is None else fruit   # 表单留空就用统计值
            trees = sample["trees"] if trees is None else trees
            # ④ 目标树数：表单填了用表单，否则按层级自动取（地块株数 / 全园株数）
            target = get_int(form, "target_tree_count", "目标树数") or ys.target_trees_for(level, orchard, plot)
            if level == "单株":
                target = 1                                    # 单株就是 1 棵树，强制覆盖
            factor = get_float(form, "correction_factor", "校正系数", required=True)  # 遮挡/漏检校正
            weight = get_float(form, "avg_fruit_weight_g", "平均单果重", required=True)  # 克
            res = ys.compute(fruit, trees, target, factor, weight)   # 纯计算，返回果数与公斤数
        except (FormError, ys.YieldError) as e:
            flash(str(e), "danger")
            return render_template("yields/form.html", plans=plans, levels=YIELD_LEVELS,
                                   plots=Plot.query.all(), form=form)
        # ⑤ 打标记：样本被人工改过、或含演示模式结果，都要在备注里写清楚
        manual = fruit != sample["fruit"] or trees != sample["trees"]
        remark = get_str(form, "remark", "备注", max_len=1000) or ""
        if manual:
            remark = ("[样本数据含人工输入] " + remark).strip()
        if sample["demo_images"]:
            remark = (f"[含 {sample['demo_images']} 张演示模式识别结果，仅供流程演示] " + remark).strip()
        # ⑥ 入库：结果 + 全部参数 + 公式原文 + 类别拆分
        item = YieldEstimate(level=level, orchard_id=orchard.id, plot_id=plot.id if plot else None,
                             plan_id=plan.id, count_source=source, sample_images=sample["images"],
                             sample_fruit_count=fruit, sample_tree_count=trees,
                             target_tree_count=target, correction_factor=factor,
                             avg_fruit_weight_g=weight, formula=ys.FORMULA, remark=remark,
                             is_demo=bool(sample["demo_images"]) or plan.is_demo,
                             class_breakdown=ys.class_breakdown(sample["class_counts"],
                                                                res["est_fruit_count"]), **res)
        db.session.add(item)
        db.session.commit()
        flash("估产记录已保存", "success")
        return redirect(url_for("yields.detail", yid=item.id))   # 去详情页看公式和区间
    return render_template("yields/form.html", plans=plans, levels=YIELD_LEVELS,
                           plots=Plot.query.all(), form=request.args)


@bp.route("/<int:yid>")
def detail(yid):
    """估产详情：参数、公式、结果、泊松区间都在模板里展示。"""
    return render_template("yields/detail.html", y=db.get_or_404(YieldEstimate, yid))


@bp.route("/<int:yid>/delete", methods=["POST"])
def delete(yid):
    """删除一条估产记录（只删记录，不动影像和识别结果）。"""
    db.session.delete(db.get_or_404(YieldEstimate, yid))
    db.session.commit()
    flash("估产记录已删除", "success")
    return redirect(url_for("yields.index"))
