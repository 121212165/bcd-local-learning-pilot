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

  var materialsEl = document.getElementById('myMaterials');
  var materialsGrid = document.getElementById('materialsGrid');
  var materialsHint = document.getElementById('materialsHint');
  var materialsCount = document.getElementById('materialsCount');
  var materialFile = document.getElementById('materialFile');

  function shortDate(value) {
    var d = new Date(value);
    if (isNaN(d.getTime())) return '';
    return d.getFullYear() + '-' + ('0' + (d.getMonth() + 1)).slice(-2) + '-' + ('0' + d.getDate()).slice(-2);
  }

  function renderMaterials(rows) {
    materialsEl.hidden = false;
    materialsCount.textContent = rows.length + ' 份';
    if (!rows.length) {
      materialsGrid.innerHTML = '<p class="materials-empty">还没有云端资料。点“上传资料”添加第一份，或在版本管理中导入。</p>';
      return;
    }
    materialsGrid.innerHTML = rows.map(function (row) {
      return '<a class="material-card" href="versions-demo.html?id=' + encodeURIComponent(row.id) + '">' +
        '<b>' + esc(row.title || '未命名资料') + '</b>' +
        '<span>' + esc(row.version || '') + ' · ' + esc(shortDate(row.created_at)) + '</span></a>';
    }).join('');
  }

  function loadMaterials() {
    materialsEl.hidden = false;
    if (!window.WB_AUTH || !window.WB_AUTH.session()) {
      materialsCount.textContent = '';
      materialsHint.innerHTML = '登录后显示你的云端资料，并支持上传 docx / pdf / md。 <a href="login.html?return=library.html">去登录</a>';
      materialsGrid.innerHTML = '';
      return;
    }
    if (!window.WB_CLOUD) { materialsHint.textContent = '云端模块未加载，请刷新重试。'; return; }
    materialsHint.textContent = '正在读取云端资料…';
    window.WB_CLOUD.get('versions', 'select=id,version,title,created_at&is_seed=eq.false&order=id.desc&limit=200')
      .then(function (rows) {
        materialsHint.textContent = '上传后会进入云端，换设备登录同一账号即可看到。';
        renderMaterials(Array.isArray(rows) ? rows : []);
      })
      .catch(function () {
        materialsHint.textContent = '云端资料暂时不可用，请稍后刷新重试。';
      });
  }

  if (materialFile) {
    materialFile.addEventListener('change', async function (event) {
      var files = Array.prototype.slice.call(event.target.files || []);
      event.target.value = '';
      if (!files.length) return;
      if (!window.WB_CLOUD || !window.WB_AUTH || !window.WB_AUTH.session()) { materialsHint.textContent = '请先登录再上传资料。'; return; }
      if (!window.WB_INTAKE) { materialsHint.textContent = '文件读入模块未加载，请刷新重试。'; return; }
      var done = 0, failed = [];
      materialsHint.textContent = '正在上传 ' + files.length + ' 份资料…';
      for (var i = 0; i < files.length; i++) {
        var before = window.WB_INTAKE.items.length;
        try {
          var item = await window.WB_INTAKE.addFile(files[i]);
          await window.WB_CLOUD.request('versions', {
            method: 'POST',
            headers: { Prefer: 'return=minimal' },
            body: JSON.stringify({
              version: 'U' + Date.now().toString(36).toUpperCase(),
              title: item.name.replace(/\.[^.]+$/, '') || item.name,
              body: item.content
            })
          });
          done++;
        } catch (error) {
          failed.push(files[i].name + '：' + (error && error.message ? error.message : '上传失败'));
        } finally {
          while (window.WB_INTAKE.items.length > before) window.WB_INTAKE.remove(window.WB_INTAKE.items.length - 1);
        }
      }
      materialsHint.textContent = (done ? '已上传 ' + done + ' 份。' : '没有资料上传成功。') + (failed.length ? ' 失败：' + failed.join('；') : '');
      loadMaterials();
    });
  }
  loadMaterials();

  if (params.get('q')) { state.q = params.get('q'); searchEl.value = state.q; }
  render();
})();
