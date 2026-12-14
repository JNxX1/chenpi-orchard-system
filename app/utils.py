# =============================================================================
# utils.py —— 表单解析 + 模板过滤器
# 两个用途：
#   1) 路由里读表单时统一调用 get_str/get_int/get_float/get_date/get_choice，
#      不合法就抛 FormError，路由统一 flash 提示，避免每个路由各写一遍 if。
#   2) 启动时调用 register_template_helpers(app)，把 |num / |d / |dt 等过滤器
#      注册给 Jinja，模板里就能 {{ x|num }} 这样格式化。
# =============================================================================
from datetime import date, datetime


class FormError(ValueError):
    """表单校验失败异常。路由里捕获它并 flash(str(e), "danger") 显示给用户。"""
    pass


def get_str(form, key, label, required=False, max_len=200):
    """读一个字符串字段：去空格、检查必填、限制长度；空串统一返回 None。
    form 传 request.form（或 request.args），label 用于拼中文错误提示。"""
    val = (form.get(key) or "").strip()          # 取不到返回 None，再兜底成 ""，最后去首尾空格
    if required and not val:                     # 必填但没填 → 抛错，由路由显示
        raise FormError(f"{label}不能为空")
    if len(val) > max_len:                       # 超长 → 抛错，防止数据库截断
        raise FormError(f"{label}长度不能超过{max_len}个字符")
    return val or None                           # 空字符串统一存成 NULL，避免 "" 和 None 两种空值


def get_float(form, key, label, required=False, min_value=0.0):
    """读一个浮点数字段：空值按必填决定是否报错，做数字转换和下限校验。"""
    raw = (form.get(key) or "").strip()
    if not raw:                                  # 没填
        if required:                             # 要求必填就报错，否则返回 None（表示"不填"）
            raise FormError(f"{label}不能为空")
        return None
    try:
        val = float(raw)                         # 字符串转浮点
    except ValueError:                           # 用户输的是文字
        raise FormError(f"{label}必须是数字")
    if min_value is not None and val < min_value:  # 下限校验，如面积、株数不能为负
        raise FormError(f"{label}不能小于{min_value:g}")
    return val


def get_int(form, key, label, required=False, min_value=0):
    """读一个整数字段：逻辑同 get_float，只是转换成 int。"""
    raw = (form.get(key) or "").strip()
    if not raw:
        if required:
            raise FormError(f"{label}不能为空")
        return None
    try:
        val = int(raw)
    except ValueError:
        raise FormError(f"{label}必须是整数")
    if min_value is not None and val < min_value:
        raise FormError(f"{label}不能小于{min_value}")
    return val


def get_date(form, key, label, required=False):
    """读日期字段（HTML date 控件提交的是 2026-12-03 这种格式），转成 date 对象入库。"""
    raw = (form.get(key) or "").strip()
    if not raw:
        if required:
            raise FormError(f"{label}不能为空")
        return None
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()   # 严格按 YYYY-MM-DD 解析
    except ValueError:
        raise FormError(f"{label}格式应为 YYYY-MM-DD")


def get_choice(form, key, label, choices, default=None):
    """读下拉框/单选框：值必须在白名单里，防止前端被改后提交非法值。"""
    val = (form.get(key) or "").strip() or default      # 没选时用默认值（如"手持拍摄"）
    if val not in choices:                              # 白名单校验，例如状态只能四种之一
        raise FormError(f"{label}取值无效")
    return val


def fmt_num(value, digits=2):
    """模板过滤器 |num：整数加千分位（3 -> 3），小数保留两位（1234.5 -> 1,234.50），
    None 显示成 "—"，避免页面出现 None 或 0 的假象。"""
    if value is None:
        return "—"
    if isinstance(value, int) or float(value).is_integer():   # 整数就不显示小数点
        return f"{int(value):,}"
    return f"{value:,.{digits}f}"


def register_template_helpers(app):
    """把上面这些函数注册成 Jinja 过滤器/全局函数，模板里直接 {{ x|num }} 使用。
    在 create_app() 里调用一次即可，全站模板生效。"""
    app.jinja_env.filters["num"] = fmt_num                                   # {{ 1234.5|num }}
    app.jinja_env.filters["dt"] = lambda v: v.strftime("%Y-%m-%d %H:%M") if v else "—"  # 日期时间
    app.jinja_env.filters["d"] = lambda v: v.strftime("%Y-%m-%d") if v else "—"          # 只显示日期
    # 分页链接里要剔除 page 参数，避免拼出 ?page=2&page=3 这种重复参数
    app.jinja_env.filters["dict_without_page"] = lambda d: {k: v for k, v in d.items() if k != "page"}
    app.jinja_env.globals["today"] = date.today                               # 模板里可直接 today()
