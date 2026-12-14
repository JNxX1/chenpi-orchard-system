# =============================================================================
# services/weather.py —— 天气预警服务（本模块是天气页的全部业务）
#
# 数据流：外部 API（Open-Meteo）→ weather_cache 表 → parse_payload 解析
#        → assess_impact 按规则算风险 → build_work_windows 翻译成“宜/慎/停”
#        → plan_schedule 给巡检计划推荐更优日期
#
# 四条设计原则：
#   1. 只用免费、无需 key 的 Open-Meteo；
#   2. 原始响应写 weather_cache（按经纬度缓存 30 分钟），网络失败返回旧缓存并标 stale；
#   3. **不生成任何“预警记录”**，风险由“预报数值 + 物候月份”实时算，避免过期预警；
#   4. 农事建议是通用规则，不诊断病害，只给“病害气象风险”。
#
# 调用方：routes/weather.py（页面）、routes/main.py（驾驶舱只调 peek_cache）
# =============================================================================
import json
from datetime import datetime, timedelta

import requests
from flask import current_app

from ..extensions import db
from ..models import WeatherCache

SOURCE_NOTE = "数据来源：Open-Meteo（CC BY 4.0）"   # 页面/接口都要显示的来源标注
DISCLAIMER = ("农事建议为通用规则，不替代当地农技部门指导；"
              "具体用药按标签和当地指导执行。")
UNAVAILABLE = "天气服务暂不可用，请检查网络或代理"
STALE_REFRESH_SECONDS = 60      # 强行刷新的节流：60 秒内重复点“刷新”直接复用上次结果

# WMO 天气代码 → 中文
WMO_TEXT = {
    0: "晴", 1: "大部晴朗", 2: "多云", 3: "阴",
    45: "雾", 48: "雾凇",
    51: "毛毛雨", 53: "毛毛雨", 55: "毛毛雨（强）",
    56: "冻毛毛雨", 57: "冻毛毛雨（强）",
    61: "小雨", 63: "中雨", 65: "大雨",
    66: "冻雨", 67: "冻雨（强）",
    71: "小雪", 73: "中雪", 75: "大雪", 77: "米雪",
    80: "阵雨", 81: "阵雨（强）", 82: "阵雨（暴雨）",
    85: "阵雪", 86: "阵雪（强）",
    95: "雷暴", 96: "雷暴伴冰雹", 99: "雷暴伴冰雹（强）",
}

# 影响判定规则（集中配置，测试直接引用这些阈值）
IMPACT_RULES = {
    "rainstorm": {"high_mm": 25.0, "mid_mm": 10.0, "prob": 80, "prob_mm": 5.0},
    "rainy_streak": {"days": 3, "min_mm": 1.0, "high_mm": 25.0},
    "heat": {"high_c": 35.0, "mid_c": 32.0},
    "cold": {"high_c": 5.0, "mid_c": 8.0},
    "wind": {"high_kmh": 62.0, "mid_kmh": 39.0},
    "humidity_disease": {"humidity": 90.0, "temp_low": 20.0, "temp_high": 30.0},
    "drought": {"total_mm": 5.0, "hot_c": 30.0},
    "thunder": {"codes": (95, 96, 99)},
}

# 风险类型 → 农事建议
RISK_ADVICE = {
    "暴雨": ["清沟排水，检查树盘积水", "暂缓施肥与喷药",
             "雨后巡查炭疽病、溃疡病等病害发生情况"],
    "连续阴雨": ["保持果园排水通畅", "抢雨隙完成必要的喷药与施肥",
                 "注意通风，减少病菌滋生"],
    "高温": ["早晚灌溉，避免中午高温时段浇水", "树盘覆盖秸秆或杂草保墒降温",
             "避免中午喷药，防止药害与人员中暑"],
    "低温": ["提前灌水保温", "覆盖或熏烟防霜", "暂停修剪，减少伤口"],
    "大风": ["加固幼树支架", "暂缓修剪", "抢收已成熟果实"],
    "高湿病害": ["疏枝通风，降低树冠湿度", "清理病叶、落果并带出果园"],
    "干旱": ["滴灌或穴灌补水", "覆盖保墒，减少水分蒸发"],
    "雷暴": ["停止户外作业，人员撤到安全区域"],
}

LEVEL_ORDER = {"低": 0, "中": 1, "高": 2}

WEEKDAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


class WeatherError(Exception):
    """外部天气服务不可用（超时/断网/非 200/JSON 异常都统一成这个错误）。"""


# ---------------------------------------------------------------- 基础工具
# WMO 天气代码 → 中文；代码不认识就显示“未知”，不硬猜
def weather_code_text(code):
    """WMO 天气代码转中文，未知返回“未知”。"""
    try:
        code = int(code)
    except (TypeError, ValueError):
        return "未知"
    return WMO_TEXT.get(code, "未知")


# 按月份估算物候阶段（只作农事参考，不参与风险等级计算）
def phenology_stage(month=None):
    """按月份估算物候阶段（2–3 春梢/花蕾、3–4 开花、4–6 幼果/夏梢、
    7–9 果实膨大、9–10 秋梢/转色、11–1 采收/越冬）。"""
    month = month or datetime.now().month
    if month == 2:
        return "春梢/花蕾期"
    if month in (3, 4):
        return "开花期"
    if month in (5, 6):
        return "幼果/夏梢期"
    if month in (7, 8, 9):
        return "果实膨大期"
    if month == 10:
        return "秋梢/转色期"
    return "采收/越冬期"




# 地名 → 经纬度（Open-Meteo Geocoding，限定中国）；失败返回空列表，不抛异常
def geocode(name):
    """地点名转经纬度（Open-Meteo Geocoding），失败返回空列表。"""
    q = (name or "").strip()
    if not q:
        return []
    try:
        r = requests.get("https://geocoding-api.open-meteo.com/v1/search",
                         params={"name": q, "count": 6, "language": "zh",
                                 "countryCode": "CN", "format": "json"},
                         timeout=6)
        if r.status_code != 200:
            return []
        rows = (r.json() or {}).get("results") or []
    except (requests.RequestException, ValueError):
        return []
    out = []
    for item in rows:
        if item.get("latitude") is None or item.get("longitude") is None:
            continue
        out.append({"name": item.get("name") or q,
                    "admin1": item.get("admin1") or "",
                    "country": item.get("country") or "",
                    "latitude": round(float(item["latitude"]), 4),
                    "longitude": round(float(item["longitude"]), 4),
                    "source": "geocode"})
    return out




# 地理编码兜底：让本地模型给候选中心点，并用经纬度范围（15–55N, 70–140E）粗筛中国境内
def ai_geocode(name):
    """地理编码服务查不到时，让模型给一个候选中心点；明确标记为 AI 推测。"""
    from . import llm
    q = (name or "").strip()[:60]
    if not q:
        return []
    try:
        st = llm.status()
        if not st.get("ready"):
            return []
    except Exception:
        return []
    prompt = (
        "你是中国行政区地理助手。根据用户给出的区/县/镇/市名称，给出该地点中心点的经纬度。"
        "如果无法确定具体地点，返回 found=false，不要编造。"
        '只输出 JSON：{"found":true,"name":"广东省汕头市金平区","admin1":"广东省","latitude":23.36,"longitude":116.68}'
    )
    try:
        raw = llm.chat([
            {"role": "system", "content": prompt},
            {"role": "user", "content": q},
        ], temperature=0, max_tokens=180, fmt="json")
        data = json.loads(raw)
        if not isinstance(data, dict) or not data.get("found"):
            return []
        lat = float(data.get("latitude"))
        lon = float(data.get("longitude"))
    except Exception:
        return []
    if not (15 <= lat <= 55 and 70 <= lon <= 140):
        return []
    return [{"name": data.get("name") or q, "admin1": data.get("admin1") or "",
             "country": "中国", "latitude": round(lat, 4), "longitude": round(lon, 4),
             "source": "ai", "note": "AI 推测，请点选后核对"}]


# 缓存键：经纬度各保留 4 位小数（约 11 米精度），把同一地点归并到同一条缓存
def location_key(lat, lon):
    """缓存键：经纬度保留 4 位，格式 "lat,lon"。"""
    return f"{float(lat):.4f},{float(lon):.4f}"


# 取一组风险等级里最高的那个（低 < 中 < 高），用于算“当天等级/整体等级”
def _level_max(levels):
    best = "低"
    for level in levels:
        if LEVEL_ORDER.get(level, 0) > LEVEL_ORDER[best]:
            best = level
    return best


# 安全转数字：None 或非法值都返回 None，避免后面比较时炸掉
def _num(value):
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


# 安全取列表第 index 项：越界/类型不对返回 None（API 字段可能缺失或长度不齐）
def _at(seq, index):
    if not isinstance(seq, list) or index >= len(seq):
        return None
    return seq[index]


# 数字格式化：None 显示“—”，避免页面出现 None
def _fmt_num(value, unit="", digits=1):
    if value is None:
        return "—"
    return f"{value:.{digits}f}{unit}"


# ---------------------------------------------------------------- 位置与缓存
# 位置解析：果园有经纬度就用果园的（定位更准），没有就回落到 .env 里的默认位置
def resolve_location(orchard=None):
    """果园有经纬度则用果园，否则用 .env 的默认位置（新会）。"""
    cfg = current_app.config
    if orchard is not None and orchard.latitude is not None and orchard.longitude is not None:
        name = orchard.name or "果园"
        if orchard.region:
            name = f"{name}（{orchard.region}）"
        return {"name": name, "lat": float(orchard.latitude),
                "lon": float(orchard.longitude), "is_default": False}
    return {"name": cfg.get("WEATHER_DEFAULT_NAME", "广东省江门市新会区"),
            "lat": float(cfg.get("WEATHER_DEFAULT_LAT", 22.4585)),
            "lon": float(cfg.get("WEATHER_DEFAULT_LON", 113.0325)),
            "is_default": True}


# 按缓存键取一条缓存记录（没有返回 None）
def _cache_query(key):
    return WeatherCache.query.filter_by(location_key=key).first()


# 缓存是否新鲜：默认 30 分钟（WEATHER_CACHE_MINUTES），过期就要重新请求
def _is_fresh(row):
    if not row or not row.fetched_at:
        return False
    minutes = int(current_app.config.get("WEATHER_CACHE_MINUTES", 30) or 30)
    return datetime.now() - row.fetched_at < timedelta(minutes=minutes)


# ---------------------------------------------------------------- 外部请求
# 请求 Open-Meteo 并做兜底：先请求“含日均湿度”的版本，部分 API 不认这个字段时
# 自动去掉它重试一次；仍失败才抛 WeatherError
def _fetch_payload(loc):
    """请求 Open-Meteo。任何超时 / 连接错误 / 非 200 / JSON 错误都转成 WeatherError。"""
    cfg = current_app.config
    base = cfg.get("WEATHER_BASE_URL")
    timeout = (3, int(cfg.get("WEATHER_TIMEOUT", 8) or 8))
    days = int(cfg.get("WEATHER_FORECAST_DAYS", 7) or 7)
    daily = ("weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,"
             "precipitation_probability_max,wind_speed_10m_max")
    params = {
        "latitude": loc["lat"], "longitude": loc["lon"],
        "timezone": "Asia/Shanghai", "forecast_days": days,
        "daily": daily + ",relative_humidity_2m_mean",
        "current": "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m",
        # 日均湿度兜底：部分 API 版本没有 relative_humidity_2m_mean
        "hourly": "relative_humidity_2m",
    }

    def _get(p):
        try:
            return requests.get(base, params=p, timeout=timeout)
        except requests.Timeout as exc:
            raise WeatherError("请求超时") from exc
        except requests.RequestException as exc:
            raise WeatherError("网络连接失败") from exc

    resp = _get(params)
    if resp.status_code != 200:
        # 去掉可能不被支持的日均湿度字段重试一次
        fallback = dict(params)
        fallback["daily"] = daily
        resp = _get(fallback)
    if resp.status_code != 200:
        raise WeatherError(f"天气服务返回 HTTP {resp.status_code}")
    try:
        payload = resp.json()
    except ValueError as exc:
        raise WeatherError("天气服务返回的数据不是有效 JSON") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("daily"), dict):
        raise WeatherError("天气服务返回的数据缺少 daily 字段")
    return payload


# ---------------------------------------------------------------- 解析
# 某天的日均湿度：优先用 daily 里的日均值；没有就从 hourly 里筛出当天的值求平均
def _daily_humidity(daily, hourly, date, index):
    value = _num(_at(daily.get("relative_humidity_2m_mean"), index))
    if value is not None:
        return round(value, 1)
    times = hourly.get("time") or []
    values = hourly.get("relative_humidity_2m") or []
    samples = [float(v) for t, v in zip(times, values)
               if isinstance(t, str) and t[:10] == date and _num(v) is not None]
    if samples:
        return round(sum(samples) / len(samples), 1)
    return None


# 原始 JSON → 统一结构：每天的日期/星期/天气/最高最低温/降水/概率/风速/湿度
def parse_payload(payload):
    """把原始 API 响应解析成统一的 days / current 结构（不做影响评估）。"""
    daily = payload.get("daily") or {}
    hourly = payload.get("hourly") or {}
    times = daily.get("time") or []
    days = []
    for index, date in enumerate(times):
        code = _at(daily.get("weather_code"), index)
        try:
            weekday = WEEKDAYS[datetime.strptime(str(date), "%Y-%m-%d").weekday()]
        except (TypeError, ValueError):
            weekday = ""
        days.append({
            "date": str(date),
            "weekday": weekday,
            "code": int(code) if code is not None else None,
            "text": weather_code_text(code),
            "temp_max": _num(_at(daily.get("temperature_2m_max"), index)),
            "temp_min": _num(_at(daily.get("temperature_2m_min"), index)),
            "precip": _num(_at(daily.get("precipitation_sum"), index)),
            "precip_prob": _num(_at(daily.get("precipitation_probability_max"), index)),
            "wind_max": _num(_at(daily.get("wind_speed_10m_max"), index)),
            "humidity": _daily_humidity(daily, hourly, str(date), index),
        })

    cur = payload.get("current") or {}
    current = {
        "temp": _num(cur.get("temperature_2m")),
        "humidity": _num(cur.get("relative_humidity_2m")),
        "wind": _num(cur.get("wind_speed_10m")),
        "code": cur.get("weather_code"),
        "text": weather_code_text(cur.get("weather_code")),
    }
    if current["temp"] is None and days:
        current["temp"] = days[0]["temp_max"]
        current["code"] = days[0]["code"]
        current["text"] = days[0]["text"]
    if current["humidity"] is None and days:
        current["humidity"] = days[0]["humidity"]
    if current["wind"] is None and days:
        current["wind"] = days[0]["wind_max"]
    return days, current


# ---------------------------------------------------------------- 影响评估
# 构造一条风险：type 如“暴雨”，level 低/中/高，detail 是给用户看的依据
def _risk(kind, level, detail):
    return {"type": kind, "level": level, "detail": detail}


# 单日基础规则：暴雨、高温、低温、大风、高湿病害、雷暴，逐条对比 IMPACT_RULES 阈值
def _day_basics(day):
    risks = []
    rules = IMPACT_RULES
    precip = day.get("precip")
    prob = day.get("precip_prob")
    tmax = day.get("temp_max")
    tmin = day.get("temp_min")
    wind = day.get("wind_max")
    humidity = day.get("humidity")
    code = day.get("code")

    if precip is not None:
        rain = rules["rainstorm"]
        if precip >= rain["high_mm"]:
            risks.append(_risk("暴雨", "高", f"日降水 {precip:.1f}mm（≥{rain['high_mm']:g}mm）"))
        elif precip >= rain["mid_mm"]:
            risks.append(_risk("暴雨", "中", f"日降水 {precip:.1f}mm（{rain['mid_mm']:g}–{rain['high_mm']:g}mm）"))
        elif prob is not None and prob >= rain["prob"] and precip >= rain["prob_mm"]:
            risks.append(_risk("暴雨", "中",
                               f"降水概率 {prob:.0f}%（≥{rain['prob']}%）且降水 {precip:.1f}mm"))

    heat = rules["heat"]
    if tmax is not None:
        if tmax >= heat["high_c"]:
            risks.append(_risk("高温", "高", f"最高温 {tmax:.1f}℃（≥{heat['high_c']:g}℃）"))
        elif tmax >= heat["mid_c"]:
            risks.append(_risk("高温", "中", f"最高温 {tmax:.1f}℃（{heat['mid_c']:g}–{heat['high_c']:g}℃）"))

    cold = rules["cold"]
    if tmin is not None:
        if tmin <= cold["high_c"]:
            risks.append(_risk("低温", "高", f"最低温 {tmin:.1f}℃（≤{cold['high_c']:g}℃）"))
        elif tmin <= cold["mid_c"]:
            risks.append(_risk("低温", "中", f"最低温 {tmin:.1f}℃（{cold['high_c']:g}–{cold['mid_c']:g}℃）"))

    wind_rule = rules["wind"]
    if wind is not None:
        if wind >= wind_rule["high_kmh"]:
            risks.append(_risk("大风", "高", f"最大风速 {wind:.1f}km/h（≥{wind_rule['high_kmh']:g}）"))
        elif wind >= wind_rule["mid_kmh"]:
            risks.append(_risk("大风", "中",
                               f"最大风速 {wind:.1f}km/h（{wind_rule['mid_kmh']:g}–{wind_rule['high_kmh']:g}）"))

    humid = rules["humidity_disease"]
    if (humidity is not None and tmax is not None and tmin is not None and precip):
        avg_temp = (tmax + tmin) / 2
        if humidity >= humid["humidity"] and humid["temp_low"] <= avg_temp <= humid["temp_high"]:
            risks.append(_risk("高湿病害", "中",
                               f"日均湿度 {humidity:.0f}%（≥{humid['humidity']:g}%）、"
                               f"均温 {avg_temp:.1f}℃、有降水"))

    if code is not None and int(code) in rules["thunder"]["codes"]:
        risks.append(_risk("雷暴", "中", f"天气现象 {weather_code_text(code)}（代码 {int(code)}）"))
    return risks


# 连续阴雨：连续 N 天（默认 3）降水 ≥1mm 记一条；其中某天 ≥25mm 升为高风险
def _rainy_streak_risks(days):
    """连续 3 天降水 ≥1mm → 中；窗口内任一天 ≥25mm → 高。"""
    rules = IMPACT_RULES["rainy_streak"]
    span = int(rules["days"])
    result = {}
    for start in range(0, max(0, len(days) - span + 1)):
        window = days[start:start + span]
        values = [d.get("precip") for d in window]
        if any(v is None for v in values):
            continue
        if all(v >= rules["min_mm"] for v in values):
            level = "高" if any(v >= rules["high_mm"] for v in values) else "中"
            detail = (f"{window[0]['date']}–{window[-1]['date']} 连续 {span} 天降水 "
                      + "/".join(f"{v:.1f}" for v in values) + "mm")
            for day in window:
                result.setdefault(day["date"], []).append(_risk("连续阴雨", level, detail))
    return result


# 干旱：整段预报期总降水 <5mm 且最高温 ≥30℃ 时判“中”；更极端时判“高”
def _drought_risk(days):
    rule = IMPACT_RULES["drought"]
    values = [d.get("precip") for d in days]
    temps = [d.get("temp_max") for d in days]
    if not days or any(v is None for v in values) or any(t is None for t in temps):
        return None
    total = sum(values)
    hot = max(temps)
    if total < rule["total_mm"] and hot >= rule["hot_c"]:
        return _risk("干旱", "中",
                     f"未来 {len(days)} 天累计降水 {total:.1f}mm（<{rule['total_mm']:g}mm），"
                     f"最高温 {hot:.1f}℃（≥{rule['hot_c']:g}℃）")
    return None


# 风险引擎主函数：逐天算风险 → 合并同类同等级 → 取最高等级 → 汇总成一段话
def assess_impact(days, orchard=None):
    """按规则评估整周与逐日风险，返回整体等级、高风险天数、条目与物候阶段。"""
    streak = _rainy_streak_risks(days)
    all_risks = []
    per_day = []
    for day in days:
        risks = _day_basics(day) + streak.get(day["date"], [])
        level = _level_max([r["level"] for r in risks]) if risks else "低"
        day["impact"] = {"level": level, "items": [f"{r['type']}：{r['detail']}" for r in risks]}
        per_day.append(level)
        all_risks.extend(risks)

    drought = _drought_risk(days)
    if drought:
        all_risks.append(drought)

    # 同类型同等级合并，保留具体数值
    merged = {}
    for risk in all_risks:
        key = (risk["type"], risk["level"])
        item = merged.setdefault(key, {"type": risk["type"], "level": risk["level"],
                                       "details": [], "advice": RISK_ADVICE.get(risk["type"], [])})
        if risk["detail"] not in item["details"]:
            item["details"].append(risk["detail"])
    items = []
    for item in merged.values():
        item["detail"] = "；".join(item["details"][:4])
        items.append(item)
    items.sort(key=lambda x: (-LEVEL_ORDER.get(x["level"], 0), x["type"]))

    overall = _level_max([i["level"] for i in items]) if items else "低"
    high_days = sum(1 for level in per_day if level == "高")
    stage = phenology_stage()
    if items:
        names = "、".join(sorted({i["type"] for i in items}))
        summary = f"未来 {len(days)} 天整体风险：{overall}；涉及{names}；其中高风险 {high_days} 天。"
    else:
        summary = f"未来 {len(days)} 天暂未触发风险规则，整体风险：低。"
    summary += f" 当前物候阶段：{stage}（按月份估算）。"
    return {"level": overall, "high_days": high_days, "items": items,
            "stage": stage, "summary": summary,
            "days": per_day,
            "disclaimer": DISCLAIMER}


# ---------------------------------------------------------------- 对外接口


# 把预报翻译成“今天能不能下地”：雨/概率/风/高温/低温五类条件，
# 输出 tone（good/caution/bad）+ label（宜/慎/停）+ 建议做的事
def build_work_windows(days, limit=3):
    """把预报翻译成“今天能不能下地、先干什么”的作业窗口。"""
    windows = []
    good_tasks = [
        ["适合巡园、采样、记录病虫点", "可安排修剪或补植；喷药避开正午"],
        ["适合喷药、施肥；选清晨或傍晚", "检查滴灌、排水和树盘覆盖"],
        ["适合采收前准备、分级预检", "整理巡检影像和批次记录"],
    ]
    for index, day in enumerate((days or [])[:limit]):
        rain = _num(day.get("precip")) or 0
        prob = _num(day.get("precip_prob")) or 0
        wind = _num(day.get("wind_max")) or 0
        tmax = _num(day.get("temp_max"))
        tmin = _num(day.get("temp_min"))
        tone, label = "good", "宜"
        reasons, tasks = [], []

        if rain >= 25 or prob >= 80:
            tone, label = "bad", "停"
            reasons.append(f"降水 {rain:.1f}mm、概率 {prob:.0f}%")
            tasks.append("暂缓喷药、采收和无人机作业")
            tasks.append("先检查低洼地块排水，避免积水烂根")
        elif rain >= 5 or prob >= 50:
            tone, label = "caution", "慎"
            reasons.append(f"降水 {rain:.1f}mm、概率 {prob:.0f}%")
            tasks.append("把喷药、采收改到雨前或雨后空档")
            tasks.append("巡园先看排水和病害易发点")
        elif prob >= 40:
            tone, label = "caution", "慎"
            reasons.append(f"降水概率 {prob:.0f}%")
            tasks.append("喷药/施肥前再看一次雷达，优先巡园、修剪")
            tasks.append("把采收、打药安排到雨前或雨后空档")

        if wind >= 38:
            tone, label = "bad", "停"
            reasons.append(f"阵风 {wind:.0f}km/h")
            tasks.append("停止喷药和无人机作业，避免药液飘移")
        elif wind >= 22 and tone == "good":
            tone, label = "caution", "慎"
            reasons.append(f"风速 {wind:.0f}km/h")
            tasks.append("喷药选清晨/傍晚风小时段，压低喷头")

        if tmax is not None and tmax >= 35:
            if tone == "good":
                tone, label = "caution", "慎"
            reasons.append(f"最高温 {tmax:.0f}℃")
            tasks.append("避开 11:00–15:00，早晚灌溉、巡园")
        if tmin is not None and tmin <= 5:
            if tone == "good":
                tone, label = "caution", "慎"
            reasons.append(f"最低温 {tmin:.0f}℃")
            tasks.append("幼树、新梢注意防寒，检查覆盖和熏烟准备")

        if not tasks:
            tasks = good_tasks[index % len(good_tasks)][:]
            reasons.append(f"风速 {wind:.0f}km/h、降水概率 {prob:.0f}%")

        if not reasons:
            reasons.append("天气条件平稳")

        windows.append({
            "date": day.get("date", ""),
            "weekday": day.get("weekday", ""),
            "text": day.get("text", ""),
            "tone": tone,
            "label": label,
            "headline": ("适合下地" if tone == "good" else
                         "可以干，避开风险时段" if tone == "caution" else "不建议作业"),
            "tasks": tasks[:3],
            "reason": "；".join(reasons[:3]),
        })
    return windows


# 给每个巡检计划挑更优日期：
#   当天“宜” → 按计划执行，不给建议；
#   当天“停/慎” → 往后找第一个“宜”的日子推荐；找不到就提示“关注天气/改人工”
def plan_schedule(plans, days):
    """给待执行计划挑一个更适合作业的日期；只做规则推荐，不冒充最优算法。"""
    windows = build_work_windows(days, limit=len(days or []))
    by_date = {w["date"]: w for w in windows}
    for entry in plans:
        planned = entry["planned_date"].isoformat()
        current = by_date.get(planned)
        entry["window"] = current
        entry["better"] = None
        if not current:
            entry["work_advice"] = "超出天气预报范围"
            continue
        if current["tone"] == "good":
            entry["work_advice"] = "按计划执行"
            continue
        later = [w for w in windows if w["date"] >= planned and w["tone"] == "good"]
        if later:
            entry["better"] = later[0]
            entry["work_advice"] = f"建议改到 {later[0]['weekday']} {later[0]['date'][5:]}（宜）"
        else:
            entry["work_advice"] = "未来 7 天没有更优窗口，建议关注天气或改人工巡园"
    return plans


# 把“原始响应 + 位置 + 时间”组装成页面/接口统一的返回结构（成功结果）
def _result_from_payload(payload, location, fetched_at, stale, error=None):
    days, current = parse_payload(payload)
    impact = assess_impact(days, None)
    stamp = fetched_at.strftime("%Y-%m-%d %H:%M") if fetched_at else None
    return {
        "ok": True,
        "source": SOURCE_NOTE,
        "provider": current_app.config.get("WEATHER_PROVIDER", "open-meteo"),
        "location": location,
        "current": current,
        "days": days,
        "impact": impact,
        "work_windows": build_work_windows(days),
        "fetched_at": stamp,
        "stale": bool(stale),
        "error": error,
        "cache_state": "stale" if stale else "fresh",
        "disclaimer": DISCLAIMER,
    }


# 失败结果：ok=False + 明确 error，页面据此显示“暂不可用”，绝不编造天气
def _fail_result(location, error):
    return {"ok": False, "source": SOURCE_NOTE, "location": location, "current": None,
            "days": [], "impact": None, "fetched_at": None, "stale": False,
            "error": error, "cache_state": "miss", "disclaimer": DISCLAIMER}


# 对外主入口：缓存有效直接返回；force 时跳过缓存（但有 60 秒节流）；
# 请求失败 → 有旧缓存就返回旧数据并标 stale，没有就返回失败结果
def get_forecast(orchard=None, force=False):
    """获取 7 天预报。优先缓存；force 时 60 秒内不重复请求；失败返回旧缓存并标记 stale。"""
    location = resolve_location(orchard)
    if not current_app.config.get("WEATHER_ENABLED", True):
        return _fail_result(location, "天气预警已在配置中关闭（WEATHER_ENABLED=0）")

    key = location_key(location["lat"], location["lon"])
    cache = _cache_query(key)
    now = datetime.now()

    if cache and not force and _is_fresh(cache):
        return _result_from_payload(cache.payload, location, cache.fetched_at, False)

    if force and cache and cache.fetched_at and \
            (now - cache.fetched_at) < timedelta(seconds=STALE_REFRESH_SECONDS):
        # 连点刷新：60 秒内直接复用上一次结果
        return _result_from_payload(cache.payload, location, cache.fetched_at, False)

    try:
        payload = _fetch_payload(location)
    except WeatherError as exc:
        if cache:
            return _result_from_payload(cache.payload, location, cache.fetched_at, True,
                                        f"{UNAVAILABLE}（{exc}），以下为缓存数据")
        return _fail_result(location, f"{UNAVAILABLE}（{exc}）")

    if cache:
        cache.payload = payload
        cache.location_name = location["name"]
        cache.latitude, cache.longitude = location["lat"], location["lon"]
        cache.fetched_at = now
        cache.provider = current_app.config.get("WEATHER_PROVIDER", "open-meteo")
    else:
        cache = WeatherCache(location_key=key, location_name=location["name"],
                             latitude=location["lat"], longitude=location["lon"],
                             provider=current_app.config.get("WEATHER_PROVIDER", "open-meteo"),
                             payload=payload, fetched_at=now)
        db.session.add(cache)
    db.session.commit()
    return _result_from_payload(payload, location, now, False)


# 只读缓存（驾驶舱用）：只查库+算风险，**不发任何网络请求**，保证首页秒开
def peek_cache(orchard=None):
    """只读缓存（驾驶舱用），绝不发起网络请求。"""
    location = resolve_location(orchard)
    cache = _cache_query(location_key(location["lat"], location["lon"]))
    if not cache:
        return {"ok": False, "location": location, "days": [], "impact": None,
                "fetched_at": None, "stale": False, "error": "暂无天气缓存"}
    days, current = parse_payload(cache.payload or {})
    impact = assess_impact(days, orchard)
    return {"ok": True, "location": location, "days": days, "current": current,
            "impact": impact, "work_windows": build_work_windows(days),
            "fetched_at": cache.fetched_at.strftime("%Y-%m-%d %H:%M") if cache.fetched_at else None,
            "stale": not _is_fresh(cache), "error": None}
