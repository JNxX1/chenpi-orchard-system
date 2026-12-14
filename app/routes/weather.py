# =============================================================================
# routes/weather.py —— 天气预警页与接口
#
# 本文件只做“接请求 + 取数 + 渲染”，真正的业务在 services/weather.py：
#   请求 Open-Meteo、缓存、8 类风险规则、作业窗口、排期建议。
# 权限：所有登录用户都能看；只有管理员能改巡检计划日期（@admin_required）。
# =============================================================================
from datetime import date, timedelta

from flask import (Blueprint, current_app, flash, jsonify, redirect, render_template, request,
                   url_for)

from ..extensions import db
from ..models import InspectionPlan, Orchard
from ..services import ai_insights, weather as weather_service
from ..services.permissions import admin_required

bp = Blueprint("weather", __name__, url_prefix="/weather")


def _orchard_from_arg(value):
    """解析 orchard_id：返回 (orchard, error_message, status)。空值表示默认位置。
    三种情况：没传 → 用默认坐标；不是数字 → 400；查不到 → 404。"""
    if value is None or str(value).strip() == "":
        return None, None, None
    try:
        orchard_id = int(str(value).strip())
    except (TypeError, ValueError):
        return None, "果园编号无效", 400
    orchard = db.session.get(Orchard, orchard_id)
    if orchard is None:
        return None, "果园不存在", 404
    return orchard, None, None


def _forecast_or_disabled(orchard, force=False):
    """统一入口：配置关了天气就返回一个“明确的失败结果”，否则正常取预报。
    这样页面永远拿到同一种结构，不用到处判断 None。"""
    if not current_app.config.get("WEATHER_ENABLED", True):
        return {"ok": False, "source": weather_service.SOURCE_NOTE,
                "location": weather_service.resolve_location(orchard),
                "current": None, "days": [], "impact": None, "fetched_at": None,
                "stale": False, "cache_state": "off",
                "error": "天气预警已在配置中关闭（WEATHER_ENABLED=0）",
                "disclaimer": weather_service.DISCLAIMER}
    return weather_service.get_forecast(orchard, force=force)


def _affected_plans(orchard):
    """未来 7 天该果园“待执行/进行中”的巡检计划，并按当天风险给出提示。"""
    today = date.today()
    end = today + timedelta(days=6)                       # 含今天共 7 天
    query = InspectionPlan.query.filter(
        InspectionPlan.status.in_(("待执行", "进行中")),   # 已完成的不用管
        InspectionPlan.planned_date >= today,
        InspectionPlan.planned_date <= end)
    if orchard is not None:
        query = query.filter(InspectionPlan.orchard_id == orchard.id)
    plans = query.order_by(InspectionPlan.planned_date).limit(50).all()   # 上限 50，防页面过大
    return [{"plan": p, "planned_date": p.planned_date} for p in plans]


def _mark_plan_risks(plans, days):
    """给每个计划标出“当天风险等级”和“是否建议改期”，再交给排程函数挑更优日期。"""
    # 日期 → 当天风险等级，便于 O(1) 查
    levels = {d["date"]: (d.get("impact") or {}).get("level", "低") for d in days}
    for entry in plans:
        level = levels.get(entry["planned_date"].isoformat(), "低")   # 超出预报范围按低风险
        entry["risk"] = level
        entry["suggestion"] = "建议调整" if level == "高" else ("关注" if level == "中" else "")
    weather_service.plan_schedule(plans, days)   # 只推荐“当天不宜且后面有更优窗口”的


@bp.route("/")
def index():
    """天气页：当前天气 + 未来 3 天 + 整体影响 + 作业窗口 + 7 天预报 + 受影响计划。"""
    orchard, error, status = _orchard_from_arg(request.args.get("orchard_id"))
    if error:
        return render_template("error.html", code=status, message=error), status
    data = _forecast_or_disabled(orchard)          # 先查缓存，过期才请求外部接口
    plans = _affected_plans(orchard)
    _mark_plan_risks(plans, data.get("days") or [])  # 附带风险与改期建议
    orchards = Orchard.query.order_by(Orchard.code).all()
    return render_template("weather/index.html", data=data, orchards=orchards,
                           selected=orchard, plans=plans,
                           # 两句说明直接写死，从模板角度减少拼接逻辑
                           rule_note="风险等级由预报数值 + 物候月份实时计算，不保存过期预警。",
                           stage_note="物候阶段按月份估算，仅作农事参考。")


@bp.route("/plans/<int:pid>/reschedule", methods=["POST"])
@admin_required                                  # 普通用户直接 403（服务端拦截）
def reschedule_plan(pid):
    """按天气建议改期：把巡检计划的日期改到推荐窗口。"""
    plan = db.get_or_404(InspectionPlan, pid)
    raw = (request.form.get("date") or "").strip()
    try:
        new_date = date.fromisoformat(raw)       # 只接受 YYYY-MM-DD
    except ValueError:
        flash("排程日期无效", "danger")
        return redirect(url_for("weather.index", orchard_id=plan.orchard_id))
    plan.planned_date = new_date
    db.session.commit()
    flash(f"「{plan.name}」已改到 {new_date.isoformat()}，请按新的作业窗口安排。", "success")
    return redirect(url_for("weather.index", orchard_id=plan.orchard_id))


@bp.route("/ai-explain", methods=["POST"])
def ai_explain():
    """AI 解释：把“为什么建议改期”写成一段话。
    注意：宜/慎/停和推荐日期都是规则算好的，模型只负责表达，不能改结论。"""
    plan = db.session.get(InspectionPlan, request.form.get("plan_id", type=int) or 0)
    if not plan:
        return jsonify(text="巡检计划不存在", source="rules"), 404
    data = _forecast_or_disabled(plan.orchard)
    entry = {"planned_date": plan.planned_date}
    weather_service.plan_schedule([entry], data.get("days") or [])   # 先算出当天窗口和建议日期
    return jsonify(ai_insights.weather_explanation(plan, entry.get("window"), entry.get("better")))


@bp.route("/geocode")
def geocode():
    """地名转坐标：果园表单里输入“新会”这类地名，自动填经纬度。"""
    q = (request.args.get("q") or "").strip()[:60]     # 截断，防止超长输入
    if not q:
        return jsonify(ok=False, results=[], error="请输入地点名"), 400
    results = weather_service.geocode(q)               # 先走地理编码接口
    source = "geocode"
    if not results:                                    # 查不到再让本地模型兜底解析
        results = weather_service.ai_geocode(q)
        source = "ai" if results else "none"
    return jsonify(ok=bool(results), results=results, source=source,
                   error=None if results else "没有找到这个地点，可输入上级市名，或检查本地模型是否可用")


@bp.route("/api")
def api():
    """天气 JSON 接口：返回和页面同一种结构，便于外部/前端调试。"""
    orchard, error, status = _orchard_from_arg(request.args.get("orchard_id"))
    if error:
        return jsonify(ok=False, error=error), status
    data = _forecast_or_disabled(orchard)
    return jsonify(data)


@bp.route("/refresh", methods=["POST"])
def refresh():
    """强制刷新：忽略缓存重新请求；失败时用旧缓存并提示“可能已过期”。"""
    orchard, error, status = _orchard_from_arg(request.form.get("orchard_id"))
    if error:
        flash(error, "danger")
        return redirect(url_for("weather.index"))
    data = _forecast_or_disabled(orchard, force=True)   # force=True 跳过缓存
    if data.get("ok"):
        if data.get("stale"):                           # 请求失败但拿到了旧缓存
            flash(data.get("error") or "天气服务暂不可用，以下为缓存数据", "warning")
        else:
            flash("天气数据已刷新", "success")
    else:
        flash(data.get("error") or weather_service.UNAVAILABLE, "danger")
    if orchard is not None:
        return redirect(url_for("weather.index", orchard_id=orchard.id))
    return redirect(url_for("weather.index"))
