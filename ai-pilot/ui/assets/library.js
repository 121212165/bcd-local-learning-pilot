(function () {
  'use strict';
  var esc = function (s) {
    return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c];
    });
  };
  var subjects = window.WB_DATA.subjects;
  var store = window.WB_STORE;
  var params = new URLSearchParams(location.search);
  var state = { q: '', subject: params.get('subject') || 'all', openChapter: params.get('chapter') || '' };

  var searchEl = document.getElementById('courseSearch');
  var chipsEl = document.getElementById('subjectChips');
  var listEl = document.getElementById('courseList');
  var emptyEl = document.getElementById('emptyState');
  var countEl = document.getElementById('courseCount');
  var hintEl = document.getElementById('courseHint');
  var toggleAll = document.getElementById('toggleAll');
  var allOpen = false;

  function chapterKey(subjectId, chapter) { return subjectId + '|' + chapter; }

  function markText(text, needle) {
    if (!needle) return esc(text);
    var lower = text.toLowerCase();
    var at = lower.indexOf(needle);
    if (at < 0) return esc(text);
    return esc(text.slice(0, at)) + '<mark>' + esc(text.slice(at, at + needle.length)) + '</mark>' + esc(text.slice(at + needle.length));
  }

  function chapterScore(subject, chapter, needle) {
    if (!needle) return 1;
    var hay = [subject.name, subject.intro, chapter.name].concat(chapter.points.map(function (p) { return p.t + ' ' + p.d; })).join(' ').toLowerCase();
    return hay.indexOf(needle) > -1 ? 1 : 0;
  }

  function render() {
    var needle = state.q.trim().toLowerCase();
    chipsEl.innerHTML = '<button class="chip' + (state.subject === 'all' ? ' is-active' : '') + '" type="button" data-subject="all">全部 ' + subjects.length + '</button>' +
      subjects.map(function (s) {
        return '<button class="chip' + (state.subject === s.id ? ' is-active' : '') + '" type="button" data-subject="' + s.id + '">' + esc(s.name) + '</button>';
      }).join('');
    Array.prototype.forEach.call(chipsEl.querySelectorAll('[data-subject]'), function (btn) {
      btn.addEventListener('click', function () {
        state.subject = btn.getAttribute('data-subject');
        render();
      });
    });

    var html = '';
    var visibleChapters = 0;
    subjects.forEach(function (subject) {
      if (state.subject !== 'all' && state.subject !== subject.id) return;
      var chapters = subject.chapters.filter(function (chapter) {
        return chapterScore(subject, chapter, needle);
      });
      if (needle && !chapters.length) return;
      visibleChapters += chapters.length;
      var progress = store.progressOf(subject.id);
      html += '<section class="course-block" data-subject="' + subject.id + '">' +
        '<div class="course-top"><div><h2>' + esc(subject.name) + '</h2><p>' + esc(subject.intro) + '</p></div>' +
        '<div class="course-stat"><b>' + progress.percent + '%</b>已答 ' + progress.done + ' / ' + progress.total + ' 题　·　正确率 ' + progress.accuracy + '%</div></div>' +
        '<div class="progress-line" aria-hidden="true"><i style="width:' + progress.percent + '%"></i></div>';
      chapters.forEach(function (chapter) {
        var key = chapterKey(subject.id, chapter.name);
        var open = allOpen || (state.openChapter && (state.openChapter === chapter.name || state.openChapter === key)) || (needle && chapters.length === 1);
        html += '<details class="chapter"' + (open ? ' open' : '') + '>' +
          '<summary>' + markText(chapter.name, needle) + '<span class="tag">' + chapter.points.length + ' 个要点</span></summary>' +
          chapter.points.map(function (p) {
            return '<div class="point"><b>' + markText(p.t, needle) + '</b><span>' + markText(p.d, needle) + '</span></div>';
          }).join('') +
          '<div class="chapter-foot">' +
            '<a href="quiz.html?subject=' + encodeURIComponent(subject.id) + '&amp;chapter=' + encodeURIComponent(chapter.name) + '">做本章自测 ' + chapter.name + ' →</a>' +
            '<a href="search.html?q=' + encodeURIComponent(chapter.name) + '">搜索相关资料</a>' +
          '</div>' +
        '</details>';
      });
      html += '</section>';
    });

    listEl.innerHTML = html;
    emptyEl.hidden = visibleChapters > 0;
    listEl.hidden = visibleChapters === 0;
    countEl.textContent = needle ? '匹配 ' + visibleChapters + ' 个章节' : '共 ' + visibleChapters + ' 个章节 · ' + subjects.length + ' 门课';
    hintEl.textContent = needle ? '匹配「' + state.q.trim() + '」' : '按标题与知识点匹配';
    Array.prototype.forEach.call(listEl.querySelectorAll('details'), function (d) {
      d.addEventListener('toggle', function () {
        if (d.open) state.openChapter = d.querySelector('summary').textContent.replace(/\d+ 个要点$/, '').trim();
      });
    });
    if (state.openChapter) {
      var target = listEl.querySelector('details[open]');
      if (target && needle) target.scrollIntoView({ block: 'center' });
    }
  }

  searchEl.addEventListener('input', function () {
    state.q = searchEl.value;
    render();
  });
  document.getElementById('resetFilter').addEventListener('click', function () {
    state.q = '';
    state.subject = 'all';
    state.openChapter = '';
    searchEl.value = '';
    render();
  });
  toggleAll.addEventListener('click', function () {
    allOpen = !allOpen;
    toggleAll.textContent = allOpen ? '全部收起' : '全部展开';
    Array.prototype.forEach.call(listEl.querySelectorAll('details'), function (d) { d.open = allOpen; });
  });
  document.addEventListener('keydown', function (e) {
    if ((e.ctrlKey || e.metaKey) && String(e.key).toLowerCase() === 'k') {
      e.preventDefault();
      location.href = 'search.html';
    }
  });

  if (params.get('q')) { state.q = params.get('q'); searchEl.value = state.q; }
  render();
})();
