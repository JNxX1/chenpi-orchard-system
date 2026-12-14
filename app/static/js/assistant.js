/* 业务助手：对话持久化、AI 理解卡、追问建议 */
(function () {
  'use strict';
  var cfg = document.getElementById('assistantConfig');
  var chat = document.getElementById('chat');
  var input = document.getElementById('q');
  var sendBtn = document.getElementById('send');
  var newBtn = document.getElementById('newChat');
  if (!cfg || !chat || !input || !sendBtn) return;

  var ASK_URL = cfg.dataset.ask;
  var WARM_URL = cfg.dataset.warm;
  var AI = cfg.dataset.ai === '1';
  var userName = cfg.dataset.user || '我';
  var userInitial = cfg.dataset.initial || '我';
  var aiAvatar = document.getElementById('aiAvatarTpl').innerHTML;
  var welcomeHTML = chat.innerHTML;
  var STORAGE_KEY = 'orchard_chat_v2_' + userName;
  var records = [];
  var busy = false;

  var INTENT_LABELS = {
    latest_orchard: '最近/最早果园', inspection_plans: '巡检计划时间',
    pending_plans: '未完成巡检', yields: '估产记录', recognition: '识别统计',
    abnormal: '异常点位', overview: '系统概况', disease: '病虫害知识',
    rules: '规则查询', unknown: '通用回答'
  };

  function nowTime() {
    return new Date().toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' });
  }

  function save() {
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(records.slice(-40))); } catch (e) {}
  }

  function makeMessage(role, text, typing, timeText) {
    var row = document.createElement('div');
    row.className = 'msg ' + role;
    var av = document.createElement('div');
    av.className = 'msg-avatar ' + (role === 'u' ? 'user' : 'assistant');
    if (role === 'u') av.textContent = userInitial; else av.innerHTML = aiAvatar;
    var content = document.createElement('div');
    content.className = 'msg-content';
    var meta = document.createElement('div');
    meta.className = 'msg-meta';
    var name = document.createElement('b');
    name.textContent = role === 'u' ? userName : '果园助手';
    var time = document.createElement('span');
    time.textContent = timeText || nowTime();
    meta.appendChild(name); meta.appendChild(time);
    var bubble = document.createElement('div');
    bubble.className = 'bubble';
    if (typing) {
      var dots = document.createElement('span');
      dots.className = 'typing';
      dots.innerHTML = '<i></i><i></i><i></i>';
      bubble.appendChild(dots);
    } else {
      bubble.textContent = text || '';
    }
    content.appendChild(meta); content.appendChild(bubble);
    row.appendChild(av); row.appendChild(content);
    chat.appendChild(row);
    chat.scrollTop = chat.scrollHeight;
    return { row: row, content: content, bubble: bubble, meta: meta };
  }

  function addFacts(content, facts, error) {
    if (error) {
      var warn = document.createElement('div');
      warn.className = 'facts-note';
      warn.textContent = '（AI 暂不可用：' + error + '，下面是数据库查询结果）';
      content.appendChild(warn);
    }
    if (!facts) return;
    var details = document.createElement('details');
    details.className = 'facts';
    var summary = document.createElement('summary');
    summary.textContent = '查看数据库依据';
    var pre = document.createElement('pre');
    pre.textContent = facts;
    details.appendChild(summary); details.appendChild(pre);
    content.appendChild(details);
  }

  function addIntent(meta, intent) {
    if (!intent) return;
    var badge = document.createElement('span');
    badge.className = 'intent-badge';
    badge.textContent = '理解：' + (INTENT_LABELS[intent] || intent);
    badge.title = '大模型识别出的查询类型';
    meta.appendChild(badge);
  }

  function addCopy(meta, text) {
    if (!text) return;
    var b = document.createElement('button');
    b.type = 'button'; b.className = 'copy-btn'; b.textContent = '复制';
    b.addEventListener('click', function () {
      var done = function () { b.textContent = '已复制'; setTimeout(function () { b.textContent = '复制'; }, 1200); };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(done).catch(done);
      } else { done(); }
    });
    meta.appendChild(b);
  }

  function addAnalysis(content, analysis, followups) {
    if (!analysis) return;
    var box = document.createElement('div');
    box.className = 'ai-analysis';
    var head = document.createElement('div');
    head.className = 'ai-analysis-head';
    var tag = document.createElement('span');
    tag.textContent = 'AI 分析';
    var label = document.createElement('b');
    label.textContent = analysis.label || '数据库查询';
    var lines = document.createElement('em');
    lines.textContent = (analysis.lines || 0) + ' 行依据';
    head.appendChild(tag); head.appendChild(label); head.appendChild(lines);
    var query = document.createElement('p');
    query.textContent = '查询路径：' + (analysis.query || '数据库查询');
    box.appendChild(head); box.appendChild(query);
    if (followups && followups.length) {
      var chips = document.createElement('div');
      chips.className = 'ai-followups';
      var title = document.createElement('span');
      title.textContent = '继续问';
      chips.appendChild(title);
      followups.slice(0, 3).forEach(function (q) {
        var b = document.createElement('button');
        b.type = 'button'; b.className = 'ai-chip'; b.textContent = q;
        b.addEventListener('click', function () { send(q); });
        chips.appendChild(b);
      });
      box.appendChild(chips);
    }
    content.appendChild(box);
  }

  function updateSend() {
    sendBtn.disabled = busy || !input.value.trim();
  }

  function setBusy(value) {
    busy = value;
    sendBtn.textContent = value ? '思考中…' : '发送';
    updateSend();
  }

  function renderRecord(rec) {
    if (rec.role === 'u') {
      makeMessage('u', rec.text, false, rec.time);
      return;
    }
    var m = makeMessage('a', rec.text, false, rec.time);
    addIntent(m.meta, rec.intent);
    if (rec.facts) addFacts(m.content, rec.facts, rec.error && !rec.answer ? rec.error : null);
    else if (rec.error) addFacts(m.content, null, rec.error);
    addAnalysis(m.content, rec.analysis, rec.followups);
    addCopy(m.meta, rec.answer || rec.text);
  }

  function restore() {
    try {
      var raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return;
      var stored = JSON.parse(raw);
      if (!Array.isArray(stored) || !stored.length) return;
      records = stored;
      chat.innerHTML = welcomeHTML;
      records.forEach(renderRecord);
      chat.scrollTop = chat.scrollHeight;
    } catch (e) {}
  }

  function resetChat() {
    records = [];
    try { localStorage.removeItem(STORAGE_KEY); } catch (e) {}
    chat.innerHTML = welcomeHTML;
    input.value = '';
    updateSend();
    input.focus();
    chat.scrollTop = 0;
  }

  async function send(text) {
    text = (text || input.value).trim();
    if (!text || busy) return;
    input.value = '';
    updateSend();
    var time = nowTime();
    makeMessage('u', text, false, time);
    records.push({ role: 'u', text: text, time: time });
    save();
    var pending = makeMessage('a', '', true);
    setBusy(true);

    try {
      var r = await fetch(ASK_URL, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: text, history: records.slice(-8) })
      });
      var d = await r.json();
      var answer = d.answer || d.facts || '暂时没有查到相关数据。';
      pending.bubble.textContent = answer;
      addIntent(pending.meta, d.intent);
      if (d.facts) addFacts(pending.content, d.facts, d.answer ? null : (d.error || '模型未就绪'));
      else if (d.error) addFacts(pending.content, null, d.error);
      addAnalysis(pending.content, d.analysis, d.followups);
      addCopy(pending.meta, d.answer || answer);
      records.push({
        role: 'a', text: answer, time: nowTime(), answer: d.answer,
        facts: d.facts || null, error: d.error || null, intent: d.intent || null,
        analysis: d.analysis || null, followups: d.followups || null
      });
      save();
    } catch (e) {
      pending.bubble.textContent = '请求失败：' + e.message;
      records.push({ role: 'a', text: '请求失败：' + e.message, time: nowTime(), error: e.message });
      save();
    } finally {
      setBusy(false);
      chat.scrollTop = chat.scrollHeight;
    }
  }

  sendBtn.addEventListener('click', function () { send(); });
  input.addEventListener('keydown', function (e) { if (e.key === 'Enter') send(); });
  input.addEventListener('input', updateSend);
  newBtn.addEventListener('click', resetChat);
  document.querySelectorAll('.quick').forEach(function (b) {
    b.addEventListener('click', function () { send(b.textContent); });
  });

  restore();
  updateSend();
  if (AI) {
    fetch(WARM_URL, { method: 'POST' }).catch(function () {});
  }
})();
