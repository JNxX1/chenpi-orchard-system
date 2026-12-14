# =============================================================================
# services/frames.py —— 实时识别的“帧解码”
#
# 浏览器把 canvas 截的一帧转成 data:image/jpeg;base64,... 发过来，
# 这里把它变成 OpenCV 能用的 BGR 数组。
# 两道限制（防止有人传超大图把服务器拖死）：
#   · 原始 base64 解码后不超过 4MB
#   · 最长边缩到 1280（im.thumbnail 等比缩放，不拉伸）
# =============================================================================
import base64
import io

import cv2
import numpy as np
from PIL import Image

MAX_SIDE = 1280                     # 缩放后最长边上限（像素）
MAX_BYTES = 4 * 1024 * 1024         # 单帧 base64 解码后的字节上限 = 4MB


class FrameError(ValueError):
    """帧数据不合法（空、不是 base64、太大、解不出图片），路由返回 400。"""
    pass


def decode_data_url(data_url):
    """data URL → BGR ndarray。
    兼容带 "data:image/jpeg;base64," 前缀和纯 base64 两种写法。"""
    if not isinstance(data_url, str) or not data_url:
        raise FrameError("缺少图像数据")
    if "," in data_url:                      # 去掉 "data:image/jpeg;base64," 前缀
        data_url = data_url.split(",", 1)[1]
    try:
        raw = base64.b64decode(data_url, validate=True)   # validate=True：非法字符直接报错
    except (ValueError, TypeError) as exc:
        raise FrameError("画面解析失败") from exc
    if len(raw) > MAX_BYTES:
        raise FrameError("画面过大")
    try:
        with Image.open(io.BytesIO(raw)) as im:
            im = im.convert("RGB")           # 统一成 RGB，去掉透明通道等
            im.thumbnail((MAX_SIDE, MAX_SIDE))   # 等比缩小到最长边 1280
            # PIL 是 RGB，OpenCV 用 BGR，所以转换一下
            return cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR)
    except Exception as exc:
        raise FrameError("画面解析失败") from exc
