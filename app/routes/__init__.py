# =============================================================================
# app/routes/__init__.py —— 集中注册 15 个蓝图
#
# 每个业务模块一个文件（auth/main/orchards/...），文件里定义 bp = Blueprint(...)。
# 这里统一 import 并 app.register_blueprint()，好处是：
#   1. create_app() 只有一行调用，不用改 15 次
#   2. 蓝图清单集中在一处，新增模块只改这里
# =============================================================================
def register_blueprints(app):
    # 延迟导入：避免 app/__init__.py 与 routes 之间循环导入
    from . import (admin, assistant, auth, database, harvest, images, live, main, orchards, plans,
                   plots, reports, results, weather, yields)
    # 注册顺序不影响 URL 匹配（Flask 按规则精确匹配），这里按业务顺序排，便于阅读
    for mod in (auth, main, orchards, plots, plans, images, live, results, yields, harvest,
                reports, assistant, database, weather, admin):
        app.register_blueprint(mod.bp)
