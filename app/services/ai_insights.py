# =============================================================================
# services/ai_insights.py —— AI 解读（报表摘要 / 复核建议 / 天气解释）
#
# 三个功能结构完全一样：
#   1. 后端先用规则算出“事实”（数值、排序、结论）
#   2. 模型就绪 → 把事实交给 llm.chat() 组织语言；否则直接用规则文案
#   3. 永远返回 {text, source: ai|rules, model}，页面据此标注来源
# 铁律：模型不许改数字、改日期、改结论，提示词里都写了“只根据事实”。
# =============================================================================
from . import llm


# 查一下模型是否可用：返回 (ready, model_name)；查不到就当不可用，不抛异常
def _ready():
    try:
        st = llm.status()
    except Exception:
        return False, None
    return bool(st.get("ready")), st.get("model")


# 报表摘要：把标题/meta/每节前 4 行/重要说明交给模型写 120–220 字结论
def report_summary(rep):
    """把报表事实写成一段分析结论；失败返回规则摘要。"""
    sections = rep.get("sections") or []
    facts = ["标题：" + rep.get("title", "")]
    for k, v in rep.get("meta", []):
        facts.append(f"{k}：{v}")
    for sec in sections:
        facts.append(f"章节：{sec.get('title')}，行数 {len(sec.get('rows') or [])}")
        for row in (sec.get("rows") or [])[:4]:
            facts.append("  " + " | ".join(str(x) for x in row))
    if rep.get("warnings"):
        facts.append("重要说明：" + "；".join(rep["warnings"]))
    text = "本报表包含 " + "、".join(s.get("title", "") for s in sections) + "。"
    if sections:
        text += f" 共 {sum(len(s.get('rows') or []) for s in sections)} 行明细，具体数值见各表。"
    fallback = text + " 建议先关注异常/演示标记，再结合现场复核。"
    ready, model = _ready()
    if not ready:
        return {"text": fallback, "source": "rules", "model": None}
    prompt = ("你是果园报表分析员。只根据事实写一段 120-220 字中文分析：先给结论，再指出风险/异常，"
              "最后给 2 条建议。不得新增数字、名称、日期；不要用 Markdown。")
    try:
        answer = llm.chat([
            {"role": "system", "content": prompt},
            {"role": "user", "content": "\n".join(facts)[:4000]},
        ], temperature=0.3, max_tokens=450)
        return {"text": answer, "source": "ai", "model": model}
    except Exception:
        return {"text": fallback, "source": "rules", "model": None}


# 复核优先级打分：异常 +100、未复核 +30、演示模式 +20、零检出 +10；
# 按分数从高到低排，同分时目标数多的排前面（更值得看）
def review_priority(rows, limit=5):
    """按异常、未复核、演示模式、目标数排序，返回最该先看的影像。"""
    ranked = []
    for run, img, plan in rows:
        score = 0
        reasons = []
        if getattr(img, "is_abnormal", False):
            score += 100
            reasons.append("已标异常")
        if run.reviewed_count is None:
            score += 30
            reasons.append("未人工复核")
        if run.mode != "yolo":
            score += 20
            reasons.append("演示模式结果")
        if (run.total_count or 0) == 0:
            score += 10
            reasons.append("模型未检出目标")
        if score:
            ranked.append({"run": run, "image": img, "plan": plan,
                           "score": score, "reasons": reasons})
    ranked.sort(key=lambda x: (-x["score"], -(x["run"].total_count or 0)))
    return ranked[:limit]


# 复核建议：先给规则版清单，模型就绪时再改写成 2–4 条中文建议
def review_suggestions(rows, summary):
    top = review_priority(rows)
    lines = [f"共 {len(rows)} 张影像有识别结果；异常 {summary.get('abnormal', 0)} 张，"
             f"未复核 {sum(1 for r, _i, _p in rows if r.reviewed_count is None)} 张，"
             f"演示模式 {summary.get('demo_images', 0)} 张。"]
    for item in top:
        lines.append(f"· {item['image'].original_name}（{item['plan'].name}）："
                     f"{'、'.join(item['reasons'])}")
    fallback = "\n".join(lines) if top else "当前没有明显的异常/未复核影像，可按批次正常抽检。"
    ready, model = _ready()
    if not ready:
        return {"text": fallback, "source": "rules", "model": None,
                "items": [_row_dict(x) for x in top]}
    facts = "\n".join(lines)
    prompt = ("你是果园影像复核助手。只根据事实写 2-4 条中文复核建议：先说先看哪张/哪批，"
              "再说现场查什么；不得编造事实或病害诊断；不要 Markdown。")
    try:
        answer = llm.chat([
            {"role": "system", "content": prompt},
            {"role": "user", "content": facts[:3000]},
        ], temperature=0.2, max_tokens=350)
        return {"text": answer, "source": "ai", "model": model,
                "items": [_row_dict(x) for x in top]}
    except Exception:
        return {"text": fallback, "source": "rules", "model": None,
                "items": [_row_dict(x) for x in top]}


# 天气改期解释：告诉用户“为什么建议改到哪天”，但日期/结论都是 rules 已经算好的
def weather_explanation(plan, window, better):
    fallback = f"{plan.name} 原计划 {plan.planned_date}。"
    if window:
        fallback += f" 当天作业窗口为“{window.get('label')} · {window.get('headline')}”，"
        fallback += f"依据是{window.get('reason')}。"
    if better:
        fallback += f" 因此建议改到 {better.get('weekday')} {better.get('date')}（{better.get('label')}）："
        fallback += "；".join(better.get("tasks") or []) + "。"
    ready, model = _ready()
    if not ready:
        return {"text": fallback, "source": "rules", "model": None}
    facts = [f"计划：{plan.name}", f"果园：{plan.orchard.name}",
             f"原计划日期：{plan.planned_date}", f"负责人：{plan.owner or '未填'}"]
    if window:
        facts += [f"当天窗口：{window.get('label')} {window.get('headline')}",
                  f"窗口原因：{window.get('reason')}"]
    if better:
        facts += [f"建议日期：{better.get('date')} {better.get('weekday')}",
                  f"建议原因：{better.get('reason')}",
                  "建议动作：" + "；".join(better.get("tasks") or [])]
    prompt = ("你是果园巡检排程解释员。只根据事实解释“为什么建议改期/为什么适合作业”，"
              "不超过 120 字；不得改变日期和天气结论，不要 Markdown。")
    try:
        answer = llm.chat([
            {"role": "system", "content": prompt},
            {"role": "user", "content": "\n".join(facts)},
        ], temperature=0.2, max_tokens=220)
        return {"text": answer, "source": "ai", "model": model}
    except Exception:
        return {"text": fallback, "source": "rules", "model": None}


# 复核条目转成前端好用的 dict（图片 id、名称、批次、原因、数量、复核数）
def _row_dict(item):
    run, img = item["run"], item["image"]
    return {"image_id": img.id, "name": img.original_name, "plan": item["plan"].name,
            "reasons": item["reasons"], "count": run.total_count,
            "reviewed": run.reviewed_count}
