# =============================================================================
# routes/assistant.py —— 果园业务助手（“先查库，再说话”）
#
# 整个助手只做两件事：
#   1. 把自然语言问题变成“结构化意图 + 参数”（优先让大模型解析，失败退回关键词规则）
#   2. 按意图查数据库拿到事实文本，再让大模型把事实写成人话
#
# 铁律：数量、名称、日期一律来自数据库；模型不可用时全部回落规则问答。
# 本文件里的查询是“就近写”的（只有助手用），所以没有下沉到 services。
# =============================================================================
from datetime import date, datetime, time

from flask import Blueprint, current_app, jsonify, render_template, request

from ..models import ImageRecord, InspectionPlan, Orchard, YieldEstimate
from ..services import llm, stats

bp = Blueprint("assistant", __name__, url_prefix="/assistant")

# 关键词规则表：没有大模型时的兜底意图识别，按顺序匹配，命中第一个就停
INTENTS = [
    ("pending", ("未完成", "待执行", "进行中", "没完成", "任务")),
    ("inspection_plans", ("最早的巡检", "最晚的巡检", "最近的巡检", "最新巡检",
                          "巡检计划", "计划的日期", "计划日期")),
    ("yield_ranking", ("估产最高", "估产排名", "产量最高", "产量排名", "哪个果园估产")),
    ("plan_stats", ("计划统计", "多少计划", "计划数量", "巡检计划多少", "多少巡检计划")),
    ("yield", ("估产", "产量", "多少斤", "多少公斤", "kg")),
    ("recognition", ("识别", "检测", "果数", "数量", "类别", "分级", "成熟")),
    ("abnormal", ("异常",)),
    ("overview", ("概况", "总体", "多少个果园", "果园", "地块", "汇总")),
    ("disease", ("病", "虫", "黄化", "黄龙", "溃疡", "炭疽", "疮痂", "红蜘蛛", "潜叶蛾", "腐烂",
                 "落果", "霉", "斑点", "防治")),
]

# 柑橘常见病虫害知识库（文本，仅作辅助参考，不做图像诊断）
DISEASE_KB = {
    "黄龙病": "症状：叶片斑驳黄化、叶脉附近先黄，果实小、畸形、转色不均（红鼻子果），树势衰退。"
              "传播：柑橘木虱；病树无法治愈。处理：发现疑似病树及时报告农技部门，扑杀木虱、挖除病树，"
              "补种用无病苗木。",
    "溃疡病": "症状：叶片、果实出现木栓化、火山口状病斑，周围有黄晕，严重时落叶落果。"
              "传播：风雨、带菌苗木和工具。处理：剪除病枝病叶、清扫落叶，使用铜制剂等登记药剂，"
              "避免雨天作业，工具消毒。",
    "炭疽病": "症状：叶片出现半圆形或不定形病斑，果实上形成褐色凹陷斑，潮湿时有粉红色孢子堆，"
              "引起落果。处理：清除病果病枝，改善通风透光，发病初期按登记药剂喷施。",
    "疮痂病": "症状：幼果、嫩叶出现油渍状小点，后变木栓化疮痂，果实畸形。"
              "处理：春梢期和幼果期是防治关键，剪除病枝，按登记药剂防治。",
    "红蜘蛛": "症状：叶片出现密集灰白小点、失去光泽，严重时落叶，果面粗糙。"
              "处理：检查叶背虫口密度，保护天敌，达到防治指标时轮换使用登记杀螨剂。",
    "潜叶蛾": "症状：嫩叶出现弯曲银白色隧道，叶片卷曲，多发生在夏秋梢。"
              "处理：统一放梢、抹芽控梢，新梢期按登记药剂防治。",
    "裙腐病": "症状：树干基部树皮腐烂、流胶，叶片黄化，严重时整株死亡。"
              "处理：刮除病部、涂药，改善排水，避免嫁接口埋土过深。",
}

DISEASE_DISCLAIMER = ("以上为通用柑橘病虫害知识，仅供辅助参考；实际诊断需结合果园现场、"
                      "病样镜检或农技人员确认，不能仅凭文字或照片下结论。")


# 把时间范围参数（last_month / this_month / this_year）换算成 [start, end) 日期区间；
# 返回 None,None 表示“不限时间”。用半开区间，避免跨月边界算错。
def _period_bounds(period):
    today = date.today()
    if period == "last_month":
        first_this = date(today.year, today.month, 1)
        end = first_this
        start = date(today.year - 1, 12, 1) if today.month == 1 else date(today.year, today.month - 1, 1)
        return start, end
    if period == "this_month":
        start = date(today.year, today.month, 1)
        end = date(today.year + 1, 1, 1) if today.month == 12 else date(today.year, today.month + 1, 1)
        return start, end
    if period == "this_year":
        return date(today.year, 1, 1), date(today.year + 1, 1, 1)
    return None, None


# 意图 → 查库 → 事实文本。这是助手的“事实层”，所有数字都在这里由 SQL 得出，
# 不接受模型提供的数字。下面每个 if 分支对应一种问法。
def answer_from_db(question, intent=None, params=None):
    """规则/模型意图问答：按意图查询数据库，返回确定的事实文本。"""
    q = question.strip()
    alias = {"pending_plans": "pending", "yields": "yield"}
    intent = alias.get(intent, intent)
    if intent in (None, "unknown"):
        intent = _rule_intent(q)
    if intent == "latest_orchard":
        params = params or {}
        oldest = params.get("order") == "oldest" or "最早" in q
        try:
            limit = max(1, min(10, int(params.get("limit", 5))))
        except (TypeError, ValueError):
            limit = 5
        order = Orchard.created_at.asc() if oldest else Orchard.created_at.desc()
        items = Orchard.query.order_by(order, Orchard.id.asc() if oldest else Orchard.id.desc())             .limit(limit).all()
        if not items:
            return "系统中还没有果园记录，可以先去「果园管理」新增一个果园。"
        o = items[0]
        area = f"{o.area_mu:g} 亩" if o.area_mu is not None else "面积未填"
        created = o.created_at.strftime("%Y-%m-%d %H:%M") if o.created_at else "时间未记录"
        txt = (f"{'最早' if oldest else '最近'}录入的果园是「{o.name}」（编号 {o.code}，"
               f"{o.region or '区域未填'}，{area}，系统录入时间 {created}）。")
        if len(items) > 1:
            txt += "\n\n最近录入的几条：\n" + "\n".join(
                f"· {x.name}（{x.code}）"
                f"{(x.created_at.strftime('%Y-%m-%d %H:%M') if x.created_at else '时间未记录')}"
                for x in items
            )
        return txt
    if intent == "inspection_plans":
        params = params or {}
        oldest = params.get("order") == "oldest" or "最早" in q
        try:
            limit = max(1, min(10, int(params.get("limit", 5))))
        except (TypeError, ValueError):
            limit = 5
        query = InspectionPlan.query
        status = params.get("status")
        if status in ("待执行", "进行中", "已完成", "已取消"):
            query = query.filter(InspectionPlan.status == status)
        order = InspectionPlan.planned_date.asc() if oldest else InspectionPlan.planned_date.desc()
        items = query.order_by(order, InspectionPlan.id.asc() if oldest else InspectionPlan.id.desc()) \
            .limit(limit).all()
        if not items:
            return "数据库中还没有巡检计划记录。"
        label = "最早" if oldest else "最近"
        first = items[0]
        pg = first.progress()
        txt = (f"{label}的巡检计划是「{first.name}」（计划日期 {first.planned_date}，"
               f"{first.orchard.name}{' / ' + first.plot.label if first.plot else ''}，"
               f"{first.status}，负责人 {first.owner or '未填'}，"
               f"已识别 {pg['recognized']}/{pg['total']} 张）。")
        if len(items) > 1:
            txt += f"\n\n按计划日期{label}的几条：\n" + "\n".join(
                f"· {x.name}｜{x.planned_date}｜{x.status}｜{x.orchard.name}"
                for x in items
            )
        return txt
    if intent == "yield_ranking":
        params = params or {}
        start, end = _period_bounds(params.get("period"))
        q = YieldEstimate.query
        if start and end:
            q = q.filter(YieldEstimate.created_at >= datetime.combine(start, time.min),
                         YieldEstimate.created_at < datetime.combine(end, time.min))
        try:
            limit = max(1, min(10, int(params.get("limit", 3))))
        except (TypeError, ValueError):
            limit = 3
        latest = {}
        for y in q.order_by(YieldEstimate.id.desc()).all():
            latest.setdefault(y.orchard_id, y)
        items = sorted(latest.values(), key=lambda y: y.est_yield_kg or 0, reverse=True)[:limit]
        if not items:
            return "这个时间范围内还没有估产记录。"
        label = {"last_month": "上个月", "this_month": "本月", "this_year": "今年"}.get(
            params.get("period"), "当前")
        lines = [f"{label}各果园最新估产排名："]
        for idx, y in enumerate(items, 1):
            iv = y.interval
            lines.append(f"{idx}. {y.orchard.name}：预计 {y.est_yield_kg:.1f} kg"
                         f"（区间 {iv['low']:.1f}–{iv['high']:.1f} kg，{iv['confidence']}可信，"
                         f"记录 {y.created_at:%Y-%m-%d}）")
        return "\n".join(lines)
    if intent == "plan_stats":
        params = params or {}
        start, end = _period_bounds(params.get("period"))
        q = InspectionPlan.query
        if start and end:
            q = q.filter(InspectionPlan.planned_date >= start,
                         InspectionPlan.planned_date < end)
        plans = q.all()
        if not plans:
            return "这个时间范围内还没有巡检计划。"
        counts = {}
        for p in plans:
            counts[p.status] = counts.get(p.status, 0) + 1
        label = {"last_month": "上个月", "this_month": "本月", "this_year": "今年"}.get(
            params.get("period"), "当前")
        detail = "，".join(f"{k} {v} 个" for k, v in counts.items())
        return f"{label}共有 {len(plans)} 个巡检计划：{detail}。"
    if intent == "pending":
        plans = InspectionPlan.query.filter(InspectionPlan.status.in_(["待执行", "进行中"])) \
            .order_by(InspectionPlan.planned_date).all()
        if not plans:
            return "当前没有待执行或进行中的巡检计划。"
        lines = [f"共有 {len(plans)} 个未完成的巡检计划："]
        for p in plans:
            pg = p.progress()
            lines.append(f"· {p.name}（{p.orchard.name}，计划 {p.planned_date}，{p.status}，"
                         f"已识别 {pg['recognized']}/{pg['total']} 张）")
        return "\n".join(lines)
    if intent == "yield":
        items = YieldEstimate.query.order_by(YieldEstimate.id.desc()).limit(5).all()
        if not items:
            return "数据库中还没有估产记录，可在“产量估算”页面基于巡检批次创建。"
        lines = ["最近的估产记录："]
        for y in items:
            tag = "【演示】" if y.is_demo else ""
            lines.append(f"· {tag}{y.orchard.name} {y.level}"
                         f"{'·' + y.plot.code if y.plot else ''}：预计 {y.est_fruit_count:.0f} 个果，"
                         f"约 {y.est_yield_kg:.1f} kg（{y.created_at:%Y-%m-%d}）")
        return "\n".join(lines)
    if intent == "recognition":
        s = stats.summarize(stats.latest_runs_query().all())
        if not s["images"]:
            return "还没有成功识别的影像。"
        cls = "，".join(f"{k} {v}" for k, v in s["class_counts"].items()) or "无"
        txt = (f"已识别影像 {s['images']} 张，模型检测目标 {s['model_total']} 个，"
               f"人工复核后合计 {s['effective_total']} 个。类别统计：{cls}。")
        if s["demo_images"]:
            txt += f"\n注意：其中 {s['demo_images']} 张为 OpenCV 演示模式结果，非深度学习模型输出。"
        return txt
    if intent == "abnormal":
        imgs = ImageRecord.query.filter_by(is_abnormal=True).all()
        if not imgs:
            return "当前没有被标记为异常的影像点位。"
        return f"被标记为异常的影像共 {len(imgs)} 张（异常点位）：\n" + "\n".join(
            f"· {i.original_name}（{i.plan.name}）{i.remark or ''}" for i in imgs)
    if intent == "overview":
        d = stats.dashboard_data()
        return (f"系统中共有果园 {d['orchards']} 个、地块 {d['plots']} 个、巡检计划 {d['plans']} 个"
                f"（未完成 {d['plans_open']} 个）、影像 {d['images']} 张（待识别 {d['images_pending']} 张）。")
    if intent == "disease":
        hits = [name for name in DISEASE_KB if name in q]
        if not hits:
            hits = [name for name, text in DISEASE_KB.items()
                    if any(k in q for k in ("病", "虫", "黄化", "斑点", "腐烂"))]
        if not hits:
            hits = list(DISEASE_KB)[:3]
        parts = [f"{name}：{DISEASE_KB[name]}" for name in hits[:3]]
        return "\n".join(parts) + "\n\n" + DISEASE_DISCLAIMER
    return None


# 兜底上下文：没命中具体意图时，给模型一段系统概况，避免它只能回答固定问法
def context_facts():
    """没有命中意图时，给模型一段总体上下文，避免它只能回答固定问法。"""
    d = stats.dashboard_data()
    s = d["summary"]
    lines = [f"系统概况：果园 {d['orchards']} 个，地块 {d['plots']} 个，巡检计划 {d['plans']} 个"
             f"（未完成 {d['plans_open']} 个），影像 {d['images']} 张（待识别/失败 {d['images_pending']} 张，"
             f"异常 {d['abnormal']} 张），识别目标 {s['effective_total']} 个（模型原始 {s['model_total']} 个）。"]
    earliest = InspectionPlan.query.order_by(InspectionPlan.planned_date.asc(),
                                                InspectionPlan.id.asc()).first()
    if earliest:
        lines.append(f"最早的巡检计划：{earliest.name}（计划 {earliest.planned_date}，"
                     f"{earliest.orchard.name}，{earliest.status}）")
    plans = InspectionPlan.query.order_by(InspectionPlan.id.desc()).limit(5).all()
    if plans:
        lines.append("最近巡检计划：")
        for p in plans:
            pg = p.progress()
            lines.append(f"· {p.name}｜{p.orchard.name}｜{p.status}｜计划 {p.planned_date}｜"
                         f"识别 {pg['recognized']}/{pg['total']} 张")
    yields = YieldEstimate.query.order_by(YieldEstimate.id.desc()).limit(3).all()
    if yields:
        lines.append("最近估产：")
        for y in yields:
            lines.append(f"· {y.orchard.name} {y.level}：{y.est_yield_kg:.1f} kg"
                         f"（{y.created_at:%Y-%m-%d}）")
    if s["class_counts"]:
        lines.append("识别类别：" + "，".join(f"{k} {v}" for k, v in s["class_counts"].items()))
    orchards = Orchard.query.order_by(Orchard.created_at.desc(), Orchard.id.desc()).limit(5).all()
    if orchards:
        lines.append("最近录入的果园：")
        for o in orchards:
            created = o.created_at.strftime("%Y-%m-%d %H:%M") if o.created_at else "时间未记录"
            lines.append(f"· {o.name}（{o.code}，{o.region or '区域未填'}）录入 {created}")
    return "\n".join(lines)


# 三张展示用表：
#   INTENT_LABELS：意图 → 页面上显示的“理解”标签
#   QUERY_NOTES  ：意图 → “查询路径”说明（告诉用户这个结论怎么来的）
#   FOLLOWUPS    ：意图 → 推荐的追问问题
INTENT_LABELS = {
    "latest_orchard": "最近/最早果园", "inspection_plans": "巡检计划时间",
    "yield_ranking": "估产排名", "plan_stats": "巡检计划统计",
    "pending_plans": "未完成巡检", "yields": "估产记录", "recognition": "识别统计",
    "abnormal": "异常点位", "overview": "系统概况", "disease": "病虫害知识",
    "rules": "规则查询", "unknown": "通用回答",
}
QUERY_NOTES = {
    "latest_orchard": "按果园系统录入时间排序，查询果园表",
    "inspection_plans": "按巡检计划日期排序，查询巡检计划表",
    "yield_ranking": "按时间范围取各果园最新估产，按产量排序",
    "plan_stats": "按时间范围筛选巡检计划，按状态计数",
    "pending_plans": "筛选待执行/进行中的巡检计划，并计算影像进度",
    "yields": "按时间倒序查询估产记录",
    "recognition": "汇总每张影像最新一次成功识别结果",
    "abnormal": "筛选被标记为异常的影像",
    "overview": "汇总果园、地块、计划、影像和识别统计",
    "disease": "匹配本地病虫害知识库",
    "rules": "关键词规则匹配后查询数据库",
    "unknown": "使用数据库总体上下文回答",
}
FOLLOWUPS = {
    "inspection_plans": ["最近的巡检计划", "未完成巡检任务", "系统概况"],
    "yield_ranking": ["上个月哪个果园估产最高", "这个月有多少巡检计划", "系统概况"],
    "plan_stats": ["上个月哪个果园估产最高", "最近的巡检计划", "系统概况"],
    "latest_orchard": ["最早的果园", "未完成巡检任务", "系统概况"],
    "pending_plans": ["最早的巡检计划", "异常点位", "系统概况"],
    "yields": ["识别统计", "系统概况"],
    "recognition": ["最近的估产结果", "异常点位"],
    "abnormal": ["未完成巡检任务", "系统概况"],
    "overview": ["最早的巡检计划", "最近的估产结果"],
    "disease": ["系统概况"],
    "rules": ["最早的巡检计划", "系统概况"],
    "unknown": ["最早的巡检计划", "未完成巡检任务", "系统概况"],
}


# 规则意图识别：先看“多少/统计 + 计划”，再看“果园 + 最近”，最后按关键词表兜底
def _rule_intent(question):
    q = (question or "").strip()
    if ("多少" in q or "统计" in q) and ("计划" in q or "巡检" in q):
        return "plan_stats"
    if "果园" in q and any(k in q for k in ("最近", "最新", "新建", "新增", "创建", "录入")):
        return "latest_orchard"
    return next((name for name, kws in INTENTS if any(k in q for k in kws)), None)


# 组装“理解 / 查询路径 / 行数”三件套，前端用它渲染分析卡
def _analysis(intent, facts):
    key = intent if intent in INTENT_LABELS else "rules"
    lines = [line for line in (facts or "").splitlines() if line.strip()]
    return {"intent": key, "label": INTENT_LABELS[key],
            "query": QUERY_NOTES[key], "lines": len(lines)}


# 模型有时会把“事实里列了 15 条异常”说成“没有查到异常”。这类与事实直接矛盾的
# 回答不能展示给用户：检测到后丢弃模型回答，页面改为直接显示数据库事实。
_NEGATIVE_CLAIMS = ("没有查到", "没有找到", "没有发现", "没有异常", "没有未完成",
                    "没有待", "没有记录", "暂无")


def _answer_contradicts_facts(answer, facts):
    """事实里明确列出条目（·），模型却说“没有”，视为矛盾。"""
    answer, facts = (answer or ""), (facts or "")
    if not answer or "·" not in facts:
        return False
    if any(word in answer for word in _NEGATIVE_CLAIMS):
        # 事实本身说明为空（如“当前没有…”）时不算矛盾
        return not any(word in facts for word in ("没有", "暂无", "还没有"))
    return False


@bp.route("/")
def index():
    """助手页面：带上模型状态（决定显示“本地 AI”还是“规则问答”）和数据概览。"""
    return render_template("assistant.html", llm_status=llm.status(), overview=stats.dashboard_data())


@bp.route("/ask", methods=["POST"])
def ask():
    """一次提问的完整流程：判断模型 → 意图识别 → 查库 → 组织语言 → 返回 JSON。"""
    data = request.get_json(silent=True) or {}
    question = str(data.get("question", "")).strip()[:500]   # 截断，防止超长输入拖慢模型
    if not question:
        return jsonify({"error": "问题不能为空"}), 400
    history = data.get("history")
    if not isinstance(history, list):
        history = []
    # 只取最近 6 条、每条截 300 字：给模型一点上下文，又不至于把提示词撑爆
    history = [{"role": item.get("role"), "text": str(item.get("text") or "")[:300]}
               for item in history[-6:] if isinstance(item, dict)]

    st = llm.status()                                  # 第一步：模型在不在、能不能用
    planned = None
    if st["ready"]:
        try:
            planned = llm.plan(question, history)      # 让模型输出 JSON 意图 + 参数
        except TypeError:                              # 兼容旧签名（没有 history 参数）
            planned = llm.plan(question)
        except Exception:
            planned = None                             # 解析失败不报错，下面回落到规则
    planned_intent = (planned or {}).get("intent")
    # 第二步：查库拿事实。模型给了意图就按意图查，否则走关键词规则
    if planned_intent in (None, "unknown"):
        facts = answer_from_db(question)
    else:
        facts = answer_from_db(question, intent=planned_intent, params=planned)
    if not facts:                                      # 完全没命中就给一段总体概况
        facts = context_facts()

    # 第三步：决定展示用的意图（规则意图要先映射成展示用的名字）
    if planned_intent in (None, "unknown"):
        rule_intent = _rule_intent(question)
        analysis_intent = {"pending": "pending_plans", "yield": "yields"}.get(
            rule_intent, rule_intent or "rules")
    else:
        analysis_intent = planned_intent
    result = {"facts": facts, "answer": None, "error": None, "source": "rules",
              "model": None, "intent": analysis_intent,
              "analysis": _analysis(analysis_intent, facts),
              "followups": FOLLOWUPS.get(analysis_intent, FOLLOWUPS["unknown"])}
    result["model"] = st["model"] if st["enabled"] else None
    if not st["ready"]:                                # 模型没就绪：直接返回规则版
        result["error"] = st["detail"] or "模型未就绪"
        return jsonify(result)
    try:
        answer = llm.ask(question, facts)              # 第四步：把事实写成人话
        if _answer_contradicts_facts(answer, facts):
            # 模型偶尔会把“有 15 张异常”说成“没有异常”。事实层已经查到了条目，
            # 这种回答不能展示给用户：丢弃模型回答，让页面直接展示数据库事实。
            result["error"] = "模型回答与数据库事实不一致，已改用数据库事实回答"
        else:
            result["answer"] = answer
            result["source"] = "ai"                    # 标记来源，页面显示“AI 生成”
    except llm.LLMError as e:
        result["error"] = str(e)                       # 失败保留 facts，前端仍能展示依据
    return jsonify(result)


@bp.route("/warm", methods=["POST"])
def warm():
    """页面打开时在后台预热模型，避免第一次提问等太久。"""
    return jsonify(ok=llm.warm())
