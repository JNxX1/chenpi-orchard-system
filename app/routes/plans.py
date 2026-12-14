# =============================================================================
# routes/plans.py —— 巡检计划 / 批次
#
# 计划就是“一次影像采集批次”。这里的几个关键点：
#   · 状态机：待执行 → 进行中（上传影像时自动）→ 已完成（可手动/自动补执行日期）
#   · 进度不是人填的：plan.progress() 按影像识别情况现算
#   · 追溯页有两份：内部 trace（要登录）、公开 public_trace（凭 HMAC 签名，扫码看）
#   · 二维码指向公开页，签名不对直接 404，防止猜 id 遍历别人批次
# =============================================================================
import hashlib
import hmac
import io
import socket

import qrcode
from flask import Blueprint, Response, abort, current_app, flash, redirect, render_template, request, url_for
from qrcode.image.svg import SvgPathImage

from ..extensions import db
from ..models import (PLAN_METHODS, PLAN_STATUSES, HarvestRecord, ImageRecord, InspectionPlan,
                      Orchard, Plot, YieldEstimate)
from ..services import stats
from ..utils import FormError, get_choice, get_date, get_int, get_str

bp = Blueprint("plans", __name__, url_prefix="/plans")


def trace_token(plan_id):
    """给公开追溯页生成不可猜测的签名；换 SECRET_KEY 后旧二维码失效。
    做法：HMAC-SHA256(密钥, "plan-trace:{id}") 取前 24 位十六进制。
    这样不用登录、也不用把计划 id 暴露成"可枚举"的地址。"""
    secret = str(current_app.config.get("SECRET_KEY") or "").encode("utf-8")
    return hmac.new(secret, f"plan-trace:{plan_id}".encode("utf-8"),
                    hashlib.sha256).hexdigest()[:24]


def _lan_ip():
    """取本机局域网 IP，用于把 localhost 二维码换成手机能扫的地址。
    原理：UDP connect 一个外网地址（不发数据），看系统选了哪张网卡。"""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect(("8.8.8.8", 80))
            ip = sock.getsockname()[0]
            return "" if ip.startswith("127.") else ip     # 回环地址对手机没用
        finally:
            sock.close()
    except OSError:
        return ""


def _public_base():
    """二维码优先用配置的公网/局域网地址；本地 localhost 自动换成主网卡 IP。"""
    configured = (current_app.config.get("PUBLIC_BASE_URL") or "").rstrip("/")
    if configured:
        return configured                      # 部署在公网时直接配 PUBLIC_BASE_URL
    host = request.host
    if host.split(":")[0] in ("127.0.0.1", "localhost"):
        ip = _lan_ip()
        if ip:
            port = host.split(":")[1] if ":" in host else "80"
            return f"http://{ip}:{port}"       # 手机连同一 Wi-Fi 就能扫
    return request.url_root.rstrip("/")


def _fill(plan, form):
    """把表单填到计划对象上；跨表校验：果园必须存在、地块必须属于该果园。"""
    plan.name = get_str(form, "name", "计划名称", required=True, max_len=100)
    oid = get_int(form, "orchard_id", "果园", required=True)
    if not db.session.get(Orchard, oid):
        raise FormError("果园不存在")
    pid = get_int(form, "plot_id", "地块")          # 可以为空：表示全园
    if pid:
        plot = db.session.get(Plot, pid)
        if not plot or plot.orchard_id != oid:
            raise FormError("所选地块不属于该果园")
    plan.orchard_id, plan.plot_id = oid, pid
    plan.planned_date = get_date(form, "planned_date", "计划日期", required=True)
    plan.executed_date = get_date(form, "executed_date", "执行日期")
    plan.owner = get_str(form, "owner", "负责人", max_len=50)
    plan.method = get_choice(form, "method", "巡检方式", PLAN_METHODS, default="手持拍摄")
    plan.status = get_choice(form, "status", "状态", PLAN_STATUSES, default="待执行")
    plan.remark = get_str(form, "remark", "备注", max_len=1000)


def _ctx(plan):
    """表单页需要的公共上下文：果园下拉、地块下拉、状态/方式选项、回填数据。"""
    return dict(plan=plan, orchards=Orchard.query.all(), plots=Plot.query.order_by(Plot.code).all(),
                statuses=PLAN_STATUSES, methods=PLAN_METHODS, form=request.form)


@bp.route("/")
def index():
    """计划列表：按果园和状态筛选，按计划日期倒序（新的在前）。"""
    query = InspectionPlan.query
    oid = request.args.get("orchard_id", type=int)
    status = request.args.get("status", "")
    if oid:
        query = query.filter_by(orchard_id=oid)
    if status in PLAN_STATUSES:                 # 只接受四种合法状态，其它值忽略
        query = query.filter_by(status=status)
    plans = query.order_by(InspectionPlan.planned_date.desc(), InspectionPlan.id.desc()).all()
    return render_template("plans/index.html", plans=plans, orchards=Orchard.query.all(),
                           statuses=PLAN_STATUSES, oid=oid, status=status)


@bp.route("/new", methods=["GET", "POST"])
def create():
    """新建计划：从果园/地块详情点进来时，自动带上对应 id。"""
    plan = InspectionPlan(orchard_id=request.args.get("orchard_id", type=int),
                          plot_id=request.args.get("plot_id", type=int))
    if request.method == "POST":
        try:
            _fill(plan, request.form)
            db.session.add(plan)
            db.session.commit()
            flash("巡检计划已创建", "success")
            return redirect(url_for("plans.detail", pid=plan.id))
        except FormError as e:
            db.session.rollback()
            flash(str(e), "danger")
    return render_template("plans/form.html", **_ctx(plan))


@bp.route("/<int:pid>")
def detail(pid):
    """计划详情：显示进度（现算）、本批次影像，可按影像状态筛选。"""
    plan = db.get_or_404(InspectionPlan, pid)
    status = request.args.get("status", "")
    images = plan.images
    if status:
        images = images.filter_by(status=status)          # ?status=待识别 只看未识别的
    return render_template("plans/detail.html", plan=plan, progress=plan.progress(),
                           images=images.order_by(ImageRecord.id.desc()).all(), status=status)


@bp.route("/<int:pid>/edit", methods=["GET", "POST"])
def edit(pid):
    """编辑计划：和新建共用一张模板。"""
    plan = db.get_or_404(InspectionPlan, pid)
    if request.method == "POST":
        try:
            _fill(plan, request.form)
            db.session.commit()
            flash("巡检计划已更新", "success")
            return redirect(url_for("plans.detail", pid=pid))
        except FormError as e:
            db.session.rollback()
            flash(str(e), "danger")
    return render_template("plans/form.html", **_ctx(plan))


@bp.route("/t/<int:pid>/<token>")
def public_trace(pid, token):
    """公开追溯页（扫码看）：不登录也能看，但必须带对签名。
    签名错 = 404，这样别人不能靠改 pid 遍历。
    页面只展示批次识别/估产/采收汇总，不含账号和原始影像。"""
    plan = db.get_or_404(InspectionPlan, pid)
    if not hmac.compare_digest(token, trace_token(pid)):   # 常量时间比较，防时序攻击
        abort(404)
    progress = plan.progress()
    rows = stats.latest_runs_query(plan_id=pid).all()      # 每张图最新一次成功识别
    summary = stats.summarize(rows)
    reviewed = sum(1 for run, _img, _plan in rows if run.reviewed_count is not None)
    yields = YieldEstimate.query.filter_by(plan_id=pid).order_by(YieldEstimate.id.desc()).all()
    harvests = HarvestRecord.query.filter_by(orchard_id=plan.orchard_id,
                                              year=plan.planned_date.year).all()
    return render_template("plans/public_trace.html", plan=plan, progress=progress,
                           summary=summary, reviewed=reviewed, yields=yields, harvests=harvests)


@bp.route("/<int:pid>/trace")
def trace(pid):
    """内部追溯页：要登录，内容和公开页类似，但带更多内部信息。"""
    plan = db.get_or_404(InspectionPlan, pid)
    progress = plan.progress()
    rows = stats.latest_runs_query(plan_id=pid).all()
    summary = stats.summarize(rows)
    reviewed = sum(1 for run, _img, _plan in rows if run.reviewed_count is not None)
    yields = YieldEstimate.query.filter_by(plan_id=pid).order_by(YieldEstimate.id.desc()).all()
    harvests = HarvestRecord.query.filter_by(orchard_id=plan.orchard_id,
                                              year=plan.planned_date.year).all()
    return render_template("plans/trace.html", plan=plan, progress=progress, summary=summary,
                           reviewed=reviewed, yields=yields, harvests=harvests)


@bp.route("/<int:pid>/qr.svg")
def qr(pid):
    """生成追溯二维码（SVG）：内容就是公开追溯页的完整网址（带签名）。"""
    plan = db.get_or_404(InspectionPlan, pid)
    target = _public_base() + url_for("plans.public_trace", pid=plan.id,
                                        token=trace_token(plan.id))
    image = qrcode.make(target, image_factory=SvgPathImage, box_size=8, border=2)
    buffer = io.BytesIO()
    image.save(buffer)
    return Response(buffer.getvalue(), mimetype="image/svg+xml",
                    headers={"Cache-Control": "no-store"})   # 不缓存，免得签名变了还显示旧的


@bp.route("/<int:pid>/status", methods=["POST"])
def set_status(pid):
    """改计划状态：白名单校验；改成“已完成”时自动补执行日期。"""
    plan = db.get_or_404(InspectionPlan, pid)
    status = request.form.get("status")
    if status not in PLAN_STATUSES:                  # 防止前端塞非法状态
        flash("状态取值无效", "danger")
    else:
        plan.status = status
        if status == "已完成" and not plan.executed_date:
            from datetime import date
            plan.executed_date = date.today()        # 没填执行日期就补今天
        db.session.commit()
        flash(f"计划状态已更新为“{status}”", "success")
    return redirect(url_for("plans.detail", pid=pid))


@bp.route("/<int:pid>/delete", methods=["POST"])
def delete(pid):
    """删除计划：有影像或估产记录时拒绝，建议改状态为“已取消”。"""
    plan = db.get_or_404(InspectionPlan, pid)
    if plan.images.count() or YieldEstimate.query.filter_by(plan_id=pid).count():
        flash("该计划已有影像或估产记录，不能删除（可将状态设为“已取消”）", "warning")
        return redirect(url_for("plans.detail", pid=pid))
    db.session.delete(plan)
    db.session.commit()
    flash("巡检计划已删除", "success")
    return redirect(url_for("plans.index"))
