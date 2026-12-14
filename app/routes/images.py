# =============================================================================
# routes/images.py —— 影像管理：上传、预览、归档、识别、文件输出
#
# 这是“数据从哪来”的入口，也是全系统最重的一页。上传流程分三段：
#   ① 图片：storage.save_upload() 校验格式/大小/真实内容 → 存 originals/ → 写 ImageRecord
#   ② 视频：storage.save_video() 存 videos/ → video.extract_frames() 抽帧 → 每帧一条 ImageRecord
#   ③ 识别：recognition.recognize_image() 调模型 → 存 recognition_runs + detections → 出结果图
# 之后详情页通过 /images/file/<id>/<kind> 输出原图/结果图，路径只从数据库取，防穿越。
# =============================================================================
from flask import (Blueprint, abort, current_app, flash, jsonify, redirect, render_template,
                   request, send_file, url_for)

from ..extensions import db
from ..models import Detection, IMAGE_STATUSES, ImageRecord, InspectionPlan, Orchard, Plot
from ..services import detector
from ..services.recognition import recognize_image
from ..services.storage import UploadError, delete_file, resolve, save_upload, save_video
from ..services.video import VideoError, extract_frames
from ..utils import FormError, get_float, get_int, get_str

bp = Blueprint("images", __name__, url_prefix="/images")


@bp.route("/")
def index():
    """影像列表：按果园/地块/批次/识别状态/归档/异常筛选，每页 24 张。
    注意 join：影像本身没有果园字段，要通过所属巡检计划去关联。"""
    args = request.args
    query = ImageRecord.query.join(InspectionPlan)
    oid, pid, plan_id = (args.get(k, type=int) for k in ("orchard_id", "plot_id", "plan_id"))
    if oid:
        query = query.filter(InspectionPlan.orchard_id == oid)
    if pid:
        query = query.filter(InspectionPlan.plot_id == pid)
    if plan_id:
        query = query.filter(ImageRecord.plan_id == plan_id)
    if args.get("status") in IMAGE_STATUSES:                          # 只接受三种合法状态
        query = query.filter(ImageRecord.status == args["status"])
    if args.get("archived") in ("0", "1"):                            # 1=只看归档，0=只看未归档
        query = query.filter(ImageRecord.archived == (args["archived"] == "1"))
    if args.get("abnormal") == "1":
        query = query.filter(ImageRecord.is_abnormal.is_(True))
    page = query.order_by(ImageRecord.id.desc()).paginate(page=args.get("page", 1, type=int),
                                                         per_page=24, error_out=False)  # 页码越界不 404
    return render_template("images/index.html", page=page, orchards=Orchard.query.all(),
                           plots=Plot.query.all(), plans=InspectionPlan.query.all(),
                           statuses=IMAGE_STATUSES, args=args)


@bp.route("/upload", methods=["GET", "POST"])
def upload():
    """上传影像：GET 显示表单，POST 收图片 + 视频。
    任何一个文件失败都不影响其它文件：失败信息收集到 errors，最后一起 flash。"""
    plans = InspectionPlan.query.filter(InspectionPlan.status != "已取消") \
        .order_by(InspectionPlan.id.desc()).all()          # 已取消的批次不再接收影像
    if request.method == "POST":
        # ① 先解析表单里的公共字段（批次、样本树数、坐标、采集方式）
        try:
            plan_id = get_int(request.form, "plan_id", "巡检计划", required=True)
            sample_trees = get_int(request.form, "sample_trees", "每图样本树数")
            lat = get_float(request.form, "latitude", "纬度", min_value=-90)
            lng = get_float(request.form, "longitude", "经度", min_value=-180)
            source = get_str(request.form, "source", "采集方式", max_len=20)
        except FormError as e:
            flash(str(e), "danger")
            return render_template("images/upload.html", plans=plans, status=detector.detector_status())
        plan = db.session.get(InspectionPlan, plan_id)
        if not plan or plan.status == "已取消":
            flash("巡检计划不存在或已取消", "danger")
            return redirect(url_for("images.upload"))
        files = [f for f in request.files.getlist("files") if f and f.filename]
        videos = [f for f in request.files.getlist("videos") if f and f.filename]
        if not files and not videos:
            flash("请选择要上传的图片或视频", "warning")
            return redirect(url_for("images.upload", plan_id=plan_id))
        saved, errors, image_saved, frame_total = [], [], 0, 0

        # ② 逐张处理图片：校验 → 存盘 → 建记录。单张失败只记错误，不中断整批
        for f in files:
            try:
                meta = save_upload(f)
            except UploadError as e:
                errors.append(str(e))
                continue
            exif_lat = meta.pop("exif_lat", None)      # pop 掉，避免和下面的 latitude 参数冲突
            exif_lng = meta.pop("exif_lng", None)
            img = ImageRecord(plan_id=plan_id, sample_trees=sample_trees, source=source,
                              latitude=lat if lat is not None else exif_lat,   # 手填优先，其次 EXIF
                              longitude=lng if lng is not None else exif_lng, **meta)
            db.session.add(img)
            saved.append(img)
            image_saved += 1

        # ③ 逐段处理视频：存原视频 → 均匀抽帧 → 每帧当成一张影像入库
        for f in videos:
            try:
                vmeta = save_video(f)
            except UploadError as e:
                errors.append(str(e))
                continue
            try:
                frames = extract_frames(vmeta["stored_path"])
            except VideoError as e:
                errors.append(f"{vmeta['original_name']}：{e}")
                continue
            for fr in frames:
                second = fr.pop("second", 0)           # 取出"第几秒"，其余字段直接给 ImageRecord
                img = ImageRecord(plan_id=plan_id, sample_trees=sample_trees,
                                  source="视频抽帧",   # 单独标来源，方便和照片区分
                                  remark=f"来自视频 {vmeta['original_name']} 第 {second:g} 秒",
                                  **fr)
                db.session.add(img)
                saved.append(img)
                frame_total += 1
            flash(f"视频「{vmeta['original_name']}」按时间均匀抽帧 {len(frames)} 张", "info")

        # ④ 有影像进来，计划自动从“待执行”变成“进行中”
        if saved and plan.status == "待执行":
            plan.status = "进行中"
        db.session.commit()

        # ⑤ 汇总提示：成功几张图片、几张抽帧；失败的一条条列出
        if saved:
            parts = []
            if image_saved:
                parts.append(f"{image_saved} 张图片")
            if frame_total:
                parts.append(f"{frame_total} 张视频抽帧")
            flash("成功上传 " + "、".join(parts), "success")
        for e in errors:
            flash(e, "danger")

        # ⑥ 勾选了“上传后立即自动识别”就对刚存的全部影像跑一遍模型
        if saved and request.form.get("auto_recognize"):
            ok = sum(recognize_image(img).status == "成功" for img in saved)
            flash(f"自动识别完成：成功 {ok} 张，失败 {len(saved) - ok} 张",
                  "success" if ok == len(saved) else "warning")
        return redirect(url_for("plans.detail", pid=plan_id))   # 回批次详情看进度

    return render_template("images/upload.html", plans=plans,
                           selected=request.args.get("plan_id", type=int),
                           status=detector.detector_status())


@bp.route("/<int:iid>")
def detail(iid):
    """影像详情：默认显示最新一次识别；带 ?run_id= 可看历史某次。"""
    image = db.get_or_404(ImageRecord, iid)
    run_id = request.args.get("run_id", type=int)
    run = image.runs.filter_by(id=run_id).first() if run_id else image.runs.first()
    return render_template("images/detail.html", image=image, run=run, runs=image.runs.all(),
                           status=detector.detector_status())


@bp.route("/file/<int:iid>/<kind>")
def file(iid, kind):
    """安全地输出原图或结果图（路径来自数据库，不接受用户路径）。
    kind 只允许 original / result；其它值 404，防止被当成任意文件读取入口。"""
    image = db.get_or_404(ImageRecord, iid)
    if kind == "original":
        rel = image.stored_path
    elif kind == "result":
        run = image.runs.filter_by(id=request.args.get("run_id", type=int)).first() \
            if request.args.get("run_id") else image.latest_run
        rel = run.result_path if run else None
    else:
        abort(404)
    if not rel:
        abort(404)
    path = resolve(rel)                  # storage.resolve 会挡住 ../ 这类路径穿越
    if not path.is_file():
        abort(404)
    return send_file(path, max_age=3600)   # 浏览器缓存 1 小时，减少重复读盘


@bp.route("/<int:iid>/detections.json")
def detections_json(iid):
    """返回某次识别的检测框，供前端做逐框动画（不传图片，只传坐标）。"""
    image = db.get_or_404(ImageRecord, iid)
    run_id = request.args.get("run_id", type=int)
    run = image.runs.filter_by(id=run_id).first() if run_id else image.latest_run
    if not run or run.status != "成功":
        return jsonify(ok=False, error="没有成功的识别记录"), 404
    boxes = [{"x1": d.x1, "y1": d.y1, "x2": d.x2, "y2": d.y2,
              "label": d.class_name, "conf": d.confidence, "grade": d.size_grade}
             for d in run.detections.order_by(Detection.id).all()]
    return jsonify(ok=True, run_id=run.id, width=image.width, height=image.height,
                   mode=run.mode, count=len(boxes), boxes=boxes)


@bp.route("/<int:iid>/recognize", methods=["POST"])
def recognize(iid):
    """单张识别 / 重新识别：每次生成一条新 run，旧记录保留。"""
    image = db.get_or_404(ImageRecord, iid)
    mode = request.form.get("mode", "auto")
    if mode not in ("auto", "yolo", "opencv_demo"):   # 白名单，防止拼接非法模式
        abort(400)
    run = recognize_image(image, mode)                # 业务在 services/recognition.py
    if run.status == "成功":
        flash(f"识别完成（{run.mode_label}），检测到 {run.total_count} 个目标", "success")
    else:
        flash(f"识别失败：{run.error_message}", "danger")   # 失败也留一条 run，便于排查
    return redirect(url_for("images.detail", iid=iid, run_id=run.id))


@bp.route("/plan/<int:pid>/recognize", methods=["POST"])
def recognize_plan(pid):
    """整批识别：默认只跑“还没识别成功”的影像（scope=pending），也可全跑。"""
    plan = db.get_or_404(InspectionPlan, pid)
    only_pending = request.form.get("scope", "pending") == "pending"
    query = plan.images
    if only_pending:
        query = query.filter(ImageRecord.status != "已识别")
    images = query.all()
    if not images:
        flash("没有需要识别的图片", "info")
    else:
        ok = sum(recognize_image(img, request.form.get("mode", "auto")).status == "成功"
                 for img in images)
        flash(f"批量识别完成：成功 {ok} 张，失败 {len(images) - ok} 张",
              "success" if ok == len(images) else "warning")
    return redirect(url_for("plans.detail", pid=pid))


@bp.route("/<int:iid>/update", methods=["POST"])
def update(iid):
    """保存影像信息：样本树数、备注、经纬度（不改识别结果）。"""
    image = db.get_or_404(ImageRecord, iid)
    try:
        image.sample_trees = get_int(request.form, "sample_trees", "样本树数")
        image.remark = get_str(request.form, "remark", "备注", max_len=1000)
        image.latitude = get_float(request.form, "latitude", "纬度", min_value=-90)
        image.longitude = get_float(request.form, "longitude", "经度", min_value=-180)
        db.session.commit()
        flash("影像信息已保存", "success")
    except FormError as e:
        db.session.rollback()
        flash(str(e), "danger")
    return redirect(url_for("images.detail", iid=iid))


@bp.route("/<int:iid>/toggle/<field>", methods=["POST"])
def toggle(iid, field):
    """切换开关：归档 archived / 异常 is_abnormal。
    field 只允许这两个值，其它 400，防止被当成任意字段修改入口。"""
    image = db.get_or_404(ImageRecord, iid)
    if field not in ("archived", "is_abnormal"):
        abort(400)
    setattr(image, field, not getattr(image, field))   # 布尔取反
    db.session.commit()
    names = {"archived": ("已归档", "已取消归档"), "is_abnormal": ("已标记异常", "已取消异常标记")}
    flash(names[field][0] if getattr(image, field) else names[field][1], "success")
    return redirect(request.form.get("next") or url_for("images.detail", iid=iid))


@bp.route("/<int:iid>/delete", methods=["POST"])
def delete(iid):
    """删除影像：已归档的不能删（先取消归档）；删库记录后再删磁盘文件。"""
    image = db.get_or_404(ImageRecord, iid)
    if image.archived:
        flash("已归档的影像不能删除，请先取消归档", "warning")
        return redirect(url_for("images.detail", iid=iid))
    plan_id = image.plan_id                       # 先记下，删完要跳回批次
    files = [image.stored_path] + [r.result_path for r in image.runs]   # 原图 + 各次结果图
    db.session.delete(image)                      # 关联的 runs/detections 由 cascade 连带删
    db.session.commit()
    for rel in files:
        delete_file(rel)                          # 数据库删成功后再删文件，文件缺失也不报错
    flash("影像及其识别记录已删除", "success")
    return redirect(url_for("plans.detail", pid=plan_id))
