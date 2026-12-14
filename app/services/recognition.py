# =============================================================================
# services/recognition.py —— 识别编排（调模型 + 落库）
#
# 一次识别的完整事务：
#   1. 新建一条 RecognitionRun（状态先写“失败”，成功后再改）
#   2. 调 detector 推理，拿到框列表
#   3. 画结果图存到 storage/results/
#   4. 写统计字段（总数/类别/大小/成熟度）和每个检测框
#   5. 回写图片状态、计划状态
# 任何一步异常都只把错误写进 run.error_message，不向上抛——批量识别不会因一张图失败而中断。
# =============================================================================
import uuid
from collections import Counter
from datetime import datetime

from ..extensions import db
from ..models import Detection, RecognitionRun
from . import detector
from .storage import resolve

# Detection 表里有、而 detector 输出里也有的字段（用于 ** 批量赋值）
DET_FIELDS = ("class_id", "class_name", "confidence", "x1", "y1", "x2", "y2",
              "area_ratio", "size_grade", "maturity")


def recognize_image(image, mode="auto"):
    """对一张影像执行识别，生成新的 RecognitionRun（失败也记录原因）。返回 run。"""
    # 先建 run 并标记失败：万一推理抛异常，这条记录也能留下来用于排查
    run = RecognitionRun(image_id=image.id, mode="yolo" if mode == "auto" else mode, status="失败")
    try:
        run.mode = detector.resolve_mode(mode)          # auto：有模型用 yolo，否则按配置退回演示
        out = detector.detect(resolve(image.stored_path), run.mode)   # 读图 + 推理
        dets = out["detections"]
        # 结果图按 年月/随机名 存，保证不重名、便于按月归档
        rel = f"results/{datetime.now():%Y%m}/{uuid.uuid4().hex}.jpg"
        detector.draw_result(out["image"], dets, resolve(rel), demo=run.mode != "yolo")
        # 把模型/设备/阈值/耗时/结果图路径都记下来，便于复现
        run.model_name = out["model_name"]
        run.device = out["device"]
        run.conf_threshold = out["conf"]
        run.duration_ms = out["duration_ms"]
        run.result_path = rel
        run.total_count = len(dets)
        # 三种统计：类别、相对大小、颜色估算成熟度（后两个是 detector 后处理算的）
        run.class_counts = dict(Counter(d["class_name"] for d in dets))
        run.size_counts = dict(Counter(d["size_grade"] for d in dets))
        run.maturity_counts = dict(Counter(d["maturity"] for d in dets))
        run.status = "成功"
        # 逐框入库：用 DET_FIELDS 白名单过滤，避免把无关字段塞进表
        for d in dets:
            run.detections.append(Detection(**{k: d[k] for k in DET_FIELDS}))
    except Exception as e:  # 记录失败原因，不中断批量识别
        run.error_message = str(e)[:1000]               # 截断，防止超长错误占满字段
    db.session.add(run)
    db.session.flush()                                  # flush 后才能查到 latest_run
    # 图片状态：有成功记录就是“已识别”，否则“识别失败”
    image.status = "已识别" if image.latest_run is not None else "识别失败"
    if image.plan.status == "待执行":                    # 第一次识别即视为开始执行
        image.plan.status = "进行中"
    db.session.commit()
    return run
