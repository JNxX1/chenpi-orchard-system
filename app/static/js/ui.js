/* 全站轻交互：卡片入场、数字滚动、长表格收纳/筛选、按钮涟漪 */
(function () {
  'use strict';
  var body = document.body;
  if (!body) return;
  body.classList.add('ui-ready');
  var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  /* 1. 滚动入场 */
  var revealItems = document.querySelectorAll('.card, .stat, .feature-split, .photo-band figure, .page-cover');
  if (!reduce && 'IntersectionObserver' in window) {
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          entry.target.classList.add('is-in');
          io.unobserve(entry.target);
        }
      });
    }, { rootMargin: '0px 0px -40px 0px', threshold: 0.04 });
    revealItems.forEach(function (el, index) {
      el.classList.add('reveal');
      el.style.transitionDelay = Math.min(index % 6, 5) * 35 + 'ms';
      io.observe(el);
    });
  }

  /* 2. 统计数字滚动 */
  if (!reduce) {
    document.querySelectorAll('.stat .v').forEach(function (el) {
      var raw = (el.textContent || '').trim();
      var match = raw.match(/^([0-9][0-9,]*(?:\.[0-9]+)?)(.*)$/);
      if (!match) return;
      var target = parseFloat(match[1].replace(/,/g, ''));
      if (!isFinite(target) || target === 0) return;
      var suffix = match[2] || '';
      var decimals = (match[1].split('.')[1] || '').length;
      var withComma = match[1].indexOf(',') >= 0;
      var start = null;
      var duration = 650;
      function frame(ts) {
        if (!start) start = ts;
        var p = Math.min(1, (ts - start) / duration);
        var eased = 1 - Math.pow(1 - p, 3);
        var value = target * eased;
        var text = withComma
          ? value.toLocaleString('zh-CN', { minimumFractionDigits: decimals, maximumFractionDigits: decimals })
          : value.toFixed(decimals);
        el.textContent = text + suffix;
        if (p < 1) requestAnimationFrame(frame);
      }
      el.textContent = (withComma ? '0' : (0).toFixed(decimals)) + suffix;
      requestAnimationFrame(frame);
    });
  }

  /* 3. 长表格：默认收起 + 本表筛选 */
  document.querySelectorAll('table').forEach(function (table) {
    if (table.dataset.noEnhance || table.classList.contains('db-table')) return;
    if (table.closest('.chat')) return;
    var rows = Array.prototype.slice.call(table.rows).filter(function (row) {
      return row.querySelectorAll('td').length > 0;
    });
    if (rows.length <= 7) return;
    var limit = 7;
    var expanded = false;
    var query = '';
    var tools = document.createElement('div');
    tools.className = 'table-tools';
    var count = document.createElement('span');
    count.className = 'table-count';
    var search = document.createElement('input');
    search.type = 'search';
    search.placeholder = '筛选本表…';
    search.setAttribute('aria-label', '筛选本表');
    var toggle = document.createElement('button');
    toggle.type = 'button';
    toggle.className = 'btn sm o table-toggle';

    function apply() {
      var visible = 0;
      rows.forEach(function (row, index) {
        var text = (row.textContent || '').toLowerCase();
        var match = !query || text.indexOf(query) >= 0;
        var show = match && (query || expanded || index < limit);
        row.hidden = !show;
        if (show) visible++;
      });
      count.textContent = '共 ' + rows.length + ' 行' + (query ? ' · 匹配 ' + visible :
        ' · 显示 ' + (expanded ? rows.length : Math.min(limit, rows.length)));
      toggle.textContent = expanded ? '收起' : '展开全部 ' + rows.length + ' 行';
      toggle.hidden = !!query;
      tools.classList.toggle('has-query', !!query);
    }

    search.addEventListener('input', function () {
      query = search.value.trim().toLowerCase();
      apply();
    });
    toggle.addEventListener('click', function () {
      expanded = !expanded;
      apply();
    });
    tools.appendChild(count);
    tools.appendChild(search);
    tools.appendChild(toggle);
    table.parentNode.insertBefore(tools, table);
    apply();
  });

  /* 4. 按钮涟漪 */
  document.addEventListener('click', function (event) {
    var button = event.target.closest && event.target.closest('.btn');
    if (!button || reduce) return;
    var rect = button.getBoundingClientRect();
    var ripple = document.createElement('span');
    ripple.className = 'btn-ripple';
    var size = Math.max(rect.width, rect.height);
    ripple.style.width = ripple.style.height = size + 'px';
    ripple.style.left = (event.clientX - rect.left - size / 2) + 'px';
    ripple.style.top = (event.clientY - rect.top - size / 2) + 'px';
    button.appendChild(ripple);
    setTimeout(function () { ripple.remove(); }, 520);
  });
})();