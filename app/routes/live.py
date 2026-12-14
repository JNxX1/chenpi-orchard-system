# =============================================================================
# routes/live.py —— 实时识别（摄像头 / 图片 / 视频逐帧）
#
# 特点：**不写数据库**。浏览器把每一帧压成 base64 发过来，服务端推理后只回坐标，
# 前端在 canvas 上画框。这样帧多、噪声大也不会污染正式台账。
# 正式数据仍走“影像管理 → 上传”（有文件、有记录、可追溯）。
# =============================================================================
from flask import Blueprint, jsonify, render_template, request

from ..models import Orchard
from ..services import detector
from ..services.frames import FrameError, decode_data_url
from ..services.tracker import TrackerRegistry

bp = Blueprint("live", __name__, url_prefix="/live")
# 跟踪器注册表：按浏览器会话保存跨帧的轨迹，用来统计“近似唯一果数”
_TRACKERS = TrackerRegistry()


@bp.route("/")
def index():
    """实时识别页：把果园名和株数带过去，前端做“全园产量试算”。"""
    orchards = [{"name": o.name, "trees": o.expected_trees or o.plot_tree_total or 0}
                for o in Orchard.query.order_by(Orchard.id).all()]
    return render_template("live.html", status=detector.detector_status(), orchards=orchards)


@bp.route("/detect", methods=["POST"])
def detect():
    """单帧检测接口：收 base64 图片 → 解码 → 推理 → 返回框坐标 JSON。"""
    data = request.get_json(silent=True) or {}          # silent=True：不是 JSON 也不抛异常
    try:
        frame = decode_data_url(data.get("image"))      # base64 → BGR 图，限 4MB / 最长边 1280
    except FrameError as exc:
        return jsonify(ok=False, error=str(exc)), 400    # 帧不合法：客户端错误
    try:
        mode = detector.resolve_mode("auto")            # 有模型用 YOLO，否则按配置退回演示
        out = detector.detect_array(frame, mode)        # 对内存里的图推理，不落盘
    except Exception as e:  # 模型缺失或推理失败
        return jsonify(ok=False, error=str(e)[:200]), 500
    h, w = frame.shape[:2]
    # 只回前端画框需要的字段；最多 120 个框，避免一帧传太多数据
    boxes = [{"x1": round(d["x1"], 1), "y1": round(d["y1"], 1),
              "x2": round(d["x2"], 1), "y2": round(d["y2"], 1),
              "label": d["class_name"],
              "conf": None if d["confidence"] is None else round(float(d["confidence"]), 3),
              "grade": d["size_grade"], "maturity": d.get("maturity") or "未知"}
             for d in out["detections"][:120]]
    session = str(data.get("session") or "").strip()[:64]   # 前端生成的会话 id，用于跨帧跟踪
    unique = active = None
    if session:
        # 同一个会话内做 IoU 跟踪：连续 3 帧命中才算一个目标，得到“累计去重数”
        tracked = _TRACKERS.update(session, boxes, reset=bool(data.get("reset")))
        unique, active = tracked["unique"], tracked["active"]
    return jsonify(ok=True, mode=out["model_name"], demo=out.get("demo", mode != "yolo"),
                   count=len(boxes), boxes=boxes, width=w, height=h,
                   ms=out["duration_ms"], tracking=bool(session),
                   unique=unique, active=active)
