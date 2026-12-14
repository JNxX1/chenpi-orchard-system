# =============================================================================
# services/brief.py —— 驾驶舱“AI 今日简报”
#
# 两层：
#   规则版 build_daily_brief()：查最近计划、待识别数、异常数、今日天气窗口，
#     拼成最多 4 条 {tone, tag, title, text, url}，**不调用大模型**，立刻可用；
#   AI 版 build_ai_brief()：模型就绪时把规则版事实改写成更顺的句子，
#     失败/超时/格式不对 → 原样返回规则版。
# 原则：模型只能改文字，不能改事实（tone/url 保留，长度还有上限）。
# 调用方：routes/main.py 的 dashboard()（规则版）和 /api/ai-brief（AI 版）。
# =============================================================================
import json
import time
from datetime import date

from ..models import InspectionPlan

# AI 版缓存：{日期|事实hash: (生成时间, 结果)}，避免同一份简报反复调模型
_AI_BRIEF_CACHE = {}


def _facts_for_ai(items):
    """把规则版条目拼成“只能使用这些”的事实清单，防止模型自由发挥。"""
    lines = ["今日简报事实（只能使用这些，不要新增数字、名称、日期）："]
    for i, item in enumerate(items, 1):
        lines.append(f"{i}. [{item.get('tag')}] {item.get('title')}；{item.get('text')}")
    return "\n".join(lines)


def build_ai_brief(d, weather=None, force=False):
    """规则简报立即返回；模型可用时异步改写为 AI 版，失败保留规则版。"""
    from . import llm          # 延迟导入：llm 依赖 requests，启动时不必加载

    items = build_daily_brief(d, weather)          # 先用规则出一版（永远有的兜底）
    result = {"source": "rules", "items": items, "model": None, "generated_at": None}
    try:
        st = llm.status()
    except Exception:
        return result                              # 模型状态都查不到，直接规则版
    result["model"] = st.get("model")
    if not st.get("ready") or not items:           # 没模型 / 没内容，不用改写
        return result
    facts = _facts_for_ai(items)
    key = f"{date.today().isoformat()}|{hash(facts)}"   # 同一天 + 同样事实 → 同一个缓存键
    cached = _AI_BRIEF_CACHE.get(key)
    if cached and not force and time.time() - cached[0] < 300:   # 5 分钟内复用
        return cached[1]
    # 提示词里限制长度、字段和“不得新增事实”，降低模型乱写的概率
    prompt = (
        "你是果园管理系统的简报编辑。只根据下面的事实，改写为 3-4 条简洁中文提醒。"
        "每条保留 tag/title/text 三个字段；不得新增事实、数字、日期或名称；"
        "title 不超过 22 字，text 不超过 45 字；输出 JSON："
        '{"items":[{"tag":"巡检","title":"...","text":"..."}]}'
    )
    try:
        raw = llm.chat([
            {"role": "system", "content": prompt},
            {"role": "user", "content": facts},
        ], temperature=0.2, max_tokens=500, fmt="json")     # temperature 低=更稳定
        data = json.loads(raw)
        ai_items = data.get("items") if isinstance(data, dict) else None
        if not isinstance(ai_items, list) or not ai_items:  # 格式不对 → 规则版
            return result
        merged = []
        for i, ai in enumerate(ai_items[:len(items)]):
            if not isinstance(ai, dict):
                continue
            base = items[i]                                  # 以规则版为底稿
            merged.append({
                # tone 和 url 只允许沿用原值：颜色和跳转不能被模型改
                "tone": base.get("tone"), "tag": ai.get("tag") or base.get("tag"),
                "title": str(ai.get("title") or base.get("title"))[:40],   # 强制截断
                "text": str(ai.get("text") or base.get("text"))[:80],
                "url": base.get("url"),
            })
        if len(merged) < 2:                                  # 少于 2 条说明改坏了，用规则版
            return result
        result = {"source": "ai", "items": merged, "model": st.get("model"),
                  "generated_at": time.strftime("%Y-%m-%d %H:%M")}
        _AI_BRIEF_CACHE[key] = (time.time(), result)         # 写缓存，5 分钟内不再调
        return result
    except Exception:
        return result                                        # 任何异常都退回规则版


def build_daily_brief(d, weather=None):
    """规则版简报：最多 4 条，按“逾期/临近的巡检 → 待识别 → 异常 → 天气”优先级。"""
    items = []
    today = date.today()

    # ① 最近一个“待执行/进行中”的计划：告诉用户今天有没有活、还有几天
    nearest = InspectionPlan.query.filter(
        InspectionPlan.status.in_(("待执行", "进行中")),
        InspectionPlan.planned_date >= today,
    ).order_by(InspectionPlan.planned_date, InspectionPlan.id).first()
    if nearest:
        days = (nearest.planned_date - today).days
        when = "今天" if days == 0 else (f"{days} 天后" if days > 0 else "已逾期")
        items.append({
            "tone": "plan", "tag": "巡检",
            "title": f"{when}：{nearest.name}",
            "text": f"{nearest.orchard.name}{' / ' + nearest.plot.label if nearest.plot else ''} · {nearest.planned_date.isoformat()}",
            "url": f"/plans/{nearest.id}",
        })
    # ② 待识别/失败影像：直接影响巡检进度和估产
    if d.get("images_pending"):
        items.append({
            "tone": "image", "tag": "影像",
            "title": f"{d['images_pending']} 张影像待识别/失败",
            "text": "优先处理待识别影像，避免巡检进度和估产被卡住。",
            "url": "/images/?status=待识别",     # 点进去就是筛好的列表
        })
    # ③ 异常点位：现场要复核的
    if d.get("abnormal"):
        items.append({
            "tone": "warn", "tag": "异常",
            "title": f"{d['abnormal']} 个异常点位待确认",
            "text": "先看异常影像，再决定是否复拍或现场核查。",
            "url": "/results/",
        })
    # ④ 今日天气窗口：能下地 / 不宜下地
    windows = (weather or {}).get("work_windows") or []
    today_window = next((w for w in windows if w.get("date") == today.isoformat()), None)
    if today_window:
        text = (today_window.get("tasks") or ["查看天气页的作业窗口"])[0]
        if weather.get("stale"):                 # 缓存过期要明说，别让用户以为是实时
            text += "（天气缓存可能已过期，建议刷新）"
        items.append({
            "tone": today_window.get("tone", "good"), "tag": "天气",
            "title": f"{today_window.get('weekday', '')}：{today_window.get('headline', '')}",
            "text": text,
            "url": "/weather/",
        })
    elif windows:
        # 有缓存但没有“今天”这一条（比如缓存是昨天的）
        items.append({
            "tone": "muted", "tag": "天气",
            "title": "今天的天气窗口还没更新",
            "text": f"天气缓存更新于 {weather.get('fetched_at') or '未知时间'}，打开天气页刷新后今日简报会跟着变。",
            "url": "/weather/",
        })
    else:
        # 一条天气缓存都没有
        items.append({
            "tone": "muted", "tag": "天气",
            "title": "天气缓存未更新",
            "text": "打开天气预警获取未来 7 天作业窗口。",
            "url": "/weather/",
        })
    return items[:4]        # 驾驶舱最多放 4 张卡
