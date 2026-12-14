# =============================================================================
# services/permissions.py —— 角色权限（管理员校验）
#
# 权限分三层，缺一不可：
#   1. app/__init__.py 的 ADMIN_ONLY_ENDPOINTS + before_request：全局兜底拦截；
#   2. 本模块的 @admin_required：给需要显式标注的视图再加一道（如 admin 蓝图）；
#   3. 模板：只负责隐藏按钮，属于体验，**不是安全边界**。
# 也就是说：用户手敲 /orchards/new，服务端照样会拦。
# =============================================================================
from functools import wraps

from flask import current_app, g, jsonify, redirect, render_template, request, url_for


def wants_json():
    """判断这次请求想要 JSON 还是页面：
    - /api/ 开头的接口、weather.api；
    - 带 X-Requested-With 的 AJAX；
    - Accept 头只要 JSON、不要 HTML。"""
    if request.path.startswith("/api/") or request.endpoint == "weather.api":
        return True
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return True
    accept = request.headers.get("Accept", "")
    return "application/json" in accept and "text/html" not in accept


def forbidden_response():
    """统一的 403 响应：接口回 JSON，页面回错误页。"""
    if wants_json():
        return jsonify(error="当前账号无此操作权限"), 403
    return render_template("error.html", code=403, message="当前账号无此操作权限"), 403


def admin_required(view):
    """未登录 → 跳登录页/401；已登录但非管理员 → 403。"""

    @wraps(view)                     # 保留原函数名，Flask 的 endpoint 才不会变成 wrapper
    def wrapper(*args, **kwargs):
        if not current_app.config.get("AUTH_ENABLED", True):   # 演示/测试模式直接放行
            return view(*args, **kwargs)
        user = getattr(g, "user", None)
        if user is None:                                     # 没登录
            if wants_json():
                return jsonify(error="未登录或会话已过期"), 401
            return redirect(url_for("auth.login", next=request.full_path))  # 登录后回原页
        if not user.is_admin:                                # 登录了但不是管理员
            return forbidden_response()
        return view(*args, **kwargs)

    return wrapper
