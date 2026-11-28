(function () {
  'use strict';
  var esc = function (s) {
    return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c];
    });
  };
  var store = window.WB_STORE;
  var subjects = window.WB_DATA.subjects;
  var params = new URLSearchParams(location.search);
  var subjectId = params.get('subject');
  if (!store.subjectById(subjectId)) subjectId = subjects[0].id;
  var chapterFilter = params.get('chapter') || '';
  var allQuestions = store.questionsOf(subjectId);
  var list = chapterFilter ? allQuestions.filter(function (q) { return q.chapter === chapterFilter; }) : allQuestions;
  if (!list.length) { chapterFilter = ''; list = allQuestions; }

  var run = {};
  list.forEach(function (q) {
    var a = store.answerOf(q.id);
    if (a) run[q.id] = a.chosen;
  });
  var index = 0;
  var jump = params.get('q');
  if (jump) list.forEach(function (q, i) { if (q.id === jump) index = i; });

  var LETTERS = ['A', 'B', 'C', 'D', 'E', 'F'];
  var tabs = document.getElementById('tabs');
  var quizPanel = document.getElementById('quizPanel');
  var resultPanel = document.getElementById('resultPanel');
  var qIndex = document.getElementById('qIndex');
  var qChapter = document.getElementById('qChapter');
  var qScore = document.getElementById('qScore');
  var qBar = document.getElementById('qBar');
  var qStem = document.getElementById('qStem');
  var qOptions = document.getElementById('qOptions');
  var qFeedback = document.getElementById('qFeedback');
  var prevBtn = document.getElementById('prevBtn');
  var nextBtn = document.getElementById('nextBtn');

  function answeredCount() { return Object.keys(run).length; }
  function rightCount() {
    var n = 0;
    list.forEach(function (q) { if (run[q.id] === q.answer) n++; });
    return n;
  }

  function renderTabs() {
    tabs.innerHTML = subjects.map(function (s) {
      var on = s.id === subjectId ? ' is-active' : '';
      return '<button class="tab' + on + '" type="button" role="tab" aria-selected="' + (s.id === subjectId) +
        '" data-subject="' + s.id + '">' + esc(s.name) + '</button>';
    }).join('');
    Array.prototype.forEach.call(tabs.querySelectorAll('.tab'), function (btn) {
      btn.addEventListener('click', function () {
        var id = btn.getAttribute('data-subject');
        if (id !== subjectId) location.href = 'quiz.html?subject=' + encodeURIComponent(id);
      });
    });
  }

  function renderScope() {
    var scope = document.getElementById('scope');
    var subject = store.subjectById(subjectId);
    var total = store.progressOf(subjectId);
    if (chapterFilter) {
      scope.hidden = false;
      scope.innerHTML = '本章：' + esc(chapterFilter) + '（' + list.length + ' 题）' +
        '　<a href="quiz.html?subject=' + encodeURIComponent(subjectId) + '">做本科全部 ' + total.total + ' 题</a>　' +
        '<a href="library.html?subject=' + encodeURIComponent(subjectId) + '&amp;chapter=' + encodeURIComponent(chapterFilter) + '">回课程资料</a>';
    } else {
      scope.hidden = false;
      scope.innerHTML = '本科共 ' + total.total + ' 题　·　已答 ' + total.done + ' 题　·　正确率 ' + total.accuracy + '%' +
        '　<a href="library.html?subject=' + encodeURIComponent(subjectId) + '">看课程资料</a>';
    }
  }

  function renderQuestion(flash) {
    var q = list[index];
    if (!q) return;
    var chosen = run[q.id];
    var answered = chosen !== undefined;
    qIndex.textContent = '第 ' + (index + 1) + ' / ' + list.length + ' 题';
    qChapter.textContent = q.chapter;
    qScore.textContent = '已答 ' + answeredCount() + ' · 答对 ' + rightCount();
    qBar.style.width = (answeredCount() / list.length * 100) + '%';
    qStem.textContent = q.stem;
    qOptions.innerHTML = q.options.map(function (opt, i) {
      var cls = 'option';
      if (answered) {
        if (i === q.answer) cls += ' is-right';
        else if (i === chosen) cls += ' is-wrong';
        if (flash && (i === chosen || i === q.answer)) cls += ' pop';
      }
      return '<button class="' + cls + '" type="button" data-i="' + i + '"' + (answered ? ' disabled' : '') +
        ' aria-label="选项 ' + LETTERS[i] + '"><span class="idx">' + LETTERS[i] + '</span><span class="txt">' + esc(opt) + '</span></button>';
    }).join('');
    Array.prototype.forEach.call(qOptions.querySelectorAll('.option'), function (btn) {
      btn.addEventListener('click', function () { choose(parseInt(btn.getAttribute('data-i'), 10)); });
    });
    if (answered) {
      var ok = chosen === q.answer;
      qFeedback.hidden = false;
      qFeedback.className = 'feedback' + (ok ? '' : ' is-bad');
      qFeedback.innerHTML = '<b>' + (ok ? '答对了' : '答错了') + '</b>　正确答案：' + LETTERS[q.answer] + '. ' + esc(q.options[q.answer]) +
        '<p class="explain">' + esc(q.explain) + '</p>';
    } else {
      qFeedback.hidden = true;
      qFeedback.className = 'feedback';
      qFeedback.innerHTML = '';
    }
    prevBtn.disabled = index === 0;
    nextBtn.textContent = index === list.length - 1 ? '看结果' : '下一题';
  }

  function choose(i) {
    var q = list[index];
    if (run[q.id] !== undefined) return;
    run[q.id] = i;
    store.answer(subjectId, q.id, i);
    renderQuestion(true);
  }

  function showResult() {
    var right = rightCount();
    var wrong = list.length - right;
    document.getElementById('resultTitle').textContent = store.subjectById(subjectId).name + ' · 本组完成';
    document.getElementById('resultSub').textContent = '共 ' + list.length + ' 题，答错 ' + wrong + ' 题已自动收进错题本；可去复习单再巩固。';
    document.getElementById('rRight').textContent = right;
    document.getElementById('rWrong').textContent = wrong;
    document.getElementById('rAcc').textContent = Math.round(right / list.length * 100) + '%';
    document.getElementById('toWrong').href = 'wrongbook.html?subject=' + encodeURIComponent(subjectId);
    quizPanel.hidden = true;
    resultPanel.hidden = false;
    window.scrollTo(0, 0);
  }

  prevBtn.addEventListener('click', function () {
    if (index > 0) { index--; renderQuestion(false); }
  });
  nextBtn.addEventListener('click', function () {
    var q = list[index];
    if (run[q.id] === undefined) {
      qFeedback.hidden = false;
      qFeedback.className = 'feedback is-bad';
      qFeedback.innerHTML = '<b>还没有作答</b>　先选一个选项，再进入下一题。';
      return;
    }
    if (index < list.length - 1) { index++; renderQuestion(false); }
    else showResult();
  });
  document.getElementById('againBtn').addEventListener('click', function () {
    run = {};
    index = 0;
    resultPanel.hidden = true;
    quizPanel.hidden = false;
    renderQuestion(false);
  });
  document.addEventListener('keydown', function (e) {
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    if (quizPanel.hidden) return;
    var tag = (e.target.tagName || '').toLowerCase();
    if (tag === 'input' || tag === 'select' || tag === 'textarea') return;
    var key = e.key;
    if (/^[1-9]$/.test(key)) {
      var i = Number(key) - 1;
      if (i < list[index].options.length) { e.preventDefault(); choose(i); }
    } else if (/^[a-fA-F]$/.test(key)) {
      var j = key.toUpperCase().charCodeAt(0) - 65;
      if (j < list[index].options.length) { e.preventDefault(); choose(j); }
    } else if (key === 'ArrowRight') {
      if (!nextBtn.disabled && run[list[index].id] !== undefined) nextBtn.click();
    } else if (key === 'ArrowLeft') {
      if (!prevBtn.disabled) prevBtn.click();
    }
  });

  renderTabs();
  renderScope();
  renderQuestion(false);
})();
