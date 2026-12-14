"""天气预警：解析、缓存、降级、规则边界与访问控制（全部使用 mock，不访问真实网络）。"""
from datetime import date, datetime, timedelta

import pytest
import requests

from app import create_app
from app.config import TestConfig
from app.extensions import db
from app.models import Orchard, WeatherCache
from app.services import weather


# ---------------------------------------------------------------- 测试数据
def make_payload(days=7, start=None, humidity_mean=True, precip=0.0, tmax=30.0, tmin=20.0,
                 wind=10.0, humidity=70.0, code=0):
    start = start or date(2026, 11, 24)
    dates = [(start + timedelta(days=i)).isoformat() for i in range(days)]
    daily = {
        "time": dates,
        "weather_code": [code] * days,
        "temperature_2m_max": [tmax] * days,
        "temperature_2m_min": [tmin] * days,
        "precipitation_sum": [precip] * days,
        "precipitation_probability_max": [10] * days,
        "wind_speed_10m_max": [wind] * days,
        "relative_humidity_2m_mean": [humidity] * days,
    }
    if not humidity_mean:
        daily.pop("relative_humidity_2m_mean")
    payload = {
        "latitude": 22.45,
        "longitude": 113.03,
        "current": {"temperature_2m": 26.4, "relative_humidity_2m": 72,
                    "weather_code": 2, "wind_speed_10m": 8.5},
        "daily": daily,
        "hourly": {"time": [f"{d}T{h:02d}:00" for d in dates for h in range(0, 24, 6)],
                   "relative_humidity_2m": [humidity - 4] * (days * 6)},
    }
    return payload


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def json(self):
        return self._payload


def install_fake(monkeypatch, payload=None, error=None, calls=None):
    calls = calls if calls is not None else []

    def fake_get(url, params=None, timeout=None):
        calls.append({"url": url, "params": params, "timeout": timeout})
        if error is not None:
            raise error
        return FakeResponse(payload)

    monkeypatch.setattr(weather.requests, "get", fake_get)
    return calls


# ---------------------------------------------------------------- fixtures
@pytest.fixture()
def wapp(tmp_path):
    app = create_app(TestConfig, AUTH_ENABLED=True,
                     STORAGE_DIR=tmp_path / "storage",
                     MODEL_PATH=str(tmp_path / "no_model.pt"),
                     WEATHER_BASE_URL="https://weather.invalid/forecast")
    yield app
    with app.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def c(wapp):
    return wapp.test_client()


def login(c, username="admin", password="admin123"):
    return c.post("/login", data={"username": username, "password": password})


def api(c, **params):
    response = c.get("/weather/api", query_string=params)
    return response, response.get_json()


# ---------------------------------------------------------------- 解析
def test_parse_seven_days_and_fields(wapp, c, monkeypatch):
    calls = install_fake(monkeypatch, make_payload())
    login(c)
    response, data = api(c)
    assert response.status_code == 200
    assert data["ok"] is True
    assert len(data["days"]) == 7
    for key in ("date", "weekday", "code", "text", "temp_max", "temp_min", "precip",
                "precip_prob", "wind_max", "humidity", "impact"):
        assert key in data["days"][0]
    assert data["days"][0]["text"] == "晴"
    assert data["location"]["name"] == "广东省江门市新会区"
    assert data["location"]["is_default"] is True
    assert data["current"]["temp"] == pytest.approx(26.4)
    assert data["fetched_at"]
    assert "Open-Meteo" in data["source"]
    assert data["impact"]["stage"]
    # 请求参数符合约定
    assert calls[0]["params"]["forecast_days"] == 7
    assert calls[0]["timeout"][0] == 3
    assert calls[0]["params"]["timezone"] == "Asia/Shanghai"
    assert calls[0]["params"]["daily"].startswith("weather_code")


def test_humidity_falls_back_to_hourly(wapp, c, monkeypatch):
    install_fake(monkeypatch, make_payload(humidity_mean=False, humidity=80))
    login(c)
    _, data = api(c)
    assert data["days"][0]["humidity"] == pytest.approx(76.0)  # 80-4 的日均


def test_weather_code_text():
    assert weather.weather_code_text(0) == "晴"
    assert weather.weather_code_text(65) == "大雨"
    assert weather.weather_code_text(95) == "雷暴"
    assert weather.weather_code_text(99) == "雷暴伴冰雹（强）"
    assert weather.weather_code_text(12345) == "未知"
    assert weather.weather_code_text(None) == "未知"


# ---------------------------------------------------------------- 缓存
def test_orchard_coordinates_override_default(wapp, c, monkeypatch):
    with wapp.app_context():
        geo = Orchard(code="GEO-1", name="坐标果园", region="新会",
                      latitude=22.1, longitude=113.2)
        plain = Orchard(code="GEO-2", name="无坐标果园")
        db.session.add_all([geo, plain])
        db.session.commit()
        geo_id, plain_id = geo.id, plain.id
    calls = install_fake(monkeypatch, make_payload())
    login(c)
    _, data = api(c, orchard_id=str(geo_id))
    assert data["location"]["name"].startswith("坐标果园")
    assert data["location"]["is_default"] is False
    assert data["location"]["lat"] == pytest.approx(22.1)
    assert calls[0]["params"]["latitude"] == pytest.approx(22.1)
    assert calls[0]["params"]["longitude"] == pytest.approx(113.2)
    _, data2 = api(c, orchard_id=str(plain_id))
    assert data2["location"]["is_default"] is True
    assert data2["location"]["lat"] == pytest.approx(22.4585)


def test_cache_hit_skips_second_request(wapp, c, monkeypatch):
    calls = install_fake(monkeypatch, make_payload())
    login(c)
    api(c)
    api(c)
    assert len(calls) == 1
    with wapp.app_context():
        assert WeatherCache.query.count() == 1


def test_expired_cache_refetches(wapp, c, monkeypatch):
    calls = install_fake(monkeypatch, make_payload())
    login(c)
    api(c)
    with wapp.app_context():
        row = WeatherCache.query.first()
        row.fetched_at = datetime.now() - timedelta(hours=3)
        db.session.commit()
    api(c)
    assert len(calls) == 2


def test_force_refresh_reuses_within_60_seconds(wapp, c, monkeypatch):
    calls = install_fake(monkeypatch, make_payload())
    login(c)
    c.post("/weather/refresh", data={})
    c.post("/weather/refresh", data={})
    assert len(calls) == 1


# ---------------------------------------------------------------- 网络异常
def test_network_error_without_cache(wapp, c, monkeypatch):
    install_fake(monkeypatch, error=requests.ConnectionError("boom"))
    login(c)
    response, data = api(c)
    assert response.status_code == 200
    assert data["ok"] is False and data["days"] == []
    assert "暂不可用" in data["error"]
    assert "检查网络" in data["error"]


def test_network_error_with_stale_cache(wapp, c, monkeypatch):
    install_fake(monkeypatch, make_payload())
    login(c)
    api(c)
    with wapp.app_context():
        row = WeatherCache.query.first()
        row.fetched_at = datetime.now() - timedelta(hours=5)
        db.session.commit()
    install_fake(monkeypatch, error=requests.Timeout("slow"))
    _, data = api(c)
    assert data["ok"] is True
    assert data["stale"] is True
    assert len(data["days"]) == 7
    assert "缓存" in data["error"]


def test_non_200_and_bad_json_are_handled(wapp, c, monkeypatch):
    def bad_status(url, params=None, timeout=None):
        return FakeResponse({}, status_code=503)

    monkeypatch.setattr(weather.requests, "get", bad_status)
    login(c)
    _, data = api(c)
    assert data["ok"] is False
    assert "503" in data["error"]

    class BadJson:
        status_code = 200

        def json(self):
            raise ValueError("not json")

    monkeypatch.setattr(weather.requests, "get", lambda *a, **k: BadJson())
    _, data = api(c)
    assert data["ok"] is False


# ---------------------------------------------------------------- 规则边界
def make_day(day="2026-11-24", **kw):
    base = {"date": day, "weekday": "周二", "code": 0, "text": "晴",
            "temp_max": 26.0, "temp_min": 18.0, "precip": 0.0,
            "precip_prob": 0.0, "wind_max": 10.0, "humidity": 70.0}
    assert not ({"tmax", "tmin", "wind"} & set(kw)), "请使用 temp_max / temp_min / wind_max"
    base.update(kw)
    return base


def items_of(impact, risk_type):
    return [i for i in impact["items"] if i["type"] == risk_type]


@pytest.mark.parametrize("precip,expected", [(24.9, "中"), (25.0, "高")])
def test_rainstorm_boundary(precip, expected):
    impact = weather.assess_impact([make_day(precip=precip)])
    found = items_of(impact, "暴雨")
    assert found and found[0]["level"] == expected
    assert f"{precip}" in found[0]["detail"]


@pytest.mark.parametrize("tmax,expected", [(34.9, "中"), (35.0, "高")])
def test_heat_boundary(tmax, expected):
    impact = weather.assess_impact([make_day(temp_max=tmax, precip=8.0)])
    found = items_of(impact, "高温")
    assert found and found[0]["level"] == expected


@pytest.mark.parametrize("tmin,expected", [(4.9, "高"), (5.1, "中"), (8.1, None)])
def test_cold_boundary(tmin, expected):
    impact = weather.assess_impact([make_day(temp_min=tmin, precip=8.0)])
    found = items_of(impact, "低温")
    if expected is None:
        assert not found
    else:
        assert found and found[0]["level"] == expected


@pytest.mark.parametrize("wind,expected", [(38.9, None), (39.0, "中"), (62.0, "高")])
def test_wind_boundary(wind, expected):
    impact = weather.assess_impact([make_day(wind_max=wind, precip=8.0)])
    found = items_of(impact, "大风")
    if expected is None:
        assert not found
    else:
        assert found and found[0]["level"] == expected


@pytest.mark.parametrize("humidity,expected", [(89.0, None), (90.0, "中")])
def test_humidity_disease_boundary(humidity, expected):
    impact = weather.assess_impact([make_day(humidity=humidity, temp_max=28.0, temp_min=22.0,
                                             precip=8.0)])
    found = items_of(impact, "高湿病害")
    if expected is None:
        assert not found
    else:
        assert found and found[0]["level"] == expected


def test_consecutive_rain_three_days():
    days = [make_day(f"2026-11-2{i}", precip=p) for i, p in ((4, 1.0), (5, 2.0), (6, 3.0))]
    impact = weather.assess_impact(days)
    found = items_of(impact, "连续阴雨")
    assert found and found[0]["level"] == "中"
    assert all(d["impact"]["level"] == "中" for d in days)


def test_consecutive_rain_with_heavy_day_is_high():
    days = [make_day(f"2026-11-2{i}", precip=p) for i, p in ((4, 26.0), (5, 2.0), (6, 3.0))]
    impact = weather.assess_impact(days)
    found = items_of(impact, "连续阴雨")
    assert found and found[0]["level"] == "高"


def test_drought_rule():
    days = [make_day(f"2026-11-2{i}", precip=0.0, temp_max=31.0) for i in range(4, 8)]
    impact = weather.assess_impact(days)
    assert items_of(impact, "干旱")


def test_thunderstorm_rule():
    impact = weather.assess_impact([make_day(code=95, precip=8.0)])
    assert items_of(impact, "雷暴")


def test_phenology_months():
    assert weather.phenology_stage(2) == "春梢/花蕾期"
    assert weather.phenology_stage(4) == "开花期"
    assert weather.phenology_stage(5) == "幼果/夏梢期"
    assert weather.phenology_stage(8) == "果实膨大期"
    assert weather.phenology_stage(10) == "秋梢/转色期"
    assert weather.phenology_stage(12) == "采收/越冬期"


# ---------------------------------------------------------------- 访问控制与错误码
def test_login_required(c):
    response = c.get("/weather/")
    assert response.status_code == 302 and "/login" in response.headers["Location"]
    assert c.get("/weather/api").status_code == 401


def test_work_windows_turn_forecast_into_actions():
    days = [
        {"date": "2026-11-26", "weekday": "周四", "text": "晴", "precip": 0.0,
         "precip_prob": 5, "wind_max": 8.0, "temp_max": 28.0, "temp_min": 18.0},
        {"date": "2026-11-27", "weekday": "周五", "text": "暴雨", "precip": 32.0,
         "precip_prob": 90, "wind_max": 12.0, "temp_max": 26.0, "temp_min": 20.0},
        {"date": "2026-11-28", "weekday": "周六", "text": "大风", "precip": 0.0,
         "precip_prob": 10, "wind_max": 42.0, "temp_max": 29.0, "temp_min": 19.0},
    ]
    windows = weather.build_work_windows(days)
    assert [w["tone"] for w in windows] == ["good", "bad", "bad"]
    assert windows[0]["tasks"] and "巡园" in windows[0]["tasks"][0]
    assert "排水" in " ".join(windows[1]["tasks"])
    assert "无人机" in " ".join(windows[2]["tasks"])


def test_geocode_returns_coordinates(monkeypatch):
    class FakeResponse:
        status_code = 200
        def json(self):
            return {"results": [{"name": "新会区", "admin1": "广东省", "country": "中国",
                                 "latitude": 22.4585, "longitude": 113.0325}]}
    monkeypatch.setattr(weather.requests, "get", lambda *a, **k: FakeResponse())
    rows = weather.geocode("新会")
    assert rows[0]["name"] == "新会区"
    assert rows[0]["latitude"] == 22.4585 and rows[0]["longitude"] == 113.0325


def test_ai_geocode_fallback(monkeypatch):
    from app.services import llm
    monkeypatch.setattr(llm, "status", lambda: {"ready": True, "model": "m", "enabled": True,
                                                "detail": ""})
    monkeypatch.setattr(llm, "chat", lambda *a, **k: '{"found":true,"name":"金平区",'
                                                    '"admin1":"广东省","latitude":23.36,'
                                                    '"longitude":116.68}')
    rows = weather.ai_geocode("金平区")
    assert rows[0]["name"] == "金平区" and rows[0]["source"] == "ai"
    assert rows[0]["latitude"] == 23.36 and rows[0]["longitude"] == 116.68


def test_plan_schedule_moves_to_good_window():
    days = [
        {"date": "2026-11-26", "weekday": "周四", "precip": 0.0, "precip_prob": 5,
         "wind_max": 8.0, "temp_max": 28.0, "temp_min": 18.0},
        {"date": "2026-11-27", "weekday": "周五", "precip": 30.0, "precip_prob": 90,
         "wind_max": 10.0, "temp_max": 26.0, "temp_min": 20.0},
        {"date": "2026-11-28", "weekday": "周六", "precip": 0.0, "precip_prob": 5,
         "wind_max": 7.0, "temp_max": 27.0, "temp_min": 18.0},
    ]
    entry = {"planned_date": date(2026, 11, 27)}
    weather.plan_schedule([entry], days)
    assert entry["window"]["tone"] == "bad"
    assert entry["better"]["date"] == "2026-11-28"
    assert "改到" in entry["work_advice"]


def test_weather_page_after_login(wapp, c, monkeypatch):
    install_fake(monkeypatch, make_payload())
    login(c)
    response = c.get("/weather/")
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "天气预警" in html and "数据来源" in html
    assert "农事建议" in html


def test_normal_user_can_view_weather(wapp, c, monkeypatch):
    from app.models import User
    from app.services.security import hash_password
    with wapp.app_context():
        db.session.add(User(username="worker", password_hash=hash_password("Worker123"),
                            display_name="巡检员", role="普通用户"))
        db.session.commit()
    install_fake(monkeypatch, make_payload())
    login(c, "worker", "Worker123")
    assert c.get("/weather/").status_code == 200
    assert c.get("/weather/api").status_code == 200


def test_bad_orchard_id(wapp, c, monkeypatch):
    install_fake(monkeypatch, make_payload())
    login(c)
    assert c.get("/weather/api", query_string={"orchard_id": "abc"}).status_code == 400
    assert c.get("/weather/api", query_string={"orchard_id": "99999"}).status_code == 404
    assert c.get("/weather/", query_string={"orchard_id": "abc"}).status_code == 400


def test_dashboard_uses_cache_only(wapp, c, monkeypatch):
    calls = install_fake(monkeypatch, make_payload())
    login(c)
    # 没有缓存时驾驶舱不发请求
    response = c.get("/dashboard")
    assert response.status_code == 200
    assert "打开天气预警获取预报" in response.get_data(as_text=True)
    assert calls == []
    # 天气页取到缓存后，驾驶舱显示 3 天小卡
    c.get("/weather/")
    before = len(calls)
    response = c.get("/dashboard")
    assert "未来 3 天天气与风险" in response.get_data(as_text=True)
    assert len(calls) == before
