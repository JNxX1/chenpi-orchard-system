# =============================================================================
# services/llm.py —— 大模型接入（唯一真正“调模型”的地方）
#
# 两套协议，同一套调用接口：
#   ollama ：POST {base}/api/chat        （本机 qwen3:8b，无需 key）
#   openai ：POST {base}/chat/completions（DeepSeek/通义 等，需 key）
#
# 三条原则：
#   1. 模型只负责“把数据库事实讲成人话”，事实由后端查询后放进提示词，禁止编造；
#   2. 没配置 / 连不上 / 超时 / 返回格式不对，都抛 LLMError，由上层退回规则问答；
#   3. 助手分两步调用：plan() 先出 JSON 意图，ask() 再把事实写成人话。
# =============================================================================
import json
import re
import time

import requests
from flask import current_app

MAX_FACTS_CHARS = 4000      # 塞给模型的事实最多 4000 字，防止提示词过长拖慢推理


class LLMError(RuntimeError):
    """调用失败（不通/超时/HTTP 非 200/返回空），上层捕获后降级为规则问答。"""
    pass


# 读配置：统一把 .env 里的 LLM_* 取出来，顺便做默认值和类型转换
def _cfg():
    c = current_app.config
    return {
        "enabled": bool(c.get("LLM_ENABLED", True)),
        "provider": (c.get("LLM_PROVIDER") or "ollama").lower(),
        "base": (c.get("LLM_BASE_URL") or "").rstrip("/"),
        "model": c.get("LLM_MODEL") or "",
        "key": c.get("LLM_API_KEY") or "",
        "timeout": int(c.get("LLM_TIMEOUT") or 120),
    }


# 模型状态：给页面显示“本地 AI / 规则问答”。Ollama 用 /api/tags 判断模型在不在；
# OpenAI 兼容接口只要 base/model/key 齐全就算就绪。这个函数不会抛异常。
def status():
    """返回给页面显示的模型状态，不会抛异常。"""
    cfg = _cfg()
    info = {"enabled": cfg["enabled"], "provider": cfg["provider"], "model": cfg["model"],
            "base": cfg["base"], "ready": False, "detail": ""}
    if not cfg["enabled"]:
        info["detail"] = "已在配置中关闭"
        return info
    if cfg["provider"] == "ollama":
        try:
            r = requests.get(cfg["base"] + "/api/tags", timeout=3)
            names = [m.get("name", "") for m in r.json().get("models", [])]
            info["ready"] = any(n == cfg["model"] or n.startswith(cfg["model"] + ":") for n in names)
            info["detail"] = "本地模型已就绪" if info["ready"] else f"Ollama 中未找到模型 {cfg['model']}"
            info["models"] = names[:12]
        except Exception as e:
            info["detail"] = f"连接 Ollama 失败：{type(e).__name__}"
    else:
        info["ready"] = bool(cfg["base"] and cfg["model"] and cfg["key"])
        info["detail"] = "OpenAI 兼容接口" if info["ready"] else "缺少 base_url / model / api_key"
    return info


# 统一调用入口：按 provider 组不同的请求体，把返回文本取出来；任何异常都转 LLMError
def chat(messages, timeout=None, temperature=0.2, max_tokens=600, fmt=None):
    """发一次对话请求，返回字符串；失败抛 LLMError。fmt='json' 时要求 JSON。"""
    cfg = _cfg()
    if not cfg["enabled"]:
        raise LLMError("未启用大模型")
    timeout = timeout or cfg["timeout"]
    if cfg["provider"] == "ollama":
        payload = {"model": cfg["model"], "messages": messages, "stream": False,
                   "options": {"temperature": temperature, "num_predict": max_tokens}}
        if fmt == "json":
            payload["format"] = "json"
        if cfg["model"].lower().startswith("qwen3"):
            payload["think"] = False  # 关闭思考链，问答更快、更直接
        url = cfg["base"] + "/api/chat"
        headers = {}
    else:
        payload = {"model": cfg["model"], "messages": messages, "temperature": temperature,
                   "max_tokens": max_tokens}
        if fmt == "json":
            payload["response_format"] = {"type": "json_object"}
        url = cfg["base"] + "/chat/completions"
        headers = {"Authorization": f"Bearer {cfg['key']}", "Content-Type": "application/json"}
    try:
        r = requests.post(url, json=payload, headers=headers, timeout=timeout)
    except requests.RequestException as e:
        raise LLMError(f"调用模型失败：{type(e).__name__}")
    if r.status_code != 200:
        raise LLMError(f"模型返回 HTTP {r.status_code}")
    try:
        data = r.json()
        if cfg["provider"] == "ollama":
            text = (data.get("message") or {}).get("content", "")
        else:
            text = data["choices"][0]["message"]["content"]
    except Exception:
        raise LLMError("模型返回格式无法解析")
    text = (text or "").strip()
    if not text:
        raise LLMError("模型返回空内容")
    return text


# 业务助手的人设与规矩：只能用事实回答、不许编数字、语气简洁、不要 Markdown
SYSTEM_PROMPT = (
    "你是“陈皮柑果园智慧管理系统”的业务助手。"
    "你只能依据用户消息中给出的【数据库事实】回答，不能编造任何数量、名称、日期或结论。"
    "回答先给结论，再给必要依据；最近/最新类问题按事实中的时间排序。"
    "事实中已经列出条目或写有数量的，必须按事实如实回答，不能说“没有查到”或“没有”。"
    "如果事实里没有相关信息，直接说明没有查到，并只列出事实中确实存在的查询方向；"
    "不要建议用户去检查数据库字段、表结构或自己筛选记录。"
    "回答用简洁中文纯文本，必要时用短横线列表；不要使用加粗、标题、反引号或 Markdown 表格，不要重复问题。"
)

_MD_BOLD = re.compile(r"\*\*(.+?)\*\*")


# 去掉模型偶尔带出的 Markdown（加粗、标题、反引号），聊天框按纯文本显示
def plain_text(text):
    """去掉模型偶尔带出的 Markdown 标记，聊天框按纯文本显示。"""
    text = _MD_BOLD.sub(r"\1", text or "")
    text = re.sub(r"^#{1,6}\s*", "", text, flags=re.MULTILINE)
    text = text.replace(chr(96), "")
    return text.strip()


# 意图识别提示词：列出 10 种意图 + 参数范围 + 正反例，要求只输出 JSON。
# “最近/最后/最新 → newest，最早/最初 → oldest”这几条例子就是为了压住最常见的歧义。
PLANNER_PROMPT = """你是“陈皮柑果园智慧管理系统”的意图识别器。
根据用户问题，从下列意图中选最接近的一个，允许同义改写、口语和近义表达；
如果提供了【最近对话】，结合它理解“它/这个/该计划/那片园”等指代。
- latest_orchard：最近/最新/新建/新增/刚加入的果园，或询问果园的录入/创建时间。params: order=newest|oldest, limit=1~10
- inspection_plans：巡检计划/巡检任务的时间、最早、最晚、最近一条；params: order=newest|oldest, limit=1~10, status=all|待执行|进行中|已完成|已取消
- yield_ranking：哪个果园/地块估产最高、产量排名、估产对比；params: period=all|this_month|last_month|this_year, limit=1~10
- plan_stats：某段时间巡检计划数量、状态统计；params: period=all|this_month|last_month|this_year
- pending_plans：未完成/待执行/进行中的巡检任务
- yields：最近的估产/产量记录
- recognition：识别数量、类别、成熟度、目标数统计
- abnormal：异常点位/异常影像
- overview：系统总体概况、多少果园/地块/计划/影像
- disease：柑橘病虫害知识、防治建议
- unknown：不属于以上任何一类

示例（注意最晚/最后/最新/最近 → newest，最早/最初/第一条 → oldest）：
用户：最近的巡检计划 → {"intent":"inspection_plans","order":"newest","limit":1}
用户：最晚的巡检计划是？ → {"intent":"inspection_plans","order":"newest","limit":1}
用户：最后一条巡检计划 → {"intent":"inspection_plans","order":"newest","limit":1}
用户：最早的巡检计划是？ → {"intent":"inspection_plans","order":"oldest","limit":1}
用户：上个月哪个果园估产最高 → {"intent":"yield_ranking","period":"last_month","limit":3}
用户：这个月有多少巡检计划 → {"intent":"plan_stats","period":"this_month"}

只输出一个 JSON 对象，不要解释，不要 Markdown。格式：
{"intent":"latest_orchard","order":"newest","limit":3}
或
{"intent":"inspection_plans","order":"oldest","limit":1}
或
{"intent":"overview"}
"""

# 意图白名单：模型返回的 intent 不在这里就当没识别出来（防它自创意图）
INTENTS = {"latest_orchard", "inspection_plans", "yield_ranking", "plan_stats",
           "pending_plans", "yields", "recognition", "abnormal", "overview", "disease", "unknown"}


# 第一步：让模型把自然语言问题解析成 {intent, 参数}；解析失败返回 None（上层退回关键词规则）
def plan(question, history=None):
    """让模型先理解问题，返回意图与参数；失败返回 None。"""
    context = ""
    if history:
        lines = []
        for item in history[-6:]:
            if not isinstance(item, dict):
                continue
            role = "用户" if item.get("role") == "u" else "助手"
            text = str(item.get("text") or "")[:240]
            if text:
                lines.append(f"{role}：{text}")
        if lines:
            context = "【最近对话】\n" + "\n".join(lines) + "\n\n"
    text = chat([
        {"role": "system", "content": PLANNER_PROMPT},
        {"role": "user", "content": context + "【当前问题】\n" + question},
    ], temperature=0, max_tokens=160, fmt="json")
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("intent") not in INTENTS:
        return None
    return data


# 第二步：把“数据库事实 + 用户问题”交给模型，让它写成回答；事实超长会截断
def ask(question, facts):
    """把数据库事实和问题一起交给模型，返回回答文本。"""
    facts = (facts or "（没有检索到结构化事实）")[:MAX_FACTS_CHARS]
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"【数据库事实】\n{facts}\n\n【用户问题】\n{question}"},
    ]
    return plain_text(chat(messages))


# 预热：页面打开时先发一句很短的话，让 Ollama 把模型加载进显存，首次提问不用等太久
def warm():
    """预热模型（首次加载可能要几十秒），失败不影响业务。"""
    try:
        chat([{"role": "user", "content": "回复“就绪”两个字"}], timeout=180, max_tokens=8)
        return True
    except LLMError:
        return False
