/* 学习工作台 V6.1 · 主题（与工作台共用 learning-demo-theme 键） */
(function () {
  var KEY = 'learning-demo-theme';
  var ALLOWED = ['sage', 'blue', 'rose'];
  var root = document.documentElement;
  var saved = 'sage';
  try {
    var raw = localStorage.getItem(KEY);
    if (ALLOWED.indexOf(raw) > -1) saved = raw;
  } catch (e) {
    saved = 'sage';
  }
  root.dataset.theme = saved;
  document.addEventListener('DOMContentLoaded', function () {
    var sel = document.getElementById('themeSelect');
    if (!sel) return;
    sel.value = saved;
    sel.addEventListener('change', function () {
      var v = ALLOWED.indexOf(sel.value) > -1 ? sel.value : 'sage';
      root.dataset.theme = v;
      try { localStorage.setItem(KEY, v); } catch (e) { /* 忽略存储异常 */ }
    });
  });
})();
