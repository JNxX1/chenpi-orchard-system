# =============================================================================
# routes/reports.py —— 报表中心：预览、导出 Excel/PDF、历史下载
#
# 分工很清楚：
#   本文件    只负责“接参数、调服务、把文件记录下来、给下载”
#   services/reports.py  负责“查数据 + 排版 + 真正写文件”（build / to_excel / to_pdf）
# 每次导出都会写一条 ReportRecord，所以历史报表能反复下载。
# =============================================================================
from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, send_file, url_for

from ..extensions import db
from ..models import InspectionPlan, Orchard, ReportRecord
from ..services import ai_insights
from ..services import reports as rs
from ..services.storage import resolve
from ..utils import FormError, get_date

bp = Blueprint("reports", __name__, url_prefix="/reports")


def _params(src):
    """把网址参数/表单字段整理成 build() 需要的筛选条件。
    src 可能是 request.args（预览）也可能是 request.form（导出），所以统一按 dict 用。"""
    rtype = src.get("report_type", "inspection")
    return dict(report_type=rtype, orchard_id=src.get("orchard_id", type=int) or None,
                plan_id=src.get("plan_id", type=int) or None,
                date_from=get_date(src, "date_from", "开始日期"),
                date_to=get_date(src, "date_to", "结束日期"))


@bp.route("/")
def index():
    """报表预览：只有带了 report_type 才现场生成数据，否则只是空表单 + 历史列表。"""
    rep, params = None, {}
    if request.args.get("report_type"):
        try:
            params = _params(request.args)
            rep = rs.build(**params)          # 只产数据，不写文件
        except (FormError, rs.ReportError) as e:
            flash(str(e), "danger")
    history = ReportRecord.query.order_by(ReportRecord.id.desc()).limit(50).all()  # 最近 50 份
    return render_template("reports/index.html", rep=rep, types=rs.REPORT_TYPES, args=request.args,
                           orchards=Orchard.query.all(), plans=InspectionPlan.query.all(),
                           history=history)


@bp.route("/ai-summary", methods=["POST"])
def ai_summary():
    """报表 AI 摘要：把已生成的报表事实交给模型写一段结论；失败返回规则版。"""
    try:
        rep = rs.build(**_params(request.args))
    except (FormError, rs.ReportError) as e:
        return jsonify(text=str(e), source="rules", error=str(e)), 400
    return jsonify(ai_insights.report_summary(rep))


@bp.route("/export", methods=["POST"])
def export():
    """导出：生成 xlsx 或 pdf → 写一条 ReportRecord → 跳转到下载地址。"""
    fmt = request.form.get("fmt")
    if fmt not in ("xlsx", "pdf"):            # 白名单，避免拼出奇怪的后缀
        abort(400)
    try:
        params = _params(request.form)
        rep = rs.build(**params)              # ① 查数据
        # ② 排版并写文件（真正落盘在 services/reports.py:324 / :517）
        rel = rs.to_excel(rep, params["report_type"]) if fmt == "xlsx" else rs.to_pdf(rep, params["report_type"])
    except (FormError, rs.ReportError) as e:
        flash(str(e), "danger")
        return redirect(url_for("reports.index"))
    # ③ 记录这次导出：日期对象要转成字符串，才能存进 JSON 字段
    stored = {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in params.items()}
    rec = ReportRecord(report_type=params["report_type"], fmt=fmt, title=rep["title"],
                       file_path=rel, params=stored)
    db.session.add(rec)
    db.session.commit()
    return redirect(url_for("reports.download", rid=rec.id))   # 直接触发下载


@bp.route("/download/<int:rid>")
def download(rid):
    """下载历史报表：路径来自数据库，文件不存在给 404。"""
    rec = db.get_or_404(ReportRecord, rid)
    path = resolve(rec.file_path)             # 防路径穿越
    if not path.is_file():
        abort(404)
    return send_file(path, as_attachment=True, download_name=f"{rec.title}.{rec.fmt}")  # 弹保存框
