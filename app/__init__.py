# =============================================================================
# app/__init__.py —— Flask 应用工厂（整个系统的入口）
#
# 为什么叫“工厂”：不是模块一导入就建好 app，而是写一个 create_app() 函数，
# 调用时才创建。好处是测试时可以传 TestConfig 造一个独立应用，互不干扰。
#
# 这个文件按顺序做 8 件事：
#   1. 读 .env → 2. 建 Flask 实例并加载配置 → 3. 建存储目录 → 4. 接上数据库
#   5. 注册 15 个蓝图 → 6. 注册模板过滤器 → 7. 注册 3 个 before_request 和错误页
#   8. 建表、补列、建默认管理员
# =============================================================================
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, g, jsonify, redirect, render_template, request, url_for

BASE_DIR = Path(__file__).resolve().parent.parent
# 必须在导入 config 之前读取 .env，否则 Config 类属性在导入时就固定了默认值
load_dotenv(BASE_DIR / ".env")

from .config import Config  # noqa: E402
from .extensions import db  # noqa: E402


def _ensure_schema():
    """SQLite 轻量迁移：给已有库补新列（create_all 不会修改已存在的表）。
    场景：老版本数据库没有某个字段，升级代码后启动时自动 ALTER TABLE 补上，
    这样用户不用删库重建、也不会丢数据。"""
    from sqlalchemy import inspect, text

    # 要补的列：表名 → {列名: 类型}；只列“后来新增”的字段
    wanted = {
        "detections": {"maturity": "VARCHAR(10)"},
        "recognition_runs": {"maturity_counts": "JSON"},
        "images": {"source": "VARCHAR(20)"},
        "orchards": {"latitude": "FLOAT", "longitude": "FLOAT"},
    }
    with db.engine.begin() as conn:              # 一个事务里做完，失败整体回滚
        for table, columns in wanted.items():
            existing = {c["name"] for c in inspect(db.engine).get_columns(table)}  # 现有列名
            for name, ddl in columns.items():
                if name not in existing:         # 没有才加，避免重复 ALTER 报错
                    conn.execute(text(f'ALTER TABLE "{table}" ADD COLUMN {name} {ddl}'))


# 只有管理员可用的端点（服务端强制，不依赖页面隐藏按钮）
# 这里写的是“蓝图名.函数名”，也就是 url_for 里用的那个名字
ADMIN_ONLY_ENDPOINTS = {
    "orchards.create", "orchards.edit", "orchards.delete",      # 果园增删改
    "plots.create", "plots.edit", "plots.delete",                # 地块增删改
    "plans.create", "plans.edit", "plans.set_status", "plans.delete",  # 计划增删改、改状态
    "yields.create", "yields.delete",                            # 估产
    "harvest.create", "harvest.delete",                          # 采收
    "images.delete",                                             # 删影像（归档仍允许）
}
# 整个蓝图都只有管理员能用的前缀：数据浏览 / 用户管理
ADMIN_ONLY_PREFIXES = ("database.", "admin.")


def create_app(config_object=Config, **overrides):
    """创建并配置 Flask 应用。参数 config_object 默认 Config，测试时传 TestConfig；
    **overrides 允许临时覆盖个别配置（例如 STORAGE_DIR 指到临时目录）。"""
    # ① 建应用：instance 目录放数据库等“实例数据”，不属于代码
    app = Flask(__name__, instance_path=str(BASE_DIR / "instance"))
    app.config.from_object(config_object)     # 从 Config 类批量加载配置
    app.config.update(overrides)              # 再叠加临时覆盖项

    # ② 第一次启动时把需要的目录建好，避免后面存文件时报“目录不存在”
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    storage = Path(app.config["STORAGE_DIR"])
    for sub in ("originals", "results", "reports"):   # 原图 / 结果图 / 报表
        (storage / sub).mkdir(parents=True, exist_ok=True)

    # ③ 把 SQLAlchemy 接到这个 app 上（db 本身在 extensions.py 里是全局单例）
    db.init_app(app)

    # ④ 注册 15 个蓝图（每个蓝图管一组网址），具体清单在 routes/__init__.py
    from .routes import register_blueprints
    register_blueprints(app)

    # ⑤ 注册模板过滤器 |num / |d / |dt 和 today()，让模板能格式化数字和日期
    from .utils import register_template_helpers
    register_template_helpers(app)

    from .services import security

    # ⑥ 每个请求开始前：把 session 里的用户 id 换成真正的用户对象，放进 g.user
    #    （g 只在这一次请求里有效，相当于“请求级全局变量”）
    @app.before_request
    def _load_user():
        security.load_current_user()

    # ⑦ 每个请求的登录检查：没登录时页面跳登录页、接口返回 401
    @app.before_request
    def _require_login():
        """未登录时：页面跳登录页，接口返回 401。登录页与静态资源除外。"""
        if not app.config.get("AUTH_ENABLED", True):     # 配置里关掉登录（仅演示/测试）
            return None
        # 白名单：静态资源、登录页、注册页、对外首页、公开追溯页不需要登录
        if request.endpoint in ("static", "auth.login", "auth.register", "main.landing",
                                "plans.public_trace") or request.endpoint is None:
            return None
        if getattr(g, "user", None):                     # 已登录，放行
            return None
        # 区分“页面请求”和“接口请求”：接口给 401 JSON，页面给 302 跳登录
        if request.path.startswith(("/api/", "/assistant/ask")) or request.endpoint == "weather.api":
            return jsonify(error="未登录或会话已过期"), 401
        return redirect(url_for("auth.login", next=request.full_path))  # 登录后回原页面

    # ⑧ 每个请求的权限检查：普通用户访问管理员端点一律 403，不靠页面隐藏按钮
    @app.before_request
    def _require_admin():
        """统一的服务端权限校验：普通用户访问管理员端点一律 403。"""
        if not app.config.get("AUTH_ENABLED", True):
            return None
        endpoint = request.endpoint
        if not endpoint:
            return None
        # 不在管理员名单里就不用管（普通页面人人可看）
        if endpoint not in ADMIN_ONLY_ENDPOINTS and not endpoint.startswith(ADMIN_ONLY_PREFIXES):
            return None
        user = getattr(g, "user", None)
        if user is None:
            return None  # 未登录由 _require_login 处理
        if user.is_admin:
            return None
        from .services.permissions import forbidden_response
        return forbidden_response()          # 统一的 403：页面或 JSON

    # ⑨ 把 current_user 注入所有模板，模板里可直接用（不用每个路由都传）
    @app.context_processor
    def _inject_user():
        return {"current_user": getattr(g, "user", None)}

    # ⑩ 统一错误页：不让用户看到 Flask 默认的英文报错
    @app.errorhandler(403)
    def forbidden(e):
        return render_template("error.html", code=403, message="当前账号无此操作权限"), 403

    @app.errorhandler(404)
    def not_found(e):
        return render_template("error.html", code=404, message="页面或资源不存在"), 404

    @app.errorhandler(413)                   # 上传超过 MAX_CONTENT_LENGTH 时触发
    def too_large(e):
        return render_template("error.html", code=413, message="上传内容过大"), 413

    @app.errorhandler(500)
    def server_error(e):
        return render_template("error.html", code=500, message="服务器内部错误"), 500

    # ⑪ 首次启动准备数据库：建表 → 补老库缺的列 → 没有任何用户时建默认管理员
    with app.app_context():
        from . import models  # noqa: F401   # 必须导入，否则 db.create_all 不知道有哪些表
        db.create_all()                       # 只建“不存在的表”，已存在的表不动
        _ensure_schema()                      # 给已存在的表补新列
        security.ensure_default_admin(app)    # 空库时创建 admin/初始密码

    return app
