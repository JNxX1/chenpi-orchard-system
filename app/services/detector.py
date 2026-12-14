# =============================================================================
# services/detector.py —— AI 识别服务：加载模型、推理、后处理、画结果图
#
# 两种后端：
#   yolo        ：加载 MODEL_PATH 指定的 Ultralytics YOLOv8 权重做真实推理
#   opencv_demo ：OpenCV HSV 颜色阈值 + 轮廓筛选，仅用于“没有权重”时演示流程，
#                 不是深度学习模型，数据库和页面都会标注“演示”
#
# 关键设计：
#   · 模型按文件 mtime 缓存（_model_cache），不会每个请求都重新加载
#   · detections 只给框和类别；大小、成熟度是这里**后处理**算的，不是模型输出
#   · 画结果图用 Pillow（中文标注需要 TTF 字体），不是 OpenCV putText
# =============================================================================
import threading
import time
from pathlib import Path

import cv2
import numpy as np
from flask import current_app
from PIL import Image, ImageDraw, ImageFont

_lock = threading.Lock()          # 多线程同时首次加载模型时，保证只加载一次
_model_cache = {}  # {model_path: (mtime, model)}  文件没变就复用同一个模型对象

# 中文字体候选（Windows 黑体/雅黑，Linux 文泉驿），按顺序找第一个存在的
FONT_CANDIDATES = ["C:/Windows/Fonts/simhei.ttf", "C:/Windows/Fonts/msyh.ttc",
                   "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc"]
# 画框配色（BGR/RGB 通用元组），第 i 个类别用第 i 种颜色
PALETTE = [(255, 99, 71), (50, 205, 50), (30, 144, 255), (255, 215, 0),
           (186, 85, 211), (0, 206, 209), (255, 140, 0), (220, 20, 60)]


class DetectorError(RuntimeError):
    """模型缺失、推理失败、图片读不出来等错误，路由层捕获后提示用户。"""
    pass


# 判断 ultralytics 是否装了（不抛异常，只返回 True/False）
def ultralytics_available():
    try:
        import ultralytics  # noqa: F401
        return True
    except Exception:
        return False


# 模型状态汇总：给页面提示条和 /api/model-status 用，不加载模型（只看文件在不在）
def detector_status():
    cfg = current_app.config
    path = Path(cfg["MODEL_PATH"])
    status = {
        "model_path": str(path),
        "model_exists": path.is_file(),
        "ultralytics": ultralytics_available(),
        "conf": cfg["MODEL_CONF"],
        "imgsz": cfg.get("MODEL_IMGSZ", 640),
        "device": cfg["MODEL_DEVICE"] or "自动",
        "demo_allowed": cfg["ALLOW_DEMO_DETECTOR"],
        "loaded": str(path) in _model_cache,
        "class_names": None,
        "note": cfg.get("MODEL_NOTE", ""),
    }
    status["yolo_ready"] = status["model_exists"] and status["ultralytics"]
    if status["loaded"]:
        status["class_names"] = list(_model_cache[str(path)][1].names.values())
    return status


# 模型不可用时给一句能指导操作的中文原因
def _missing_msg(st):
    if not st["ultralytics"]:
        return "未安装 ultralytics，无法使用 YOLO 模型（pip install ultralytics）"
    return f"未找到模型权重文件：{st['model_path']}，请将训练好的 .pt 文件放到该位置或设置 MODEL_PATH"


# 决定这次用哪种后端：auto 优先真模型；显式要求 yolo 却没有模型就报错；
# 只有允许演示时才退回 opencv_demo
def resolve_mode(requested="auto"):
    """auto：有模型用 YOLO，否则在允许时退回演示模式。"""
    st = detector_status()
    if requested in ("auto", "yolo") and st["yolo_ready"]:
        return "yolo"
    if requested == "yolo" or not st["demo_allowed"]:
        raise DetectorError(_missing_msg(st))
    return "opencv_demo"


# 加载模型并缓存：文件 mtime 没变就复用，避免每个请求都读 6MB 权重；
# 换了权重文件（mtime 变）会自动重新加载
def get_yolo_model():
    path = current_app.config["MODEL_PATH"]
    p = Path(path)
    if not p.is_file():
        raise DetectorError(_missing_msg(detector_status()))
    mtime = p.stat().st_mtime
    with _lock:
        cached = _model_cache.get(path)
        if cached and cached[0] == mtime:
            return cached[1]
        try:
            from ultralytics import YOLO
        except Exception as e:
            raise DetectorError(f"ultralytics 导入失败：{e}")
        model = YOLO(path)
        _model_cache[path] = (mtime, model)
        return model


# 读图：用 np.fromfile + cv2.imdecode，绕开 cv2.imread 在中文路径下返回 None 的问题
def read_image(path):
    """兼容中文路径的读图（返回 BGR）。"""
    data = np.fromfile(str(path), dtype=np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if img is None:
        raise DetectorError("图片读取失败")
    return img


# 相对大小分级：阈值 (小, 大) 来自 config，默认 <0.2% 算小、>0.8% 算大；
# 这是“框占整图比例”，同一颗果拍近/拍远结果不同，所以只能叫相对大小
def size_grade(area_ratio):
    """相对大小等级：基于检测框像素面积占整图比例，不代表真实果径。"""
    small, large = current_app.config["SIZE_GRADE_THRESHOLDS"]
    if area_ratio < small:
        return "小"
    if area_ratio > large:
        return "大"
    return "中"


# 颜色估算成熟度：把框内像素转 HSV，数“橙黄”和“绿”各多少，按比例判青/转色/成熟。
# 阈值 0.55 / 0.2 是经验值：橙黄占比越高越熟；总像素少于 20 个就判“未知”
def maturity_grade(img, det):
    """按检测框内颜色占比估算成熟度：青 / 转色 / 成熟。

    这不是模型分类：只统计框内橙黄色与绿色像素的比例，青果、逆光、套袋都会影响结果，
    页面上统一标注“颜色估算”。
    """
    h, w = img.shape[:2]
    x1 = max(0, min(w - 1, int(det["x1"])))
    x2 = max(x1 + 1, min(w, int(det["x2"])))
    y1 = max(0, min(h - 1, int(det["y1"])))
    y2 = max(y1 + 1, min(h, int(det["y2"])))
    roi = img[y1:y2, x1:x2]
    if roi.size == 0:
        return "未知"
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    hue, sat, val = cv2.split(hsv)
    orange = int(((hue >= 5) & (hue <= 28) & (sat >= 90) & (val >= 60)).sum())
    green = int(((hue >= 30) & (hue <= 90) & (sat >= 60) & (val >= 40)).sum())
    total = orange + green
    if total < 20:
        return "未知"
    ratio = orange / total
    if ratio >= 0.55:
        return "成熟"
    if ratio >= 0.2:
        return "转色"
    return "青"


# 对图片文件识别（先读图，再走 detect_array）
def detect(image_path, mode):
    """对图片文件执行推理，返回 dict(detections, model_name, device, conf, duration_ms, image)。"""
    return detect_array(read_image(image_path), mode)


# 核心入口：对内存里的 BGR 图推理，然后统一做三项后处理（面积比 / 大小 / 成熟度）
def detect_array(img, mode):
    """对 BGR ndarray 执行推理（供实时识别等场景复用）。"""
    h, w = img.shape[:2]
    t0 = time.perf_counter()
    if mode == "yolo":
        dets, model_name, device = _detect_yolo(img)
        conf = current_app.config["MODEL_CONF"]
    elif mode == "opencv_demo":
        dets, model_name, device, conf = _detect_opencv_demo(img), "OpenCV-HSV-演示", "cpu", None
    else:
        raise DetectorError(f"未知识别模式：{mode}")
    duration = int((time.perf_counter() - t0) * 1000)
    for d in dets:
        d["area_ratio"] = (d["x2"] - d["x1"]) * (d["y2"] - d["y1"]) / float(w * h)
        d["size_grade"] = size_grade(d["area_ratio"])
        d["maturity"] = maturity_grade(img, d)
    return {"detections": dets, "model_name": model_name, "device": device,
            "conf": conf, "duration_ms": duration, "image": img}


# 设备选择：配置里写了就用配置；没写就有 CUDA 用 GPU（"0"），否则 CPU
def _pick_device(explicit):
    """未显式配置时：有 CUDA 用 0 号 GPU，否则用 CPU。"""
    if explicit:
        return explicit
    try:
        import torch
        return "0" if torch.cuda.is_available() else "cpu"
    except Exception:
        return "cpu"


# YOLO 推理：conf/iou/imgsz/device 全部来自配置；输出只取框坐标+置信度+类别 id
def _detect_yolo(img):
    cfg = current_app.config
    model = get_yolo_model()
    dev = _pick_device(cfg["MODEL_DEVICE"])
    kwargs = dict(conf=cfg["MODEL_CONF"], iou=cfg["MODEL_IOU"],
                  imgsz=cfg.get("MODEL_IMGSZ", 640), verbose=False, device=dev)
    r = model.predict(img, **kwargs)[0]
    names = r.names
    dets = []
    if r.boxes is not None:
        for xyxy, conf, cls in zip(r.boxes.xyxy.cpu().numpy(), r.boxes.conf.cpu().numpy(),
                                   r.boxes.cls.cpu().numpy()):
            cid = int(cls)
            dets.append({"class_id": cid, "class_name": str(names.get(cid, cid)),
                         "confidence": float(conf), "x1": float(xyxy[0]), "y1": float(xyxy[1]),
                         "x2": float(xyxy[2]), "y2": float(xyxy[3])})
    return dets, Path(cfg["MODEL_PATH"]).name, str(dev)


# 演示模式：HSV 找橙黄色区域 → 开闭运算去噪 → 找轮廓 → 按面积和圆度筛。
# 只对“颜色偏橙黄、形状接近圆”的目标有效，因此结果必须标注为演示
def _detect_opencv_demo(img):
    """HSV 橙黄色阈值 + 形态学 + 轮廓圆度筛选。只能检出颜色偏橙黄的近圆形区域。"""
    h, w = img.shape[:2]
    hsv = cv2.cvtColor(cv2.GaussianBlur(img, (5, 5), 0), cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, (5, 100, 90), (28, 255, 255))
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, k, iterations=2)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, k, iterations=2)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    min_area = h * w * 0.0002
    dets = []
    for c in contours:
        area = cv2.contourArea(c)
        if area < min_area:
            continue
        peri = cv2.arcLength(c, True)
        circularity = 4 * np.pi * area / (peri * peri) if peri else 0
        if circularity < 0.45:
            continue
        x, y, bw, bh = cv2.boundingRect(c)
        dets.append({"class_id": 0, "class_name": "橙色目标(演示)", "confidence": None,
                     "x1": float(x), "y1": float(y), "x2": float(x + bw), "y2": float(y + bh)})
    return dets


# 取一个能显示中文的字体：找不到就退回 PIL 默认字体（中文会显示成方框）
def _font(size):
    for f in FONT_CANDIDATES:
        if Path(f).exists():
            return ImageFont.truetype(f, size)
    return ImageFont.load_default()


# 把检测结果画到图上：框、类别+置信度、左上角“目标数”横幅（演示模式额外标注）。
# 线宽和字号按图片短边自适应，大图不至于细得看不见、小图不至于糊成一团
def draw_result(img_bgr, detections, out_path, demo=False):
    img = Image.fromarray(cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(img)
    lw = max(2, round(min(img.size) / 300))
    font = _font(max(14, round(min(img.size) / 45)))
    names = sorted({d["class_name"] for d in detections})
    for d in detections:
        color = PALETTE[names.index(d["class_name"]) % len(PALETTE)]
        draw.rectangle([d["x1"], d["y1"], d["x2"], d["y2"]], outline=color, width=lw)
        label = d["class_name"]
        if d.get("confidence") is not None:
            label += f" {d['confidence']:.2f}"
        tb = draw.textbbox((0, 0), label, font=font)
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        ty = max(0, d["y1"] - th - 6)
        draw.rectangle([d["x1"], ty, d["x1"] + tw + 4, ty + th + 6], fill=color)
        draw.text((d["x1"] + 2, ty), label, fill=(255, 255, 255), font=font)
    banner = f"目标数：{len(detections)}"
    if demo:
        banner += "  [演示模式·非深度学习模型]"
    bfont = _font(max(16, round(min(img.size) / 30)))
    tb = draw.textbbox((0, 0), banner, font=bfont)
    draw.rectangle([0, 0, tb[2] + 16, tb[3] + 12], fill=(0, 0, 0))
    draw.text((8, 4), banner, fill=(255, 255, 0), font=bfont)
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, "JPEG", quality=90)
