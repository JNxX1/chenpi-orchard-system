# =============================================================================
# models.py —— 数据库表结构（ORM 模型）
#
# 一个类 = 一张表，一个属性 = 一列。用 Python 写查询（Orchard.query.count()），
# SQLAlchemy 会翻译成 SQL，不用手写 SELECT。
#
# 共 11 张表，业务主线是：
#   果园 Orchard → 地块 Plot → 巡检计划 InspectionPlan → 影像 ImageRecord
#        → 识别批次 RecognitionRun → 检测框 Detection → 估产 YieldEstimate
#   另外：采收 HarvestRecord、报表 ReportRecord、天气缓存 WeatherCache、用户 User
#
# 两种“派生数据”不存表、用 @property 现算：
#   ImageRecord.latest_run（最新一次成功识别）、YieldEstimate.interval（泊松区间）
# =============================================================================
import math
from datetime import datetime

from .extensions import db


def now():
    """统一的时间函数：作为 created_at / updated_at 的默认值，方便测试替换。"""
    return datetime.now()


class TimestampMixin:
    """给表加创建/更新时间。inherit 这个类的表都自动有这两列。"""
    created_at = db.Column(db.DateTime, default=now, nullable=False)              # 插入时自动填
    updated_at = db.Column(db.DateTime, default=now, onupdate=now, nullable=False)  # 每次更新自动刷新


class Orchard(TimestampMixin, db.Model):
    """果园：业务主线的第一层，下面挂地块和巡检计划。"""
    __tablename__ = "orchards"
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(32), unique=True, nullable=False)   # 果园编号，全局唯一
    name = db.Column(db.String(100), nullable=False)
    region = db.Column(db.String(200))            # 地址/区域
    area_mu = db.Column(db.Float)                  # 面积（亩）
    variety = db.Column(db.String(50), default="茶枝柑")   # 品种，默认茶枝柑
    planting_date = db.Column(db.Date)             # 种植时间
    density = db.Column(db.Float)                  # 种植密度（株/亩）
    expected_trees = db.Column(db.Integer)         # 预计株数，全园估产要用
    remark = db.Column(db.Text)
    # 果园坐标：用于天气预警定位（空则用 .env 的默认位置）
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    is_demo = db.Column(db.Boolean, default=False, nullable=False)  # 演示数据标记，页面显示“演示”角标

    # 一对多：orchard.plots 拿到该果园所有地块；Plot.orchard 反向拿到果园
    plots = db.relationship("Plot", backref="orchard", lazy="dynamic", order_by="Plot.code")
    plans = db.relationship("InspectionPlan", backref="orchard", lazy="dynamic")

    @property
    def plot_tree_total(self):
        """把下属地块的株数加起来：果园没填预计株数时，估产用它兜底。"""
        return sum(p.tree_count or 0 for p in self.plots)


class Plot(TimestampMixin, db.Model):
    """地块：必须属于某个果园；同一果园内编号唯一（数据库约束兜底）。"""
    __tablename__ = "plots"
    __table_args__ = (db.UniqueConstraint("orchard_id", "code", name="uq_plot_code"),)
    id = db.Column(db.Integer, primary_key=True)
    orchard_id = db.Column(db.Integer, db.ForeignKey("orchards.id"), nullable=False, index=True)
    code = db.Column(db.String(32), nullable=False)
    name = db.Column(db.String(100))
    area_mu = db.Column(db.Float)
    tree_count = db.Column(db.Integer)             # 该地块实际株数，地块级估产用
    variety = db.Column(db.String(50))
    # 预留地理坐标（无真实定位数据时为空）
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    remark = db.Column(db.Text)
    is_demo = db.Column(db.Boolean, default=False, nullable=False)

    plans = db.relationship("InspectionPlan", backref="plot", lazy="dynamic")

    @property
    def label(self):
        """页面上的显示名：编号 + 名称，如 "A01 一号地"。"""
        return f"{self.code} {self.name or ''}".strip()


# 计划状态的四种取值（下拉框、校验、统计都引用这里，避免各处写死字符串）
PLAN_STATUSES = ["待执行", "进行中", "已完成", "已取消"]
# 巡检方式（采集手段）
PLAN_METHODS = ["无人机航拍", "手持拍摄", "固定摄像头", "其他"]


class InspectionPlan(TimestampMixin, db.Model):
    """巡检计划 / 批次：每个计划即一个影像采集批次。"""
    __tablename__ = "inspection_plans"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    orchard_id = db.Column(db.Integer, db.ForeignKey("orchards.id"), nullable=False, index=True)
    plot_id = db.Column(db.Integer, db.ForeignKey("plots.id"), index=True)  # 为空表示全园
    planned_date = db.Column(db.Date, nullable=False)   # 计划巡检日期
    executed_date = db.Column(db.Date)                  # 实际执行日期，标记完成时自动补
    owner = db.Column(db.String(50))                    # 负责人（自由填写）
    method = db.Column(db.String(20), default="手持拍摄")
    status = db.Column(db.String(10), default="待执行", nullable=False)
    remark = db.Column(db.Text)
    is_demo = db.Column(db.Boolean, default=False, nullable=False)

    images = db.relationship("ImageRecord", backref="plan", lazy="dynamic")

    def progress(self):
        """依据实际影像与识别记录计算进度。
        注意：进度不是人填的，是每次现算的——计划下有几张图、几张已识别。"""
        total = self.images.count()
        done = self.images.filter(ImageRecord.status == "已识别").count()
        return {"total": total, "recognized": done,
                "percent": round(done * 100 / total) if total else 0}   # 没图时进度 0，避免除零


# 影像识别状态
IMAGE_STATUSES = ["待识别", "已识别", "识别失败"]


class ImageRecord(TimestampMixin, db.Model):
    """一张影像：原图 + 元数据。识别结果不存这里，存到 RecognitionRun。"""
    __tablename__ = "images"
    id = db.Column(db.Integer, primary_key=True)
    plan_id = db.Column(db.Integer, db.ForeignKey("inspection_plans.id"), nullable=False, index=True)
    original_name = db.Column(db.String(255), nullable=False)   # 用户原始文件名，仅展示用
    stored_path = db.Column(db.String(255), unique=True, nullable=False)  # 相对 STORAGE_DIR
    file_size = db.Column(db.Integer)
    width = db.Column(db.Integer)
    height = db.Column(db.Integer)
    captured_at = db.Column(db.DateTime)          # 拍摄时间（优先读 EXIF）
    sample_trees = db.Column(db.Integer)   # 该图覆盖的样本树数量（估产用，可空）
    source = db.Column(db.String(20))      # 采集方式：无人机航拍/手持拍摄/固定摄像头/视频抽帧
    latitude = db.Column(db.Float)         # GPS（可来自 EXIF 或手工填写）
    longitude = db.Column(db.Float)
    # 说明：下面这行是历史遗留的重复声明，SQLAlchemy 只建一列，取值不受影响，保留原样
    longitude = db.Column(db.Float)
    status = db.Column(db.String(10), default="待识别", nullable=False)
    archived = db.Column(db.Boolean, default=False, nullable=False)   # 归档后不允许删除
    is_abnormal = db.Column(db.Boolean, default=False, nullable=False)  # 异常点位标记
    remark = db.Column(db.Text)
    is_demo = db.Column(db.Boolean, default=False, nullable=False)

    # 一张图可以识别多次（重新识别会新增 run），按 id 倒序，第一条就是最新的
    runs = db.relationship("RecognitionRun", backref="image", lazy="dynamic",
                           order_by="RecognitionRun.id.desc()", cascade="all, delete-orphan")

    @property
    def latest_run(self):
        """这张图最近一次“成功”的识别记录；没有返回 None。统计只认它，避免重复计数。"""
        return self.runs.filter_by(status="成功").first()


class RecognitionRun(db.Model):
    """一次识别（重新识别会产生新记录，旧记录保留）。"""
    __tablename__ = "recognition_runs"
    id = db.Column(db.Integer, primary_key=True)
    image_id = db.Column(db.Integer, db.ForeignKey("images.id"), nullable=False, index=True)
    mode = db.Column(db.String(20), nullable=False)       # yolo / opencv_demo
    model_name = db.Column(db.String(255))                # 用的哪个权重文件
    conf_threshold = db.Column(db.Float)                  # 本次用的置信度阈值
    device = db.Column(db.String(20))                     # cpu / 0
    status = db.Column(db.String(10), nullable=False)     # 成功 / 失败
    error_message = db.Column(db.Text)                    # 失败原因（失败也留记录）
    total_count = db.Column(db.Integer, default=0)        # 模型检出的目标数
    class_counts = db.Column(db.JSON, default=dict)       # {类别: 数量}
    size_counts = db.Column(db.JSON, default=dict)        # {相对大小等级: 数量}
    maturity_counts = db.Column(db.JSON, default=dict)    # {颜色估算成熟度: 数量}，非模型分类
    result_path = db.Column(db.String(255))               # 画好框的结果图（相对路径）
    duration_ms = db.Column(db.Integer)                   # 推理耗时
    # 人工复核（不覆盖模型原始结果）
    reviewed_count = db.Column(db.Integer)                # 人工复核后的果数
    review_note = db.Column(db.Text)
    reviewed_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=now, nullable=False)

    detections = db.relationship("Detection", backref="run", lazy="dynamic",
                                 cascade="all, delete-orphan")   # 删 run 时连带删框

    @property
    def effective_count(self):
        """统计口径：有人工复核用复核数，没有就用模型原始数。"""
        return self.reviewed_count if self.reviewed_count is not None else self.total_count

    @property
    def mode_label(self):
        """页面上显示“这结果是模型跑的，还是演示模式跑的”。"""
        return "YOLO 模型" if self.mode == "yolo" else "OpenCV 颜色阈值演示（非深度学习）"


class Detection(db.Model):
    """单个检测框：坐标、置信度、以及后处理算出来的大小和成熟度。"""
    __tablename__ = "detections"
    id = db.Column(db.Integer, primary_key=True)
    run_id = db.Column(db.Integer, db.ForeignKey("recognition_runs.id"), nullable=False, index=True)
    class_id = db.Column(db.Integer)
    class_name = db.Column(db.String(50))
    confidence = db.Column(db.Float)
    x1 = db.Column(db.Float)                 # 左上角 x
    y1 = db.Column(db.Float)                 # 左上角 y
    x2 = db.Column(db.Float)                 # 右下角 x
    y2 = db.Column(db.Float)                 # 右下角 y
    area_ratio = db.Column(db.Float)       # 框面积 / 图像面积
    size_grade = db.Column(db.String(10))  # 相对大小：小/中/大（基于像素占比，非真实直径）
    maturity = db.Column(db.String(10))    # 颜色估算：青/转色/成熟（非模型分类）


# 估产层级：单株 / 地块 / 全园
YIELD_LEVELS = ["单株", "地块", "全园"]


class YieldEstimate(db.Model):
    """一条估产记录：输入参数、公式、结果全部落库，保证每个数字都能复算。"""
    __tablename__ = "yield_estimates"
    id = db.Column(db.Integer, primary_key=True)
    level = db.Column(db.String(10), nullable=False)      # 单株 / 地块 / 全园
    orchard_id = db.Column(db.Integer, db.ForeignKey("orchards.id"), nullable=False, index=True)
    plot_id = db.Column(db.Integer, db.ForeignKey("plots.id"))
    plan_id = db.Column(db.Integer, db.ForeignKey("inspection_plans.id"))
    count_source = db.Column(db.String(10))     # model / reviewed：样本果数取哪一套
    sample_images = db.Column(db.Integer)       # 参与统计的影像张数
    sample_fruit_count = db.Column(db.Integer, nullable=False)   # 样本总果数
    sample_tree_count = db.Column(db.Integer, nullable=False)    # 样本树数
    avg_fruit_per_tree = db.Column(db.Float, nullable=False)     # 株均可见果数
    target_tree_count = db.Column(db.Integer, nullable=False)    # 推算到多少棵树
    correction_factor = db.Column(db.Float, nullable=False)      # 遮挡/漏检校正系数
    avg_fruit_weight_g = db.Column(db.Float, nullable=False)     # 平均单果重（克）
    est_fruit_count = db.Column(db.Float, nullable=False)        # 预计总果数
    est_yield_kg = db.Column(db.Float, nullable=False)           # 预计总产量（公斤）
    class_breakdown = db.Column(db.JSON, default=dict)  # 按类别比例拆分的预计果数
    formula = db.Column(db.Text)                        # 公式原文，答辩时可追溯
    remark = db.Column(db.Text)
    is_demo = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=now, nullable=False)

    orchard = db.relationship("Orchard")
    plot = db.relationship("Plot")
    plan = db.relationship("InspectionPlan")

    @property
    def interval(self):
        """按泊松计数近似给出产量区间与可信度，不把点估计伪装成精确值。
        思路：样本果数的标准差 ≈ √果数，放大到目标树数后换算成公斤，
        再用 1.96 倍标准误得到 95% 区间。"""
        fruit = max(int(self.sample_fruit_count or 0), 0)
        trees = max(int(self.sample_tree_count or 0), 1)      # 防除零
        est = float(self.est_yield_kg or 0)
        if not fruit or not est:                              # 没样本就没法算波动
            return {"low": 0.0, "high": 0.0, "confidence": "低",
                    "rel": 100.0, "note": "样本果数为 0，无法计算抽样波动"}
        # 标准误：√果数 / 样本树数 × 目标树数 × 校正系数
        se_count = math.sqrt(fruit) / trees * float(self.target_tree_count or 0) * float(self.correction_factor or 1)
        se_kg = se_count * float(self.avg_fruit_weight_g or 0) / 1000   # 克 → 公斤
        margin = 1.96 * se_kg                                  # 95% 置信区间半径
        rel = margin / est if est else 1.0                     # 相对误差
        low, high = max(0.0, est - margin), est + margin
        if rel <= 0.10:                                        # 误差 ≤10% 算高可信
            confidence = "高"
        elif rel <= 0.20:                                      # ≤20% 算中
            confidence = "中"
        else:
            confidence = "低"
        return {"low": round(low, 1), "high": round(high, 1),
                "confidence": confidence, "rel": round(rel * 100, 1),
                "note": "按泊松计数近似；仅反映抽样波动，不含遮挡、校正系数误差"}


class HarvestRecord(db.Model):
    """实际采收记录：用于和估产对比，补充“历史产量数据”。"""
    __tablename__ = "harvest_records"
    id = db.Column(db.Integer, primary_key=True)
    orchard_id = db.Column(db.Integer, db.ForeignKey("orchards.id"), nullable=False, index=True)
    plot_id = db.Column(db.Integer, db.ForeignKey("plots.id"))
    year = db.Column(db.Integer, nullable=False)          # 采收年份
    actual_yield_kg = db.Column(db.Float, nullable=False) # 实际采收公斤数
    avg_price = db.Column(db.Float)                       # 均价（元/公斤）
    note = db.Column(db.Text)
    is_demo = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=now, nullable=False)

    orchard = db.relationship("Orchard")
    plot = db.relationship("Plot")


class ReportRecord(db.Model):
    """导出的报表文件记录：文件存在 storage/reports，这里只存路径与参数，方便再次下载。"""
    __tablename__ = "reports"
    id = db.Column(db.Integer, primary_key=True)
    report_type = db.Column(db.String(20), nullable=False)   # inspection / grading / yield
    fmt = db.Column(db.String(10), nullable=False)           # xlsx / pdf
    title = db.Column(db.String(200))
    file_path = db.Column(db.String(255), nullable=False)    # 相对 storage 的路径
    params = db.Column(db.JSON, default=dict)                # 生成时的筛选条件
    created_at = db.Column(db.DateTime, default=now, nullable=False)


class WeatherCache(db.Model):
    """天气 API 原始响应缓存：按经纬度缓存，减少外部请求；不生成任何“预警记录”。"""
    __tablename__ = "weather_cache"
    id = db.Column(db.Integer, primary_key=True)
    location_key = db.Column(db.String(64), unique=True, nullable=False, index=True)  # "lat,lon" 4 位
    location_name = db.Column(db.String(120))
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    provider = db.Column(db.String(30), default="open-meteo")
    payload = db.Column(db.JSON, default=dict)     # 原始 API 响应，解析在 services/weather.py
    fetched_at = db.Column(db.DateTime, nullable=False, default=now)


# 角色常量：全项目统一用这两个字符串判断权限
ROLE_ADMIN = "管理员"
ROLE_USER = "普通用户"
ROLE_CHOICES = (ROLE_ADMIN, ROLE_USER)


class User(db.Model):
    """系统用户。密码只保存哈希，不保存明文。"""
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)   # PBKDF2 哈希，永不存明文
    display_name = db.Column(db.String(50))
    role = db.Column(db.String(20), default=ROLE_USER, nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)        # 禁用后立即失效
    must_change_password = db.Column(db.Boolean, default=False, nullable=False)  # 初始密码强制改
    last_login_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=now, nullable=False)

    @property
    def name(self):
        """页面上显示的名字：优先显示名，没有就用用户名。"""
        return self.display_name or self.username

    @property
    def is_admin(self):
        """只有显式 role=管理员 才是管理员；空值或未知角色按普通用户处理。"""
        return self.role == ROLE_ADMIN
