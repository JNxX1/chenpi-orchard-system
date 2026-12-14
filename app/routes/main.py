# =============================================================================
# routes/main.py —— 首页、数据驾驶舱、图表/简报接口
#
# 这个模块的特点：自己不写 SQL，所有数字都来自 services/stats.py 和 brief.py。
# 两条“页面路由”（返回 HTML）+ 三条“接口路由”（返回 JSON，给页面里的 JS 调）。
# =============================================================================
from flask import Blueprint, current_app, jsonify, render_template

from ..services import brief, detector, stats
from ..services import weather as weather_service

# 无 url_prefix：网址就是 / 和 /dashboard
bp = Blueprint("main", __name__)


@bp.route("/")
def landing():
    """对外首页（宣传页）：不登录也能看，用于展示系统与入口。
    这里也顺手把驾驶舱的数据查了一遍，所以页面上的统计数字是真的。"""
    return render_template("landing.html", d=stats.dashboard_data(),
                           status=detector.detector_status(), weather=_weather_card())


def _weather_card():
    """驾驶舱天气小卡：只读 WeatherCache，绝不请求天气 API。
    原因：驾驶舱要秒开，天气接口慢；所以只读缓存，过期也先显示旧数据。"""
    if not current_app.config.get("WEATHER_ENABLED", True):   # 配置里关了就干脆不显示
        return None
    try:
        return weather_service.peek_cache()                   # 只读，不走网络
    except Exception:  # 天气缓存异常不能拖垮驾驶舱
        current_app.logger.exception("读取天气缓存失败")
        return None                                           # 返回 None，模板会跳过整块


@bp.route("/dashboard")
def dashboard():
    """数据驾驶舱：登录后的第一页。
    一次组装 5 组数据：统计数字 d、地块覆盖、模型状态、天气小卡、规则版简报。"""
    data = stats.dashboard_data()          # 统计卡片 / 最近估产 / 最近巡检
    weather = _weather_card()
    return render_template("dashboard.html", d=data,
                           coverage=stats.coverage_data(),        # 地块巡检覆盖表
                           status=detector.detector_status(),      # 模型是否就绪
                           weather_card=weather,
                           ai_brief=brief.build_daily_brief(data, weather))  # 规则版 4 条


@bp.route("/api/ai-brief", methods=["POST"])
def ai_brief():
    """驾驶舱的“AI 今日简报”接口：页面加载后由 JS 再请求一次。
    用 POST 是因为它会触发一次大模型推理（有耗时、不缓存）；失败自动回规则版。"""
    data = stats.dashboard_data()          # 重新查一遍，保证拿到最新数字
    return jsonify(brief.build_ai_brief(data, _weather_card()))


@bp.route("/api/charts")
def charts():
    """图表数据接口：返回类别分布、每日识别数、计划状态、地块估产，给 Chart.js 画图。
    服务端不画图，只给数字——换图表库不用改 Python。"""
    return jsonify(stats.chart_data())


@bp.route("/api/model-status")
def model_status():
    """模型状态接口：返回权重路径、是否可用、置信度等。
    页面暂时没调用，留作调试/运维用（浏览器直接打开就能看）。"""
    return jsonify(detector.detector_status())
