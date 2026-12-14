# =============================================================================
# routes/harvest.py —— 实际采收记录
#
# 作用：登记“今年实际收了多少公斤”。有了真实值，估产才能算偏差（估产-实收），
# 也才能做同比/环比。没有它，估产只是空中楼阁。
# =============================================================================
from datetime import date

from flask import Blueprint, flash, redirect, render_template, request, url_for

from ..extensions import db
from ..models import HarvestRecord, Orchard, Plot
from ..services import stats
from ..utils import FormError, get_float, get_int, get_str

bp = Blueprint("harvest", __name__, url_prefix="/harvest")


@bp.route("/")
def index():
    """采收列表：按果园/年份筛选；带合计和“估产 vs 实收”对比表。"""
    oid = request.args.get("orchard_id", type=int)
    year = request.args.get("year", type=int)
    query = HarvestRecord.query
    if oid:
        query = query.filter_by(orchard_id=oid)
    if year:
        query = query.filter_by(year=year)
    items = query.order_by(HarvestRecord.year.desc(), HarvestRecord.id.desc()).all()
    # 下拉框用的年份列表：从全部记录里提取，不受当前筛选影响
    years = sorted({h.year for h in HarvestRecord.query.all()}, reverse=True)
    return render_template("harvest/index.html", items=items, orchards=Orchard.query.all(),
                           oid=oid, year=year, years=years,
                           total=round(sum(i.actual_yield_kg or 0 for i in items), 1),
                           compare=stats.harvest_compare())      # 按年对比估产与实收


@bp.route("/new", methods=["GET", "POST"])
def create():
    """新增采收记录：校验果园/地块归属、年份范围、产量必填。"""
    orchards = Orchard.query.order_by(Orchard.id).all()
    plots = Plot.query.order_by(Plot.code).all()
    if request.method == "POST":
        form = request.form
        try:
            oid = get_int(form, "orchard_id", "果园", required=True)
            orchard = db.session.get(Orchard, oid)
            if not orchard:
                raise FormError("果园不存在")
            pid = get_int(form, "plot_id", "地块")        # 可空：表示整园
            plot = db.session.get(Plot, pid) if pid else None
            if pid and (not plot or plot.orchard_id != oid):
                raise FormError("所选地块不属于该果园")
            year = get_int(form, "year", "年份", required=True)
            if not 2000 <= year <= 2100:                  # 防止把 206 打成 2006 这类笔误
                raise FormError("年份应在 2000–2100 之间")
            kg = get_float(form, "actual_yield_kg", "实际产量", required=True)
            price = get_float(form, "avg_price", "均价")
            note = get_str(form, "remark", "备注", max_len=1000)
            db.session.add(HarvestRecord(orchard_id=oid, plot_id=pid, year=year,
                                         actual_yield_kg=kg, avg_price=price, note=note))
            db.session.commit()
            flash("采收记录已保存", "success")
            return redirect(url_for("harvest.index"))
        except FormError as e:
            flash(str(e), "danger")                       # 出错留在表单，已填内容回填
    return render_template("harvest/form.html", orchards=orchards, plots=plots,
                           form=request.form, this_year=date.today().year)


@bp.route("/<int:hid>/delete", methods=["POST"])
def delete(hid):
    """删除一条采收记录（估产记录不受影响）。"""
    rec = db.get_or_404(HarvestRecord, hid)
    db.session.delete(rec)
    db.session.commit()
    flash("采收记录已删除", "success")
    return redirect(url_for("harvest.index"))
