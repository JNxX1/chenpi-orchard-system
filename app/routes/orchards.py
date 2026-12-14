# =============================================================================
# routes/orchards.py —— 果园管理（增删改查）
#
# 这是业务主线的第一层：果园 → 地块 → 巡检计划。
# 路由里的查询是“就近写”的（只有本页用），不是所有逻辑都下沉到 services。
# 权限：新增/编辑/删除在 app/__init__.py 的 ADMIN_ONLY_ENDPOINTS 里，普通用户 403。
# =============================================================================
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from sqlalchemy.exc import IntegrityError

from ..extensions import db
from ..models import Orchard
from ..utils import FormError, get_date, get_float, get_int, get_str

# url_prefix="/orchards"：网址都带这个前缀，如 /orchards/、/orchards/new
bp = Blueprint("orchards", __name__, url_prefix="/orchards")


def _fill(orchard, form):
    """把表单字段填到 Orchard 对象上（新增和编辑共用）。
    每个 get_* 都会做校验，不合法抛 FormError，由调用方 flash 提示。"""
    orchard.code = get_str(form, "code", "果园编号", required=True, max_len=32)   # 唯一，必填
    orchard.name = get_str(form, "name", "果园名称", required=True, max_len=100)
    orchard.region = get_str(form, "region", "地址/区域")
    orchard.area_mu = get_float(form, "area_mu", "面积")                        # 亩
    orchard.variety = get_str(form, "variety", "品种", max_len=50)
    orchard.planting_date = get_date(form, "planting_date", "种植时间")
    orchard.density = get_float(form, "density", "种植密度")
    orchard.expected_trees = get_int(form, "expected_trees", "预计株数")         # 全园估产要用
    # 天气预警定位：只有管理员能进入本表单修改（服务端权限拦截）
    orchard.latitude = get_float(form, "latitude", "纬度", min_value=-90)
    orchard.longitude = get_float(form, "longitude", "经度", min_value=-180)
    orchard.remark = get_str(form, "remark", "备注", max_len=1000)


@bp.route("/")
def index():
    """果园列表：支持 ?q= 关键字（名称/编号/区域 模糊匹配），并算 4 个汇总数字。"""
    q = request.args.get("q", "").strip()
    query = Orchard.query
    if q:
        like = f"%{q}%"                       # 注意：这里是 SQL LIKE，不是 Python 字符串匹配
        query = query.filter(db.or_(Orchard.name.like(like), Orchard.code.like(like),
                                    Orchard.region.like(like)))
    items = query.order_by(Orchard.id.desc()).all()   # 新录入的排前面
    summary = {"count": len(items),
               "area": round(sum(o.area_mu or 0 for o in items), 1),
               "trees": sum(o.expected_trees or 0 for o in items),
               "plots": sum(o.plots.count() for o in items)}   # 每个果园的地块数相加
    return render_template("orchards/index.html", orchards=items, q=q, summary=summary)


@bp.route("/new", methods=["GET", "POST"])
def create():
    """新增果园：GET 显示空表单，POST 保存后跳到详情页。
    表单不合法时：显示错误提示，并把已填内容回填（form=request.form）。"""
    orchard = Orchard()
    if request.method == "POST":
        try:
            _fill(orchard, request.form)
            db.session.add(orchard)
            db.session.commit()               # commit 之后 orchard.id 才有值
            flash("果园已创建", "success")
            return redirect(url_for("orchards.detail", oid=orchard.id))   # PRG：跳转防重复提交
        except FormError as e:
            flash(str(e), "danger")           # 校验错：留在表单，让用户改
        except IntegrityError:
            db.session.rollback()             # 唯一约束冲突：编号重复
            flash("果园编号已存在", "danger")
    return render_template("orchards/form.html", orchard=orchard, form=request.form)


@bp.route("/<int:oid>")
def detail(oid):
    """果园详情：<int:oid> 是网址参数，/orchards/abc 会直接 404，不用自己判断。"""
    orchard = db.get_or_404(Orchard, oid)     # 查不到自动抛 404，交给错误页
    return render_template("orchards/detail.html", orchard=orchard)


@bp.route("/<int:oid>/edit", methods=["GET", "POST"])
def edit(oid):
    """编辑果园：GET 回填表单，POST 更新。和 create 共用同一张模板。"""
    orchard = db.get_or_404(Orchard, oid)
    if request.method == "POST":
        try:
            _fill(orchard, request.form)      # 直接改对象属性，commit 时就更新
            db.session.commit()
            flash("果园信息已更新", "success")
            return redirect(url_for("orchards.detail", oid=oid))
        except FormError as e:
            db.session.rollback()             # 出错回滚，避免半截修改进内存
            flash(str(e), "danger")
        except IntegrityError:
            db.session.rollback()
            flash("果园编号已存在", "danger")
    return render_template("orchards/form.html", orchard=orchard, form=request.form)


@bp.route("/<int:oid>/delete", methods=["POST"])
def delete(oid):
    """删除果园：先检查有没有关联数据，有就拒绝，避免留下“孤儿”地块/计划/估产。"""
    orchard = db.get_or_404(Orchard, oid)
    if orchard.plots.count() or orchard.plans.count():          # 有地块或巡检计划
        flash("该果园下仍有地块或巡检计划，请先处理关联数据后再删除", "warning")
        return redirect(url_for("orchards.detail", oid=oid))
    from ..models import YieldEstimate                          # 延迟导入，避免顶层循环依赖
    if YieldEstimate.query.filter_by(orchard_id=oid).count():    # 有估产记录
        flash("该果园已有估产记录，不能删除", "warning")
        return redirect(url_for("orchards.detail", oid=oid))
    db.session.delete(orchard)              # 确认没有关联才真删
    db.session.commit()
    flash("果园已删除", "success")
    return redirect(url_for("orchards.index"))
