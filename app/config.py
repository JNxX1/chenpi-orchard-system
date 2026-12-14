# =============================================================================
# config.py —— 全项目配置中心
# 所有可调参数（数据库路径、上传限制、模型、天气、大模型、登录）都在这里；
# 值优先从环境变量 / .env 读，读不到用代码里的默认值，所以换电脑只改 .env。
# 用法：create_app() 里 app.config.from_object(Config)。
# =============================================================================
import os
from datetime import timedelta
from pathlib import Path

# 项目根目录（config.py 在 app/ 下，parent.parent 就是项目根）
BASE_DIR = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# 三个小工具：把环境变量安全地转成 bool / float / int
# 目的：.env 里写错了（比如 MODEL_CONF=abc）也不能让系统启动失败
# ---------------------------------------------------------------------------
def _env_bool(name, default=False):
    """读布尔型环境变量：1/true/yes/on 算 True，其余算 False。"""
    val = os.environ.get(name)
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


def _env_float(name, default):
    """读浮点型环境变量：转换失败就退回默认值，不抛异常。"""
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return float(default)


def _env_int(name, default):
    """读整型环境变量：先转 float 再转 int，兼容写 "16.0" 的情况。"""
    try:
        return int(float(os.environ.get(name, default)))
    except (TypeError, ValueError):
        return int(default)


class Config:
    # ---------------- 基础：密钥与数据库 ----------------
    # SECRET_KEY 用来给 session cookie 签名，泄露等于登录态可被伪造；正式用请改 .env
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-change-me")
    # 数据库地址：默认 SQLite，就是一个文件 instance/orchard.db，拷走即可带走全部数据
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL", "sqlite:///" + str(BASE_DIR / "instance" / "orchard.db")
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False       # 关掉无用的变更追踪，省内存
    # SQLite 默认写锁等待时间太短，Navicat 同时查看时容易 database is locked
    if SQLALCHEMY_DATABASE_URI.startswith("sqlite"):
        SQLALCHEMY_ENGINE_OPTIONS = {"connect_args": {"timeout": 15}}   # 写锁最多等 15 秒

    # ---------------- 文件存储：图片 ----------------
    STORAGE_DIR = BASE_DIR / os.environ.get("STORAGE_DIR", "storage")  # 相对路径以项目根目录为准
    ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png"}                  # 允许上传的图片后缀
    MAX_IMAGE_SIZE = int(os.environ.get("MAX_IMAGE_SIZE_MB", "15")) * 1024 * 1024   # 单张 15MB
    MAX_CONTENT_LENGTH = int(os.environ.get("MAX_UPLOAD_TOTAL_MB", "200")) * 1024 * 1024  # 单次请求 200MB

    # ---------------- 文件存储：巡检视频（轻量版） ----------------
    # 只做"抽帧归档"：视频存 videos/，抽出的帧当普通图片走识别流程，不单独建视频表
    ALLOWED_VIDEO_EXTENSIONS = {"mp4", "mov", "webm", "mkv", "avi"}
    MAX_VIDEO_SIZE = int(os.environ.get("MAX_VIDEO_SIZE_MB", "100")) * 1024 * 1024  # 单段 100MB
    VIDEO_MAX_FRAMES = int(os.environ.get("VIDEO_MAX_FRAMES", "8"))                # 每段最多抽 8 帧
    VIDEO_MAX_SECONDS = int(os.environ.get("VIDEO_MAX_SECONDS", "300"))            # 视频最长 5 分钟

    # ---------------- AI 识别（YOLOv8） ----------------
    MODEL_PATH = str(BASE_DIR / os.environ.get("MODEL_PATH", "models/chenpigan_best.pt"))  # 权重路径
    MODEL_CONF = float(os.environ.get("MODEL_CONF", "0.25"))     # 置信度阈值：越高框越少越准
    MODEL_IOU = float(os.environ.get("MODEL_IOU", "0.45"))       # NMS 的 IoU 阈值：抑制重叠框
    MODEL_IMGSZ = int(os.environ.get("MODEL_IMGSZ", "960"))      # 推理分辨率，密集小目标可调大
    MODEL_DEVICE = os.environ.get("MODEL_DEVICE", "")            # "" 自动，"cpu"，"0" 用第一张显卡
    # 模型说明：加载模型后显示在页面提示条里，用于说明模型来源与适用边界
    MODEL_NOTE = os.environ.get("MODEL_NOTE", "")
    # 是否允许使用 OpenCV 颜色阈值演示模式（非深度学习，结果明确标注为演示）
    ALLOW_DEMO_DETECTOR = _env_bool("ALLOW_DEMO_DETECTOR", True)
    # 相对大小分级阈值：检测框面积占整幅图像面积的比例
    SIZE_GRADE_THRESHOLDS = (0.002, 0.008)  # <小, 中间为中, >大

    # ---------------- 智能助手（本地大模型 / OpenAI 兼容） ----------------
    # 默认接本机 Ollama；也可切到任意 OpenAI 兼容接口（DeepSeek、通义、Moonshot 等）
    LLM_PROVIDER = os.environ.get("LLM_PROVIDER", "ollama")   # ollama / openai（OpenAI 兼容）
    LLM_BASE_URL = os.environ.get("LLM_BASE_URL", "http://127.0.0.1:11434")  # 模型服务地址
    LLM_MODEL = os.environ.get("LLM_MODEL", "qwen3:8b")       # 模型名，要和 Ollama 里的一致
    LLM_API_KEY = os.environ.get("LLM_API_KEY", "")           # OpenAI 兼容接口才需要
    # 可选：公开追溯二维码使用的访问地址，例如 http://192.168.1.20:5000
    PUBLIC_BASE_URL = os.environ.get("PUBLIC_BASE_URL", "")
    LLM_TIMEOUT = int(os.environ.get("LLM_TIMEOUT", "120"))   # 大模型超时（秒），本地 8B 首次加载慢
    LLM_ENABLED = _env_bool("LLM_ENABLED", True)              # 关掉后助手自动退回规则问答

    # ---------------- 登录与用户 ----------------
    # 本地单机部署；生产环境请用环境变量覆盖 SECRET_KEY 和初始密码
    AUTH_ENABLED = _env_bool("AUTH_ENABLED", True)            # 关掉后所有页面免登录（仅演示用）
    ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")      # 首次启动创建的管理员账号
    ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")   # 首次启动的管理员初始密码
    SESSION_COOKIE_HTTPONLY = True          # JS 读不到 cookie，降低 XSS 风险
    SESSION_COOKIE_SAMESITE = "Lax"         # 跨站请求不带 cookie，降低 CSRF 风险
    PERMANENT_SESSION_LIFETIME = timedelta(hours=int(os.environ.get("SESSION_HOURS", "8")))  # 登录 8 小时
    MAX_LOGIN_FAILURES = 5                  # 连续错 5 次后返回 429，防暴力破解

    # ---------------- 天气预警（Open-Meteo，免费无需 key） ----------------
    # 缺配置或网络不可用时页面明确降级，不编造天气
    WEATHER_ENABLED = _env_bool("WEATHER_ENABLED", True)
    WEATHER_PROVIDER = os.environ.get("WEATHER_PROVIDER", "open-meteo")
    WEATHER_BASE_URL = os.environ.get(
        "WEATHER_BASE_URL", "https://api.open-meteo.com/v1/forecast")
    WEATHER_DEFAULT_LAT = _env_float("WEATHER_DEFAULT_LAT", 22.4585)   # 默认位置：新会
    WEATHER_DEFAULT_LON = _env_float("WEATHER_DEFAULT_LON", 113.0325)
    WEATHER_DEFAULT_NAME = os.environ.get("WEATHER_DEFAULT_NAME", "广东省江门市新会区")
    WEATHER_TIMEOUT = _env_int("WEATHER_TIMEOUT", 8)                   # 请求超时（秒）
    WEATHER_CACHE_MINUTES = _env_int("WEATHER_CACHE_MINUTES", 30)      # 缓存 30 分钟
    WEATHER_FORECAST_DAYS = _env_int("WEATHER_FORECAST_DAYS", 7)       # 取未来 7 天


class TestConfig(Config):
    """测试专用配置：pytest 跑用例时用这一套，不碰正式数据库和正式模型。"""
    TESTING = True
    SECRET_KEY = "test"                 # 测试固定密钥，保证 session 可复现
    LLM_ENABLED = False                 # 测试默认不访问本机模型，需要时单独 monkeypatch
    AUTH_ENABLED = False                # 大部分业务测试直接操作页面，登录测试单独启用
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"   # 内存数据库，跑完自动消失
    WTF_CSRF_ENABLED = False            # 测试请求不带 CSRF token，避免全部失败
