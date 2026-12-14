"""注册、角色权限与管理员用户管理（AUTH_ENABLED=True 的独立 app）。"""
import re

import pytest

from app import create_app
from app.config import TestConfig
from app.extensions import db
from app.models import ROLE_ADMIN, ROLE_USER, User
from app.routes import admin as admin_routes
from app.services import security


@pytest.fixture()
def rapp(tmp_path):
    app = create_app(TestConfig, AUTH_ENABLED=True, WEATHER_ENABLED=False,
                     STORAGE_DIR=tmp_path / "storage",
                     MODEL_PATH=str(tmp_path / "no_model.pt"))
    yield app
    with app.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def c(rapp):
    return rapp.test_client()


def register(c, username="worker", password="Worker123", confirm=None, display_name="",
             role=None):
    data = {"username": username, "password": password,
            "confirm_password": password if confirm is None else confirm,
            "display_name": display_name}
    if role:
        data["role"] = role
    return c.post("/register", data=data)


def login(c, username="admin", password="admin123"):
    return c.post("/login", data={"username": username, "password": password})


def get_user(rapp, username):
    with rapp.app_context():
        return User.query.filter_by(username=username).first()


# ---------------------------------------------------------------- 注册
def test_register_creates_normal_user(rapp, c):
    response = register(c, "newuser", "Newpass123", display_name="新用户")
    assert response.status_code == 302 and response.headers["Location"].endswith("/dashboard")
    user = get_user(rapp, "newuser")
    assert user is not None
    assert user.role == ROLE_USER
    assert user.display_name == "新用户"
    assert user.is_active is True
    assert user.must_change_password is False
    assert user.password_hash.startswith("pbkdf2:")
    assert user.password_hash != "Newpass123"
    with rapp.app_context():
        assert security.verify_password(user, "Newpass123")
    # 注册后自动登录
    assert c.get("/dashboard").status_code == 200


def test_register_ignores_privilege_field(rapp, c):
    register(c, "hacker", "Hacker123", role=ROLE_ADMIN)
    with rapp.app_context():
        user = User.query.filter_by(username="hacker").one()
        assert user.role == ROLE_USER


@pytest.mark.parametrize("username,password,confirm,expected", [
    ("worker", "123", None, "至少"),
    ("worker", "Worker123", "Worker456", "不一致"),
    ("ab", "Worker123", None, "3–20"),
    ("bad name!", "Worker123", None, "3–20"),
])
def test_register_validation(rapp, c, username, password, confirm, expected):
    response = register(c, username, password, confirm=confirm)
    assert response.status_code == 400
    assert expected in response.get_data(as_text=True)
    with rapp.app_context():
        assert User.query.filter_by(username=username).first() is None


def test_register_duplicate_username_case_insensitive(rapp, c):
    register(c, "WorkerOne", "Worker123")
    c.post("/logout")
    response = register(c, "workerone", "Worker123")
    assert response.status_code == 400
    assert "已被注册" in response.get_data(as_text=True)
    with rapp.app_context():
        assert User.query.filter_by(username="workerone").count() == 0


def test_register_page_and_login_link(rapp, c):
    html = c.get("/register").get_data(as_text=True)
    assert "注册" in html and "确认密码" in html
    assert "注册普通用户" in c.get("/login").get_data(as_text=True)


def test_logout_then_login_with_new_password(c):
    register(c, "worker", "Worker123")
    c.post("/logout")
    assert login(c, "worker", "Worker123").status_code == 302
    assert c.get("/dashboard").status_code == 200
    c.post("/logout")
    response = login(c, "worker", "wrongpass")
    assert "用户名或密码错误" in response.get_data(as_text=True)


# ---------------------------------------------------------------- 普通用户权限
def test_normal_user_page_permissions(rapp, c):
    register(c, "worker", "Worker123")
    assert c.get("/dashboard").status_code == 200
    assert c.get("/weather/").status_code == 200
    assert c.get("/images/upload").status_code == 200
    assert c.get("/images/").status_code == 200
    assert c.get("/results/").status_code == 200
    assert c.get("/reports/").status_code == 200
    for path in ("/orchards/new", "/plans/new", "/yields/new", "/harvest/new",
                 "/database/", "/admin/users", "/admin/users/new"):
        response = c.get(path)
        assert response.status_code == 403, path
        assert "当前账号无此操作权限" in response.get_data(as_text=True)
    # 直接 POST 也拦截，且不产生数据
    response = c.post("/orchards/new", data={"code": "X-1", "name": "偷偷建园"})
    assert response.status_code == 403
    with rapp.app_context():
        from app.models import Orchard
        assert Orchard.query.count() == 0


def test_normal_user_nav_hides_admin_menu(rapp, c):
    register(c, "worker", "Worker123")
    html = c.get("/dashboard").get_data(as_text=True)
    assert "数据浏览" not in html
    assert "用户管理" not in html
    assert "天气预警" in html
    assert "普通用户" in html


def test_normal_user_weather_api_allowed(rapp, c, monkeypatch):
    from app.services import weather
    monkeypatch.setattr(weather.requests, "get",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no network")))
    register(c, "worker", "Worker123")
    response = c.get("/weather/api")
    assert response.status_code == 200


# ---------------------------------------------------------------- 管理员
def test_admin_can_set_orchard_coordinates(rapp, c):
    login(c)
    response = c.post("/orchards/new", data={
        "code": "GEO-1", "name": "坐标果园", "latitude": "22.4585",
        "longitude": "113.0325", "expected_trees": "120"})
    assert response.status_code == 302
    with rapp.app_context():
        from app.models import Orchard
        orchard = Orchard.query.filter_by(code="GEO-1").one()
        assert orchard.latitude == pytest.approx(22.4585)
        assert orchard.longitude == pytest.approx(113.0325)


def test_admin_can_access_all_pages(c):
    login(c)
    for path in ("/admin/users", "/admin/users/new", "/database/", "/orchards/new",
                 "/plans/new", "/yields/new", "/harvest/new", "/weather/"):
        assert c.get(path).status_code == 200, path
    html = c.get("/dashboard").get_data(as_text=True)
    assert "数据浏览" in html and "用户管理" in html


def test_admin_create_edit_disable_and_reset(rapp, c):
    login(c)
    response = c.post("/admin/users/new", data={
        "username": "clerk", "display_name": "录入员", "role": ROLE_USER,
        "password": "Clerk123"})
    assert response.status_code == 302
    user = get_user(rapp, "clerk")
    assert user is not None and user.role == ROLE_USER
    assert user.must_change_password is True
    old_hash = user.password_hash

    # 改显示名与角色
    response = c.post(f"/admin/users/{user.id}/edit", data={
        "display_name": "主管", "role": ROLE_ADMIN, "is_active": "1"})
    assert response.status_code == 302
    with rapp.app_context():
        updated = db.session.get(User, user.id)
        assert updated.display_name == "主管"
        assert updated.role == ROLE_ADMIN
        assert updated.is_active is True

    # 重置密码：临时密码只显示一次
    response = c.post(f"/admin/users/{user.id}/reset-password", follow_redirects=True)
    html = response.get_data(as_text=True)
    assert "临时密码" in html
    match = re.search(r"临时密码：(\S+?)（", html)
    assert match, html
    temp = match.group(1)
    with rapp.app_context():
        user = db.session.get(User, user.id)
        assert user.password_hash != old_hash
        assert user.must_change_password is True
        assert security.verify_password(user, temp)

    # 禁用后不能登录
    c.post(f"/admin/users/{user.id}/toggle")
    with rapp.app_context():
        assert db.session.get(User, user.id).is_active is False
    c.post("/logout")
    response = login(c, "clerk", temp)
    assert "用户名或密码错误" in response.get_data(as_text=True)


def test_admin_cannot_disable_self(rapp, c):
    login(c)
    admin = get_user(rapp, "admin")
    response = c.post(f"/admin/users/{admin.id}/toggle", follow_redirects=True)
    assert "不能禁用自己的账号" in response.get_data(as_text=True)
    with rapp.app_context():
        assert db.session.get(User, admin.id).is_active is True


def test_admin_cannot_demote_self(rapp, c):
    login(c)
    admin = get_user(rapp, "admin")
    response = c.post(f"/admin/users/{admin.id}/edit", data={
        "display_name": "admin", "role": ROLE_USER, "is_active": "1"},
        follow_redirects=True)
    assert "不能降级或禁用自己的账号" in response.get_data(as_text=True)
    with rapp.app_context():
        assert db.session.get(User, admin.id).role == ROLE_ADMIN


def test_last_admin_rule(rapp, c):
    """只有一个启用管理员时，任何降级/禁用路径都必须拒绝。"""
    login(c)
    admin = get_user(rapp, "admin")
    with rapp.app_context():
        target = db.session.get(User, admin.id)
        assert admin_routes._last_admin_error(target, ROLE_USER, True)
        assert admin_routes._last_admin_error(target, ROLE_ADMIN, False)
        assert admin_routes._last_admin_error(target, ROLE_ADMIN, True) is None


def test_target_user_missing_flashes_not_500(rapp, c):
    login(c)
    for path in ("/admin/users/9999/edit", "/admin/users/9999/reset-password",
                 "/admin/users/9999/toggle"):
        response = c.post(path, data={"role": ROLE_USER, "is_active": "1"},
                          follow_redirects=True)
        assert response.status_code == 200
        assert "用户不存在" in response.get_data(as_text=True)


def test_admin_cannot_create_duplicate_or_weak_user(rapp, c):
    login(c)
    response = c.post("/admin/users/new", data={"username": "admin", "password": "Abcdef123"})
    assert response.status_code == 400
    assert "已存在" in response.get_data(as_text=True)
    response = c.post("/admin/users/new", data={"username": "newbie", "password": "abcdef"})
    assert response.status_code == 400
    assert "大写" in response.get_data(as_text=True)
    response = c.post("/admin/users/new", data={"username": "newbie", "password": "123"})
    assert response.status_code == 400
    assert "至少" in response.get_data(as_text=True)


def test_default_new_user_role_is_normal(rapp):
    with rapp.app_context():
        user = User(username="x", password_hash="x")
        db.session.add(user)
        db.session.commit()
        assert user.role == ROLE_USER
        assert user.is_admin is False
