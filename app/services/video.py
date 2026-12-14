# =============================================================================
# services/video.py —— 巡检视频抽帧（轻量版）
#
# 设计取舍：不自建视频表、不做逐帧全量入库，而是把一段视频按时间**均匀**抽成
# 若干张图片，交给现有的“影像 → 识别 → 复核 → 追溯”流程直接复用。
#
# 为什么不能逐帧入库：同一颗果会出现在几十帧里，统计会翻好几倍。
# 所以抽帧结果标注 source="视频抽帧"，估产时以单帧或人工复核为准（页面有提示）。
# =============================================================================
import uuid
from datetime import datetime
from pathlib import Path

import cv2
from flask import current_app

from .storage import resolve


class VideoError(RuntimeError):
    """视频打不开、超时长、抽不到画面等错误，路由层捕获后转成中文提示。"""
    pass


def _save_jpeg(frame, rel_path):
    """保存 BGR 帧（走 imencode + tofile，避免 cv2.imwrite 在中文路径下失败）。
    quality=90：抽帧只用于识别，90 足够且体积可控。"""
    full = resolve(rel_path)
    full.parent.mkdir(parents=True, exist_ok=True)
    ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
    if not ok:
        raise VideoError("画面编码失败")
    buf.tofile(str(full))
    return full.stat().st_size


def video_meta(rel_path):
    """读取时长/分辨率，用于前端提示与超长校验。
    注意：FPS 为 0 时（部分容器读不到）用帧数兜底为 0，避免除零。"""
    path = resolve(rel_path)
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise VideoError("视频无法解码（可能缺少对应编码器）")
    fps = cap.get(cv2.CAP_PROP_FPS) or 0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    cap.release()
    duration = (total / fps) if fps else 0
    return {"fps": round(fps, 2), "frames": total, "duration": round(duration, 1),
            "width": width, "height": height}


def extract_frames(rel_path, max_frames=None):
    """按时间均匀抽帧，返回可直接构造 ImageRecord 的元数据列表。
    “均匀”指把时长等分成 N 段，每段中点取一帧（而不是只看开头几秒）。"""
    cfg = current_app.config
    max_frames = max(1, int(max_frames or cfg.get("VIDEO_MAX_FRAMES", 8)))   # 默认 8 帧
    limit_seconds = int(cfg.get("VIDEO_MAX_SECONDS", 300))                   # 默认 5 分钟上限

    info = video_meta(rel_path)
    if info["duration"] > limit_seconds:
        raise VideoError(f"视频时长 {info['duration']:.0f} 秒，超过 {limit_seconds} 秒限制，请先裁剪")
    if info["frames"] <= 0:
        raise VideoError("视频没有可读取的帧")

    count = max(1, min(max_frames, info["frames"]))    # 帧数少于 8 时不重复抽
    step = info["duration"] / count if info["duration"] else 0
    path = Path(rel_path)
    sub = datetime.now().strftime("%Y%m")              # 抽出的帧和普通原图放一起按年月归档
    frames = []

    cap = cv2.VideoCapture(str(resolve(rel_path)))
    if not cap.isOpened():
        raise VideoError("视频无法解码（可能缺少对应编码器）")
    try:
        for i in range(count):
            # 取每段的中点：第 0 段 0.5*step 秒，第 1 段 1.5*step 秒……
            second = round(i * step + step / 2, 1) if step else 0.0
            cap.set(cv2.CAP_PROP_POS_MSEC, second * 1000)   # 按毫秒定位
            ok, frame = cap.read()
            if not ok or frame is None:                     # 个别位置解码失败就跳过
                continue
            h, w = frame.shape[:2]
            rel = f"originals/{sub}/{uuid.uuid4().hex}.jpg"
            size = _save_jpeg(frame, rel)
            frames.append({
                "original_name": f"{path.stem}_帧{i + 1}.jpg",
                "stored_path": rel,
                "file_size": size,
                "width": w,
                "height": h,
                "captured_at": datetime.now(),
                "second": second,       # 第几秒，写进备注便于追溯
            })
    finally:
        cap.release()                    # 无论成功失败都释放句柄

    if not frames:
        raise VideoError("没有抽到有效画面，请换一段视频")
    return frames
