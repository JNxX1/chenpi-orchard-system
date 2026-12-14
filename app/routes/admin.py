# =============================================================================
# routes/admin.py —— 用户管理（仅管理员）
#
# 安全约束（也是答辩常问的点）：
#   · 每个视图都带 @admin_required；另外 app/__init__.py 里还有全局兜底
#   · 不能禁用/降级自己
#   · 不能把“最后一个启用的管理员”降级或禁用
#   · 不提供物理删除，只禁用（保留历史关联）
#   · 目标用户不存在时 flash 提示，不抛 500
# =============================================================================
import secrets
import string

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for

from ..extensions import db
from ..models import ROLE_ADMIN, ROLE_CHOICES, ROLE_USER, User
from ..services import security
from ..services.permissions import admin_required
from .auth import USERNAME_RE          # 复用注册时的用户名规则，保证两处一致

bp = Blueprint("admin", __name__, url_prefix="/admin")

PAGE_SIZE = 20                         # 用户列表每页 20 条
# 临时密码字符集：去掉容易混淆的 0 O 1 l I，避免用户抄错
TEMP_ALPHABET = "".join(c for c in (string.ascii_letters + string.digits) if c not in "0O1lI")


def _get_user(user_id):
    """按 id 取用户；不存在就提示并返回 None（调用方直接 redirect 回去）。"""
    user = db.session.get(User, user_id)
    if user is None:
        flash("用户不存在或已被删除", "danger")
    return user


def _active_admin_others(target):
    """除目标用户外仍启用的管理员数量。用来判断“删掉这个会不会没有管理员了”。"""
    return User.query.filter(User.id != target.id, User.role == ROLE_ADMIN,
                             User.is_active.is_(True)).count()


def _last_admin_error(target, new_role, new_active):
    """如果这次操作会让系统没有启用的管理员，返回错误文案；否则 None。"""
    if target.role == ROLE_ADMIN and target.is_active and \
            (new_role != ROLE_ADMIN or not new_active) and _active_admin_others(target) == 0:
        return "系统必须保留至少一个启用的管理员，操作已拒绝"
    return None


def generate_temp_password():
    """一次性临时密码：Cp@ + 8 位随机字母数字（满足“含大小写”的新密码规则）。"""
    return "Cp@" + "".join(secrets.choice(TEMP_ALPHABET) for _ in range(8))


@bp.route("/users")
@admin_required                        # 未登录跳登录，普通用户 403
def users():
    """用户列表：关键字搜索（用户名/显示名）+ 分页；顺带统计启用中的管理员数。"""
    keyword = (request.args.get("q") or "").strip()[:50]
    page = request.args.get("page", 1, type=int) or 1
    query = User.query
    if keyword:
        like = f"%{keyword}%"
        query = query.filter(db.or_(User.username.ilike(like), User.display_name.ilike(like)))
    pagination = query.order_by(User.id).paginate(page=page, per_page=PAGE_SIZE, error_out=False)
    return render_template("admin/users.html", pagination=pagination, keyword=keyword,
                           roles=ROLE_CHOICES, active_admin_count=User.query.filter(
                               User.role == ROLE_ADMIN, User.is_active.is_(True)).count())


@bp.route("/users/new", methods=["GET", "POST"])
@admin_required
def create():
    """管理员直接建号：可指定角色；新号首次登录必须改密（must_change_password=True）。"""
    form = {"username": "", "display_name": "", "role": ROLE_USER}   # 用于回填
    if request.method == "POST":
        form["username"] = (request.form.get("username") or "").strip()
        form["display_name"] = (request.form.get("display_name") or "").strip()
        form["role"] = (request.form.get("role") or ROLE_USER).strip()
        password = request.form.get("password") or ""
        error = None
        if not USERNAME_RE.fullmatch(form["username"]):
            error = "用户名需 3–20 位，只能使用中文、字母、数字或下划线"
        elif len(form["display_name"]) > 50:
            error = "显示名不能超过 50 个字符"
        elif form["role"] not in ROLE_CHOICES:          # 角色必须在白名单里
            error = "角色取值无效"
        elif (pwd_problem := security.password_problem(password)):   # 与注册同一套密码规则
            error = pwd_problem.replace("密码", "初始密码", 1)
        elif User.query.filter(db.func.lower(User.username) == form["username"].lower()).first():
            error = "该用户名已存在"                      # 忽略大小写查重
        if error:
            flash(error, "danger")
            return render_template("admin/user_form.html", form=form, roles=ROLE_CHOICES), 400
        user = User(username=form["username"],
                    password_hash=security.hash_password(password),
                    display_name=form["display_name"] or None,
                    role=form["role"], is_active=True, must_change_password=True)
        db.session.add(user)
        db.session.commit()
        flash(f"已创建用户 {user.username}，首次登录需修改密码", "success")
        return redirect(url_for("admin.users"))
    return render_template("admin/user_form.html", form=form, roles=ROLE_CHOICES)


@bp.route("/users/<int:user_id>/edit", methods=["POST"])
@admin_required
def edit(user_id):
    """修改显示名 / 角色 / 启用状态；三道保护：格式、自己、最后一个管理员。"""
    target = _get_user(user_id)
    if target is None:
        return redirect(url_for("admin.users"))
    me = security.current_user()
    display_name = (request.form.get("display_name") or "").strip()
    role = (request.form.get("role") or target.role).strip()
    active = request.form.get("is_active") in ("1", "true", "on", "yes")   # 复选框的多种写法
    if len(display_name) > 50:
        flash("显示名不能超过 50 个字符", "danger")
        return redirect(url_for("admin.users"))
    if role not in ROLE_CHOICES:
        flash("角色取值无效", "danger")
        return redirect(url_for("admin.users"))
    if me and target.id == me.id and (role != ROLE_ADMIN or not active):
        flash("不能降级或禁用自己的账号", "danger")     # 防自己把自己锁在门外
        return redirect(url_for("admin.users"))
    error = _last_admin_error(target, role, active)
    if error:
        flash(error, "danger")
        return redirect(url_for("admin.users"))
    target.display_name = display_name or None
    target.role = role
    target.is_active = active
    db.session.commit()
    flash(f"已更新用户 {target.username}", "success")
    return redirect(url_for("admin.users"))


@bp.route("/users/<int:user_id>/reset-password", methods=["POST"])
@admin_required
def reset_password(user_id):
    """重置密码：生成临时密码，明文只在这里显示一次，并强制下次登录改密。"""
    target = _get_user(user_id)
    if target is None:
        return redirect(url_for("admin.users"))
    temp = generate_temp_password()
    target.password_hash = security.hash_password(temp)   # 数据库只存哈希
    target.must_change_password = True                     # 下次登录强制改
    db.session.commit()
    flash(f"已重置 {target.username} 的密码，临时密码：{temp}（只显示这一次，"
          f"用户登录后必须修改）", "warning")
    current_app.logger.warning("管理员重置了用户 %s 的密码", target.username)  # 留审计痕迹
    return redirect(url_for("admin.users"))


@bp.route("/users/<int:user_id>/toggle", methods=["POST"])
@admin_required
def toggle(user_id):
    """启用/禁用账号：不能禁用自己，也不能禁用最后一个管理员。"""
    target = _get_user(user_id)
    if target is None:
        return redirect(url_for("admin.users"))
    me = security.current_user()
    if me and target.id == me.id:
        flash("不能禁用自己的账号", "danger")
        return redirect(url_for("admin.users"))
    new_active = not target.is_active
    error = _last_admin_error(target, target.role, new_active)
    if error:
        flash(error, "danger")
        return redirect(url_for("admin.users"))
    target.is_active = new_active
    db.session.commit()
    flash(f"已{'启用' if new_active else '禁用'}用户 {target.username}", "success")
    return redirect(url_for("admin.users"))
