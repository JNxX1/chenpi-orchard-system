# =============================================================================
# services/security.py —— 登录会话与密码处理
#
# 三条原则：
#   1. 密码只存 PBKDF2-SHA256 哈希，源码和数据库里都没有明文
#   2. session 里只存用户 id，用户对象每次请求重新查库 → 被禁用/删除立即失效
#   3. 密码规则集中在这里（≥6 位 + 含大小写），注册、改密、管理员建号共用
# =============================================================================
from datetime import datetime

from flask import current_app, g, session
from werkzeug.security import check_password_hash, generate_password_hash

from ..extensions import db
from ..models import ROLE_ADMIN, User

PASSWORD_MIN_LEN = 6          # 密码最短长度，改这里就改了全站规则


class AuthError(ValueError):
    """密码规则/校验失败，路由层捕获后 flash 给用户。"""
    pass


def hash_password(password):
    """生成密码哈希（带随机盐），同一个密码每次结果都不同。"""
    return generate_password_hash(password, method="pbkdf2:sha256")


def verify_password(user, password):
    """比对密码：用户不存在或没有哈希时直接 False，不抛异常。"""
    return bool(user and user.password_hash) and check_password_hash(user.password_hash, password)


def password_problem(raw):
    """密码规则：至少 6 位，且必须同时包含大写和小写字母。符合返回 None。"""
    raw = raw or ""
    if len(raw) < PASSWORD_MIN_LEN:
        return f"密码至少 {PASSWORD_MIN_LEN} 位"
    # 大小写各至少一个：纯数字、纯小写、纯大写都不合格
    if not any(ch.islower() for ch in raw) or not any(ch.isupper() for ch in raw):
        return "密码必须同时包含大写和小写字母"
    return None


def validate_new_password(raw, confirm):
    """改密时校验：规则 + 两次一致。错误文案把“密码”换成“新密码”更贴切。"""
    raw = (raw or "").strip()
    problem = password_problem(raw)
    if problem:
        raise AuthError(problem.replace("密码", "新密码", 1))
    if raw != (confirm or "").strip():
        raise AuthError("两次输入的新密码不一致")
    return raw


def login_user(user):
    """登录成功：清空旧 session → 只写 uid → 设有效期 → 记最后登录时间。
    session.clear() 是为了防止“会话固定攻击”（攻击者预先塞给你一个已知 session）。"""
    session.clear()
    session["uid"] = user.id      # 只存 id，不存角色——权限每次请求现查
    session.permanent = True      # 使用 PERMANENT_SESSION_LIFETIME（默认 8 小时）
    user.last_login_at = datetime.now()
    db.session.commit()


def logout_user():
    """退出：清空 session 即可，cookie 里没有其它凭据。"""
    session.clear()


def current_user():
    """取本次请求的用户对象（由 load_current_user 放进 g）。"""
    return getattr(g, "user", None)


def load_current_user():
    """每个请求加载当前用户；用户被删除或禁用时立即失效。"""
    uid = session.get("uid")
    user = db.session.get(User, uid) if uid else None
    if user and not user.is_active:     # 管理员一禁用，下一个请求就登出
        session.clear()
        user = None
    g.user = user
    return user


def ensure_default_admin(app):
    """首次启动且没有任何用户时创建初始管理员。
    初始密码来自 .env 的 ADMIN_PASSWORD；must_change_password=True 强制首次登录改密。"""
    if not app.config.get("AUTH_ENABLED", True):
        return None
    username = app.config["ADMIN_USERNAME"]
    if User.query.count():              # 已有用户就不动，避免覆盖别人改过的密码
        return None
    pw = app.config["ADMIN_PASSWORD"]
    admin = User(username=username, password_hash=hash_password(pw),
                 display_name="系统管理员", role=ROLE_ADMIN, must_change_password=True)
    db.session.add(admin)
    db.session.commit()
    app.logger.warning("已创建初始管理员 %s（初始密码请在登录后立即修改）", username)
    return admin
