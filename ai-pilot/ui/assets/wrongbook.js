(function () {
  'use strict';
  var esc = function (s) {
    return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c];
    });
  };
  var store = window.WB_STORE;
  var subjects = window.WB_DATA.subjects;
  var LETTERS = ['A', 'B', 'C', 'D', 'E', 'F'];
  var params = new URLSearchParams(location.search);
  var filter = params.get('subject') || 'all';
  if (filter !== 'all' && !store.subjectById(filter)) filter = 'all';
  var q = params.get('q') || '';
  var sort = 'recent';
  var twice = false;

  var filterBar = document.getElementById('filterBar');
  var listEl = document.getElementById('wrongList');
  var emptyEl = document.getElementById('emptyState');
  var clearBtn = document.getElementById('clearBtn');
  var searchEl = document.getElementById('wrongSearch');
  var sortEl = document.getElementById('sortSelect');
  var twiceEl = document.getElementById('twiceChip');
  var batchAiBtn = document.getElementById('batchAiBtn');
  searchEl.value = q;

  function openBridge(payload) {
    location.href = 'assistant-demo.html?bridge=' + window.WB_BRIDGE.encodeBridge(payload);
  }
  function bridgeRow(row) {
    if (row.question) return { question: row.question, subject: row.subject, subjectName: row.subjectName };
    var found = store.questionById(row.qid);
    var subject = subjects.find(function (item) { return item.id === row.subject; });
    return { question: found ? found.question : {}, qid: row.qid, subject: row.subject, subjectName: subject ? subject.name : row.subject };
  }

  function countOf(subjectId) { return store.wrongList(subjectId).length; }

  function renderFilter() {
    var html = '<button class="chip' + (filter === 'all' ? ' is-active' : '') + '" type="button" data-filter="all" aria-pressed="' + (filter === 'all') + '">全部 ' + countOf(null) + '</button>';
    html += subjects.map(function (s) {
      return '<button class="chip' + (filter === s.id ? ' is-active' : '') + '" type="button" data-filter="' + s.id + '" aria-pressed="' + (filter === s.id) + '">' + esc(s.name) + ' ' + countOf(s.id) + '</button>';
    }).join('');
    filterBar.innerHTML = html;
    Array.prototype.forEach.call(filterBar.querySelectorAll('.chip'), function (btn) {
      btn.addEventListener('click', function () {
        filter = btn.getAttribute('data-filter');
        var url = 'wrongbook.html';
        if (filter !== 'all') url += '?subject=' + encodeURIComponent(filter);
        history.replaceState(null, '', url);
        render();
        var active = filterBar.querySelector('.chip.is-active');
        if (active) active.focus();
      });
    });
    twiceEl.classList.toggle('is-active', twice);
    twiceEl.setAttribute('aria-pressed', twice ? 'true' : 'false');
  }

  function rows() {
    var list = store.wrongList(filter === 'all' ? null : filter);
    var needle = q.trim().toLowerCase();
    if (twice) list = list.filter(function (r) { return r.times >= 2; });
    if (needle) {
      list = list.filter(function (r) {
        return [r.question.stem, r.question.chapter, r.question.explain, r.subjectName].join(' ').toLowerCase().indexOf(needle) > -1;
      });
    }
    if (sort === 'times') list.sort(function (a, b) { return b.times - a.times || b.ts - a.ts; });
    else if (sort === 'subject') list.sort(function (a, b) { return a.subject.localeCompare(b.subject) || b.ts - a.ts; });
    else list.sort(function (a, b) { return b.ts - a.ts; });
    return list;
  }

  function itemHtml(row) {
    var question = row.question;
    var chosenText = row.chosen !== undefined && question.options[row.chosen] ? LETTERS[row.chosen] + '. ' + question.options[row.chosen] : '未记录';
    var rightText = LETTERS[question.answer] + '. ' + question.options[question.answer];
    return '<article class="wrong-item ' + esc(row.subject) + '">' +
      '<div class="wrong-head"><span class="pill pill-subj ' + esc(row.subject) + '">' + esc(row.subjectName) + '</span>' +
      '<span class="muted">' + esc(question.chapter) + '</span><span class="badge-count" title="错误次数">' + esc(row.times) + '</span></div>' +
      '<p class="stem">' + esc(question.stem) + '</p>' +
      '<div class="answer-row"><div class="ans ans-bad"><b>我选</b>' + esc(chosenText) + '</div>' +
      '<div class="ans ans-good"><b>正确</b>' + esc(rightText) + '</div></div>' +
      '<details><summary>看解析</summary><p>' + esc(question.explain) + '</p></details>' +
      '<div class="item-actions"><button class="btn btn-sm" type="button" data-master="' + esc(row.qid) + '">标记已掌握</button>' +
      '<a class="btn btn-sm btn-ghost" href="quiz.html?subject=' + encodeURIComponent(row.subject) + '&amp;q=' + encodeURIComponent(row.qid) + '">再做一次</a>' +
      '<button class="btn btn-sm" type="button" data-ai-explain="' + esc(row.qid) + '">AI 讲解</button>' +
      '<button class="btn btn-sm btn-ghost" type="button" data-ai-generate="' + esc(row.qid) + '">再出 1 题</button></div>' +
    '</article>';
  }

  function render() {
    renderFilter();
    var list = rows();
    var total = countOf(null);
    document.getElementById('wrongCount').textContent = list.length + ' 道待复习' + (list.length !== total ? '（共 ' + total + '）' : '');
    batchAiBtn.disabled = list.length === 0;
    batchAiBtn.textContent = list.length > 5 ? '打包前 5 道交给 AI（共 ' + list.length + ' 道，将截断）' : '打包前 5 道交给 AI';
    clearBtn.disabled = total === 0;
    clearBtn.textContent = filter === 'all' ? '清空全部错题' : '清空本科错题';
    if (!list.length) {
      listEl.innerHTML = '';
      emptyEl.hidden = false;
      document.getElementById('bottomActions').hidden = total === 0;
      if (total === 0) {
        document.getElementById('emptyTitle').textContent = '这里还是空的';
        document.getElementById('emptyText').textContent = '去自测几道题，答错的会自动出现在这里。';
        document.getElementById('resetFilter').hidden = true;
      } else {
        document.getElementById('emptyTitle').textContent = '没有符合条件的错题';
        document.getElementById('emptyText').textContent = '换个关键词，或清除筛选条件看看全部错题。';
        document.getElementById('resetFilter').hidden = false;
      }
      return;
    }
    emptyEl.hidden = true;
    document.getElementById('bottomActions').hidden = false;
    listEl.innerHTML = list.map(itemHtml).join('');
  }

  searchEl.addEventListener('input', function () { q = searchEl.value; render(); });
  sortEl.addEventListener('change', function () { sort = sortEl.value; render(); });
  twiceEl.addEventListener('click', function () { twice = !twice; render(); });
  document.getElementById('resetFilter').addEventListener('click', function () {
    q = ''; twice = false; searchEl.value = ''; render();
  });
  listEl.addEventListener('click', function (e) {
    var explainBtn = e.target.closest('[data-ai-explain]');
    var generateBtn = e.target.closest('[data-ai-generate]');
    if (explainBtn || generateBtn) {
      var qid = (explainBtn || generateBtn).getAttribute(explainBtn ? 'data-ai-explain' : 'data-ai-generate');
      var row = rows().find(function (item) { return item.qid === qid; });
      if (row) openBridge(explainBtn ? window.WB_BRIDGE.buildExplainPayload(bridgeRow(row)) : window.WB_BRIDGE.buildGeneratePayload([bridgeRow(row)]));
      return;
    }
    var btn = e.target.closest('[data-master]');
    if (!btn) return;
    store.master(btn.getAttribute('data-master'));
    render();
  });
  batchAiBtn.addEventListener('click', function () {
    var list = rows();
    if (list.length > 5) window.alert('最多发送前 5 道错题；其余 ' + (list.length - 5) + ' 道未打包。');
    openBridge(window.WB_BRIDGE.buildGeneratePayload(list.slice(0, 5).map(bridgeRow)));
  });
  clearBtn.addEventListener('click', function () {
    var scope = filter === 'all' ? null : filter;
    var name = scope ? store.subjectById(scope).name : '全部';
    if (!window.confirm('确定清空' + name + '错题吗？清空后无法恢复。')) return;
    store.clearWrong(scope);
    render();
  });

  render();
  if (window.WB_SYNC) window.WB_SYNC.pull().then(function () { render(); });
  window.addEventListener('pageshow', render);
})();
