# =============================================================================
# routes/results.py —— 识别结果查询、汇总、人工复核
#
# 两个原则：
#   ① 只统计“每张图最近一次成功识别”，重新识别不会把旧结果算两遍（stats.latest_run_ids）
#   ② 人工复核写进 reviewed_count，**不覆盖** total_count，模型原始值和人工值都留痕
# =============================================================================
from datetime import datetime

from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for

from ..extensions import db
from ..models import InspectionPlan, Orchard, Plot, RecognitionRun
from ..services import ai_insights, stats
from ..utils import FormError, get_date, get_int, get_str

bp = Blueprint("results", __name__, url_prefix="/results")


def parse_filters(args):
    """解析筛选条件；日期格式错就给提示并清空全部条件，避免整页 500。"""
    try:
        f = {"orchard_id": args.get("orchard_id", type=int), "plot_id": args.get("plot_id", type=int),
             "plan_id": args.get("plan_id", type=int),
             "date_from": get_date(args, "date_from", "开始日期"),
             "date_to": get_date(args, "date_to", "结束日期")}
    except FormError as e:
        flash(str(e), "danger")
        f = {"orchard_id": None, "plot_id": None, "plan_id": None, "date_from": None, "date_to": None}
    return f


@bp.route("/")
def index():
    """识别结果列表：按果园/地块/批次/日期/类别筛选，并给出汇总。"""
    f = parse_filters(request.args)
    cls = request.args.get("class_name") or None
    rows = stats.latest_runs_query(**f).order_by(RecognitionRun.id.desc()).all()
    if cls:
        # 类别过滤：只有该次识别的类别统计里出现过这个类别才算（在 Python 里过滤）
        rows = [r for r in rows if cls in (r[0].class_counts or {})]
    # 收集全库出现过的类别，用于下拉框（不受当前筛选影响）
    all_classes = sorted({c for r in stats.latest_runs_query().all() for c in (r[0].class_counts or {})})
    return render_template("results/index.html", rows=rows, summary=stats.summarize(rows, cls),
                           orchards=Orchard.query.all(), plots=Plot.query.all(),
                           plans=InspectionPlan.query.all(), classes=all_classes,
                           args=request.args)


@bp.route("/ai-review")
def ai_review():
    """AI 复核建议（JSON）：按异常/未复核/演示/零检出打分排序，再说人话。"""
    f = parse_filters(request.args)
    cls = request.args.get("class_name") or None
    rows = stats.latest_runs_query(**f).order_by(RecognitionRun.id.desc()).all()
    if cls:
        rows = [r for r in rows if cls in (r[0].class_counts or {})]
    summary = stats.summarize(rows, cls)
    summary["abnormal"] = sum(1 for _run, img, _plan in rows if img.is_abnormal)  # 补一个异常计数
    return jsonify(ai_insights.review_suggestions(rows, summary))   # 模型不可用时自动回规则版


@bp.route("/run/<int:rid>/review", methods=["POST"])
def review(rid):
    """保存人工复核：写 reviewed_count / 说明 / 时间，模型原始 total_count 不动。
    带 clear=1 时清空复核，统计自动回到模型口径。"""
    run = db.get_or_404(RecognitionRun, rid)
    if request.form.get("clear"):
        run.reviewed_count = run.review_note = run.reviewed_at = None   # 三个字段一起清空
        flash("已清除人工复核结果，恢复使用模型原始结果", "info")
    else:
        try:
            run.reviewed_count = get_int(request.form, "reviewed_count", "复核果数", required=True)
            run.review_note = get_str(request.form, "review_note", "复核说明", max_len=500)
            run.reviewed_at = datetime.now()      # 留痕：谁什么时候复核的（时间）
            flash("人工复核结果已保存（模型原始结果保留不变）", "success")
        except FormError as e:
            flash(str(e), "danger")
    db.session.commit()
    # 回到影像详情，并带上这次 run，方便对比复核前后的数字
    return redirect(url_for("images.detail", iid=run.image_id, run_id=rid))
