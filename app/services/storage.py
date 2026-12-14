# =============================================================================
# services/storage.py —— 上传文件的校验与安全存储
#
# 四道防线（答辩常问“用户传个木马怎么办”）：
#   1. 扩展名白名单（jpg/jpeg/png、mp4/webm/...）
#   2. 大小上限（单图 15MB、单视频 100MB）
#   3. 用 Pillow 打开验证“真实内容”，防止把 .exe 改名成 .jpg
#   4. 系统生成 UUID 文件名 + "xb" 独占写入，绝不用用户文件名、绝不覆盖已有文件
# 数据库只存相对路径；读取时 resolve() 会把路径限制在 storage/ 内，防目录穿越。
# =============================================================================
import uuid
from datetime import datetime
from pathlib import Path

from flask import current_app
from PIL import Image, UnidentifiedImageError

# Pillow 识别出的真实格式 → 允许的扩展名（用于校验“内容与扩展名是否一致”）
PIL_FORMATS = {"JPEG": {"jpg", "jpeg"}, "PNG": {"png"}}


class UploadError(ValueError):
    """上传校验失败。调用方捕获后把消息 flash 给用户。"""
    pass


def storage_root() -> Path:
    """存储根目录（storage/）的绝对路径。"""
    return Path(current_app.config["STORAGE_DIR"]).resolve()


def resolve(rel_path: str) -> Path:
    """把数据库中的相对路径解析为绝对路径，并防止路径穿越。
    例：rel='originals/202612/abc.jpg' → storage/originals/202612/abc.jpg
    如果拼出来跑到 storage 外面（../../windows/...），直接拒绝。"""
    root = storage_root()
    full = (root / rel_path).resolve()
    if root not in full.parents:          # 解析后的父目录必须仍在 storage 内
        raise UploadError("非法文件路径")
    return full


def _ext(filename: str) -> str:
    """取小写扩展名，没有点返回空串。"""
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


def save_upload(file_storage):
    """校验并保存一张上传图片，返回元数据 dict。文件名由系统生成，不使用用户文件名。"""
    # 只取文件名部分：防止客户端传 "../../evil.jpg" 这种路径
    original = (file_storage.filename or "").replace("\\", "/").split("/")[-1].strip()
    if not original:
        raise UploadError("文件名为空")
    ext = _ext(original)
    if ext not in current_app.config["ALLOWED_IMAGE_EXTENSIONS"]:
        raise UploadError(f"{original}：仅支持 JPG/JPEG/PNG 格式")

    data = file_storage.read()            # 一次性读进内存（已有大小上限保护）
    size = len(data)
    if size == 0:
        raise UploadError(f"{original}：文件为空")
    limit = current_app.config["MAX_IMAGE_SIZE"]
    if size > limit:
        raise UploadError(f"{original}：文件超过 {limit // 1024 // 1024} MB 限制")

    # 用 Pillow 校验真实内容，防止伪造扩展名
    from io import BytesIO
    try:
        with Image.open(BytesIO(data)) as img:
            fmt = img.format              # 真实格式，如 JPEG / PNG
            img.verify()                  # 完整性校验（能发现被截断/伪造的文件）
        with Image.open(BytesIO(data)) as img:
            width, height = img.size
            captured = _exif_time(img)    # 拍摄时间（有就填）
            exif_lat, exif_lng = _exif_gps(img)   # GPS 坐标（有就填）
    except (UnidentifiedImageError, OSError, SyntaxError):
        raise UploadError(f"{original}：不是有效的图片文件")
    if fmt not in PIL_FORMATS or ext not in PIL_FORMATS[fmt]:
        raise UploadError(f"{original}：文件内容与扩展名不符")   # 如 png 内容却叫 .jpg

    sub = datetime.now().strftime("%Y%m")   # 按年月分目录，避免单目录文件过多
    rel = f"originals/{sub}/{uuid.uuid4().hex}.{'jpg' if ext == 'jpeg' else ext}"
    full = resolve(rel)
    full.parent.mkdir(parents=True, exist_ok=True)
    with open(full, "xb") as fh:  # x 模式：绝不覆盖已有文件
        fh.write(data)
    return {"original_name": original[:255],   # 原名只留展示用，截断防超长
            "stored_path": rel, "file_size": size,
            "width": width, "height": height, "captured_at": captured,
            "exif_lat": exif_lat, "exif_lng": exif_lng}


def save_video(file_storage):
    """校验并保存一段巡检视频，返回元数据。视频只做抽帧归档，不单独建表。"""
    original = (file_storage.filename or "").replace("\\", "/").split("/")[-1].strip()
    if not original:
        raise UploadError("文件名为空")
    ext = _ext(original)
    allowed = current_app.config["ALLOWED_VIDEO_EXTENSIONS"]
    if ext not in allowed:
        raise UploadError(f"{original}：仅支持 " + "/".join(sorted(a.upper() for a in allowed)) + " 格式")
    data = file_storage.read()
    size = len(data)
    if size == 0:
        raise UploadError(f"{original}：文件为空")
    limit = current_app.config["MAX_VIDEO_SIZE"]
    if size > limit:
        raise UploadError(f"{original}：视频超过 {limit // 1024 // 1024} MB 限制")
    sub = datetime.now().strftime("%Y%m")
    rel = f"videos/{sub}/{uuid.uuid4().hex}.{ext}"   # 和图片分开放，便于清理
    full = resolve(rel)
    full.parent.mkdir(parents=True, exist_ok=True)
    with open(full, "xb") as fh:  # 独占创建，绝不覆盖
        fh.write(data)
    return {"original_name": original[:255], "stored_path": rel, "file_size": size}


def _exif_gps(img):
    """从 EXIF 读取 GPS（没有就返回 (None, None)），用于无人机/手机照片定位。
    EXIF 里 GPS 是“度/分/秒”三元组，要换算成十进制度；
    另有两个方向标记：南纬为负、西经为负。"""
    try:
        gps = img.getexif().get_ifd(0x8825)     # 0x8825 是 GPS IFD 的 tag
        if not gps:
            return None, None

        def deg(values):
            d, m, s = (float(v) for v in values)
            return d + m / 60 + s / 3600        # 度分秒 → 十进制

        lat = deg(gps[2])
        lng = deg(gps[4])
        if str(gps.get(1, "N")).upper().startswith("S"):
            lat = -lat
        if str(gps.get(3, "E")).upper().startswith("W"):
            lng = -lng
        return round(lat, 6), round(lng, 6)     # 6 位小数约 0.1 米精度
    except Exception:
        return None, None                       # EXIF 千奇百怪，解析失败就当没有


def _exif_time(img):
    """读取拍摄时间（EXIF tag 306，格式 2026:01:01 12:00:00）；失败返回 None。"""
    try:
        raw = img.getexif().get(306)  # DateTime
        return datetime.strptime(raw, "%Y:%m:%d %H:%M:%S") if raw else None
    except Exception:
        return None


def delete_file(rel_path):
    """删除一个存储文件；路径非法或文件不存在都静默跳过（删除失败不该影响业务）。"""
    if not rel_path:
        return
    try:
        p = resolve(rel_path)
        if p.is_file():
            p.unlink()
    except UploadError:
        pass
