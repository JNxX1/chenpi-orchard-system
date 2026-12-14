# =============================================================================
# routes/auth.py —— 登录 / 注册 / 退出 / 修改密码
#
# 用户体系的入口。关键设计：
#   · 密码只存哈希（PBKDF2），数据库里没有明文
#   · session 里只存用户 id，权限每次请求重新查库（禁用立即生效）
#   · 登录失败计数放 session，错满 5 次返回 429
#   · 注册/改密都走 security.password_problem()：≥6 位且含大小写
# =============================================================================
import re
from urllib.parse import urlparse

from flask import (Blueprint, current_app, flash, redirect, render_template, request, session,
                   url_for)

from ..extensions import db
from ..models import ROLE_USER, User
from ..services import security
from ..utils import FormError
from werkzeug.security import check_password_hash

# 用户名规则：3–20 位，中文/字母/数字/下划线（一-龥 是常用汉字范围）
USERNAME_RE = re.compile(r"^[一-龥A-Za-z0-9_]{3,20}$")

bp = Blueprint("auth", __name__)          # 没有 url_prefix：/login、/register 直接是根路径

# 用户不存在时也做一次哈希校验，避免通过响应时间判断用户名是否存在
_DUMMY_HASH = security.hash_password("not-a-real-password")


def _safe_next(target):
    """只允许站内相对路径，防止开放重定向。
    攻击场景：/login?next=https://钓鱼站 —— 登录后把用户送到假网站。"""
    if not target or not target.startswith("/") or target.startswith("//") or "\\" in target:
        return None                        # 空、非绝对路径、协议相对 //evil.com、含反斜杠 一律拒绝
    parsed = urlparse(target)
    if parsed.scheme or parsed.netloc:     # 形如 http://... 的整串也拒绝
        return None
    return target


@bp.route("/login", methods=["GET", "POST"])
def login():
    """登录：GET 显示表单，POST 校验账号密码。
    成功 → 写 session → 302 跳 target；失败 → 重新渲染表单并累计失败次数。"""
    if security.current_user():                                  # 已登录的人不用再看登录页
        return redirect(url_for("main.dashboard"))
    next_url = _safe_next(request.values.get("next"))            # values = 网址参数 + 表单字段
    username = ""
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        failures = session.get("login_failures", 0)              # 这个浏览器之前错了几次
        if failures >= current_app.config["MAX_LOGIN_FAILURES"]:  # 默认 5 次
            flash("登录失败次数过多，请稍后再试或联系管理员重置密码", "danger")
            return render_template("auth/login.html", next=next_url, username=username), 429
        user = User.query.filter_by(username=username).first()
        if user is None:
            check_password_hash(_DUMMY_HASH, password)  # 与真实校验耗时一致（防时间侧信道）
            ok = False
        else:
            ok = security.verify_password(user, password)         # 比对哈希，不比对明文
        if not ok or not user.is_active:                          # 密码错 或 账号被禁用
            session["login_failures"] = failures + 1              # 累计失败次数
            flash("用户名或密码错误", "danger")                    # 两种原因同一句，不泄露账号是否存在
        else:
            session.pop("login_failures", None)                   # 成功就清零
            security.login_user(user)                             # session.clear + 写 uid + 记登录时间
            if user.must_change_password:                         # 初始密码强制改
                return redirect(url_for("auth.password"))
            return redirect(next_url or url_for("main.dashboard"))  # 回原页面或驾驶舱
    return render_template("auth/login.html", next=next_url, username=username)


@bp.route("/register", methods=["GET", "POST"])
def register():
    """公开注册：只能注册为普通用户，表单里的 role 一律忽略。"""
    if security.current_user():
        return redirect(url_for("main.dashboard"))
    username = ""
    display_name = ""
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        display_name = (request.form.get("display_name") or "").strip()
        password = request.form.get("password") or ""
        confirm = request.form.get("confirm_password") or ""
        error = None
        # 校验链：命中哪条就把中文提示放进 error，最后统一返回 400
        if not username:
            error = "用户名不能为空"
        elif not USERNAME_RE.fullmatch(username):                 # 必须整串符合，不是"包含"
            error = "用户名需 3–20 位，只能使用中文、字母、数字或下划线"
        elif len(display_name) > 50:
            error = "显示名不能超过 50 个字符"
        elif (pwd_problem := security.password_problem(password)):  # ≥6 位 + 含大小写
            error = pwd_problem
        elif password != confirm:
            error = "两次输入的密码不一致"
        elif User.query.filter(db.func.lower(User.username) == username.lower()).first():
            error = "该用户名已被注册"                             # 忽略大小写查重，防 Admin/admin 冒充
        if error:
            flash(error, "danger")
            return render_template("auth/register.html", username=username,
                                   display_name=display_name), 400   # 400：提交的数据不合法
        user = User(username=username, password_hash=security.hash_password(password),
                    display_name=display_name or None,            # 空串存 NULL
                    role=ROLE_USER,                               # 角色写死，前端传什么都不算
                    is_active=True, must_change_password=False)
        db.session.add(user)
        db.session.commit()                                       # commit 后 user.id 才有值
        security.login_user(user)                                 # 注册完直接登录
        flash("注册成功，已自动登录", "success")
        return redirect(url_for("main.dashboard"))
    return render_template("auth/register.html", username=username, display_name=display_name)


@bp.route("/logout", methods=["POST"])
def logout():
    """退出：清空 session。用 POST 是防止被链接预加载/图片 src 误触发。"""
    security.logout_user()
    flash("已退出登录", "info")
    return redirect(url_for("auth.login"))


@bp.route("/account/password", methods=["GET", "POST"])
def password():
    """修改密码：先验原密码，再校验新密码规则，最后存新哈希。"""
    user = security.current_user()
    if request.method == "POST":
        try:
            if not security.verify_password(user, request.form.get("old_password") or ""):
                raise FormError("原密码不正确")                       # 不知道旧密码不能改
            new = security.validate_new_password(request.form.get("new_password"),
                                                 request.form.get("confirm_password"))
            if new == (request.form.get("old_password") or ""):
                raise FormError("新密码不能与原密码相同")
            user.password_hash = security.hash_password(new)        # 只换哈希，不存明文
            user.must_change_password = False                       # 改完取消"强制改密"标记
            db.session.commit()
            flash("密码已修改", "success")
            return redirect(url_for("main.dashboard"))
        except (FormError, security.AuthError) as e:
            flash(str(e), "danger")                                # 校验失败留在本页
    return render_template("auth/password.html", user=user)
