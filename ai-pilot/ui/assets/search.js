(function () {
  'use strict';
  var esc = function (s) {
    return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c];
    });
  };
  var store = window.WB_STORE;
  var subjects = window.WB_DATA.subjects;
  var input = document.getElementById('q');
  var resultsEl = document.getElementById('results');
  var emptyEl = document.getElementById('empty');
  var countEl = document.getElementById('count');
  var hintEl = document.getElementById('hint');
  var params = new URLSearchParams(location.search);
  var state = { q: params.get('q') || '', kind: 'all' };
  input.value = state.q;

  var PAGES = [
    { kind: '页面', title: '今日', desc: '继续上次、学习节奏与已加入的版本', href: 'workbench-demo.html', text: '今日 工作台 继续上次 学习节奏' },
    { kind: '页面', title: '课程与资料', desc: '三门课的结构化知识点', href: 'library.html', text: '课程 资料 知识点 章节' },
    { kind: '页面', title: '自测', desc: '逐题作答并即时判分', href: 'quiz.html', text: '自测 答题 判分 正确率' },
    { kind: '页面', title: '错题本', desc: '答错题自动汇总', href: 'wrongbook.html', text: '错题 错题本 复习' },
    { kind: '页面', title: '复习单', desc: '按章节打印复习单', href: 'review.html', text: '复习单 打印 章节' },
    { kind: '页面', title: '版本管理', desc: '版本预览、差异与审核', href: 'versions-demo.html', text: '版本 管理 审核 差异' },
    { kind: '页面', title: '学习助手', desc: '把材料整理成复习内容', href: 'assistant-demo.html', text: '助手 生成 整理 模型' }
  ];

  function mark(text, needle, limit) {
    var s = String(text || '');
    if (limit && s.length > limit) s = s.slice(0, limit) + '…';
    if (!needle) return esc(s);
    var lower = s.toLowerCase();
    var at = lower.indexOf(needle);
    if (at < 0) return esc(s);
    return esc(s.slice(0, at)) + '<mark>' + esc(s.slice(at, at + needle.length)) + '</mark>' + esc(s.slice(at + needle.length));
  }

  function collect() {
    var items = [];
    subjects.forEach(function (subject) {
      subject.chapters.forEach(function (chapter) {
        var body = chapter.points.map(function (p) { return p.t + '：' + p.d; }).join(' ');
        items.push({
          kind: '课程', subject: subject.name, title: subject.name + ' · ' + chapter.name,
          desc: chapter.points[0] ? chapter.points[0].t + '：' + chapter.points[0].d : '',
          href: 'library.html?subject=' + encodeURIComponent(subject.id) + '&chapter=' + encodeURIComponent(chapter.name),
          text: subject.name + ' ' + chapter.name + ' ' + body
        });
      });
      store.questionsOf(subject.id).forEach(function (q) {
        items.push({
          kind: '自测题', subject: subject.name, title: q.chapter + ' · ' + q.stem,
          desc: '答案：' + q.options[q.answer] + '　·　' + q.explain,
          href: 'quiz.html?subject=' + encodeURIComponent(subject.id) + '&q=' + encodeURIComponent(q.id),
          text: subject.name + ' ' + q.chapter + ' ' + q.stem + ' ' + q.options.join(' ') + ' ' + q.explain
        });
      });
    });
    store.wrongList(null).forEach(function (row) {
      items.push({
        kind: '错题', subject: row.subjectName, title: row.subjectName + ' · ' + row.question.chapter + ' · ' + row.question.stem,
        desc: '错误 ' + row.times + ' 次　·　正确答案：' + row.question.options[row.question.answer],
        href: 'wrongbook.html?q=' + encodeURIComponent(row.question.chapter),
        text: row.subjectName + ' ' + row.question.chapter + ' ' + row.question.stem + ' ' + row.question.explain
      });
    });
    PAGES.forEach(function (p) {
      items.push({ kind: p.kind, title: p.title, desc: p.desc, href: p.href, text: p.title + ' ' + p.desc + ' ' + p.text });
    });
    return items;
  }

  var ALL = collect();
  var SUGGEST = ['首过效应', '桂枝汤', '心尖搏动', '氨基糖苷', '少阳病', '心电图'];

  function render() {
    var needle = state.q.trim().toLowerCase();
    var pool = ALL.filter(function (it) { return state.kind === 'all' || it.kind === state.kind; });
    var rows = needle ? pool.filter(function (it) { return it.text.toLowerCase().indexOf(needle) > -1; }) : [];
    countEl.textContent = needle ? '找到 ' + rows.length + ' 条结果' : '输入关键词开始搜索';
    hintEl.textContent = needle ? '按「' + state.q.trim() + '」匹配' : '支持课程、题目、错题与页面';
    emptyEl.hidden = rows.length > 0;
    document.getElementById('emptyTitle').textContent = needle ? '没有匹配结果' : '从常用词开始';
    document.getElementById('emptyText').textContent = needle ? '换个关键词，或切换上方的类型筛选。' : '点下面的词快速搜索，也可以直接输入。';
    document.getElementById('suggest').innerHTML = SUGGEST.map(function (s) { return '<button type="button" data-q="' + esc(s) + '">' + esc(s) + '</button>'; }).join('');
    Array.prototype.forEach.call(document.querySelectorAll('#suggest [data-q]'), function (btn) {
      btn.addEventListener('click', function () {
        state.q = btn.getAttribute('data-q');
        input.value = state.q;
        render();
      });
    });

    if (!needle) { resultsEl.innerHTML = ''; return; }
    var groups = {};
    rows.forEach(function (it) { (groups[it.kind] = groups[it.kind] || []).push(it); });
    var order = ['课程', '自测题', '错题', '页面'];
    resultsEl.innerHTML = order.filter(function (k) { return groups[k]; }).map(function (kind) {
      return '<div class="sg">' + esc(kind) + ' · ' + groups[kind].length + '</div>' + groups[kind].map(function (it) {
        return '<a class="res" href="' + it.href + '"><span class="k">' + esc(kind) + '</span><b>' + mark(it.title, needle, 60) + '</b>' +
          '<p>' + mark(it.desc, needle, 90) + '</p></a>';
      }).join('');
    }).join('');
  }

  input.addEventListener('input', function () { state.q = input.value; render(); });
  Array.prototype.forEach.call(document.querySelectorAll('#kinds [data-kind]'), function (btn) {
    btn.addEventListener('click', function () {
      state.kind = btn.getAttribute('data-kind');
      Array.prototype.forEach.call(document.querySelectorAll('#kinds .chip'), function (b) {
        b.classList.toggle('is-active', b === btn);
      });
      render();
    });
  });
  document.addEventListener('keydown', function (e) {
    if ((e.ctrlKey || e.metaKey) && String(e.key).toLowerCase() === 'k') {
      e.preventDefault();
      input.focus();
      input.select();
    }
  });
  if (state.q) input.focus();
  render();
})();
