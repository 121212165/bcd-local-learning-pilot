(function () {
  'use strict';
  var esc = function (s) {
    return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c];
    });
  };
  var store = window.WB_STORE;
  var LETTERS = ['A', 'B', 'C', 'D', 'E', 'F'];
  var paper = document.getElementById('paper');
  var printDoc = document.getElementById('printDoc');
  var withExplain = document.getElementById('withExplain');
  var printBtn = document.getElementById('printBtn');
  var toggleAll = document.getElementById('toggleAll');
  var allOpen = true;

  function pad(n) { return n < 10 ? '0' + n : '' + n; }
  function today() {
    var d = new Date();
    return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate());
  }
  function stamp() {
    var d = new Date();
    return today() + ' ' + pad(d.getHours()) + ':' + pad(d.getMinutes());
  }
  function bySubject(groups) {
    var out = [];
    var index = {};
    groups.forEach(function (g) {
      if (!index[g.subject]) {
        index[g.subject] = { subject: g.subject, name: g.subjectName, chapters: [] };
        out.push(index[g.subject]);
      }
      index[g.subject].chapters.push(g);
    });
    return out;
  }
  function qHtml(row) {
    var q = row.question;
    return '<li class="review-q">' +
      '<p class="rq-stem">' + esc(q.stem) + '</p>' +
      '<p class="rq-ans">答案：' + LETTERS[q.answer] + '. ' + esc(q.options[q.answer]) + '</p>' +
      '<p class="rq-exp' + (withExplain.checked ? '' : ' hidden') + '">解析：' + esc(q.explain) + '</p>' +
      '<label class="master"><input type="checkbox" data-master="' + esc(row.qid) + '"> 已掌握，移出错题本</label>' +
    '</li>';
  }
  function chapterHtml(group) {
    return '<div class="rv-block"><h4>' + esc(group.chapter) + '</h4><ol>' +
      group.items.map(qHtml).join('') + '</ol></div>';
  }

  function render() {
    var groups = store.reviewGroups();
    var total = groups.reduce(function (n, g) { return n + g.items.length; }, 0);
    if (!total) {
      paper.innerHTML = '<div class="empty"><strong>复习单还是空的</strong>答错题之后，这里会按科目和章节自动排好。' +
        '<div class="actions"><a class="btn" href="quiz.html">去自测</a></div></div>';
      printBtn.disabled = true;
      toggleAll.disabled = true;
      printDoc.innerHTML = '';
      return;
    }
    printBtn.disabled = false;
    toggleAll.disabled = false;
    var subjects = bySubject(groups);
    var html = '<div class="paper-head"><h1>复习单</h1><p class="muted small">生成时间：' + stamp() + ' · 共 ' + total + ' 道错题 · 建议遮住答案重做一遍</p></div>';
    subjects.forEach(function (s) {
      var count = s.chapters.reduce(function (n, g) { return n + g.items.length; }, 0);
      html += '<details class="rv-group" ' + (allOpen ? 'open' : '') + '>' +
        '<summary><span class="subj-bar ' + esc(s.subject) + '" style="width:3px;height:14px;border-radius:2px"></span>' +
        esc(s.name) + '<span class="count">' + count + ' 题</span></summary>' +
        '<div class="rv-body">' + s.chapters.map(chapterHtml).join('') + '</div></details>';
    });
    paper.innerHTML = html;
    buildPrint(subjects, total);
  }

  function buildPrint(subjects, total) {
    var CAP = 700;
    var pages = [];
    var page = { blocks: [], height: 0 };
    function push(html, h) {
      if (page.height + h > CAP && page.blocks.length) {
        pages.push(page);
        page = { blocks: [], height: 0 };
      }
      page.blocks.push(html);
      page.height += h;
    }
    subjects.forEach(function (s) {
      push('<h3 class="pv-subj">' + esc(s.name) + '</h3>', 34);
      s.chapters.forEach(function (g) {
        push('<h4 class="pv-chapter">' + esc(g.chapter) + '</h4>', 26);
        g.items.forEach(function (row) {
          var q = row.question;
          var h = 26 + Math.ceil(q.stem.length / 30) * 21 + Math.ceil(q.options[q.answer].length / 30) * 21 +
            (withExplain.checked ? Math.ceil(q.explain.length / 34) * 19 + 8 : 0);
          push('<div class="pv-q"><p class="rq-stem">' + esc(q.stem) + '</p><p class="rq-ans">答案：' +
            LETTERS[q.answer] + '. ' + esc(q.options[q.answer]) + '</p>' +
            (withExplain.checked ? '<p class="rq-exp">解析：' + esc(q.explain) + '</p>' : '') + '</div>', h + 10);
        });
      });
    });
    if (page.blocks.length) pages.push(page);
    var totalPages = pages.length;
    printDoc.innerHTML = pages.map(function (p, i) {
      return '<section class="print-page"><div class="print-page-head"><span>学习工作台 · 复习单 · 共 ' + total + ' 题</span><span>' + today() + '</span></div>' +
        '<p class="print-name">姓名：____________　日期：____________　完成情况：____________</p>' + p.blocks.join('') +
        '<div class="print-page-foot">第 ' + (i + 1) + ' / ' + totalPages + ' 页</div></section>';
    }).join('');
  }

  withExplain.addEventListener('change', render);
  toggleAll.addEventListener('click', function () {
    allOpen = !allOpen;
    Array.prototype.forEach.call(paper.querySelectorAll('.rv-group'), function (d) { d.open = allOpen; });
    toggleAll.textContent = allOpen ? '全部收起' : '全部展开';
  });
  paper.addEventListener('change', function (e) {
    var box = e.target.closest('[data-master]');
    if (!box || !box.checked) return;
    store.master(box.getAttribute('data-master'));
    render();
  });
  printBtn.addEventListener('click', function () { window.print(); });

  render();
  if (window.WB_SYNC) window.WB_SYNC.pull().then(render);
})();
