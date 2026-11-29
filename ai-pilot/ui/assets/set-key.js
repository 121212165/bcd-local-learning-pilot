(function () {
  'use strict';
  var $ = function (id) { return document.getElementById(id); };
  var MODEL = /^[A-Za-z0-9._:\/-]{1,128}$/;
  var BASE = /^https:\/\/[A-Za-z0-9.\-:]+(?:\/[A-Za-z0-9._~\/-]*)?$/;

  function collect() {
    var key = $('key').value.trim();
    var model = $('model').value.trim() || 'deepseek-flash';
    var base = $('base').value.trim() || 'https://api.deepseek.com';
    if (!key) return { error: '请先填写 API Key。' };
    if (key.indexOf('sk-') !== 0) return { error: 'Key 看起来不对：应以 sk- 开头。' };
    if (key.length < 20) return { error: 'Key 长度过短，请检查是否复制完整。' };
    if (/["\r\n&|<>^%]/.test(key)) return { error: 'Key 里含有不安全字符，请重新复制。' };
    if (!MODEL.test(model)) return { error: '模型名只能包含字母、数字、点、下划线、冒号、斜杠和短横线。' };
    if (!BASE.test(base)) return { error: '接口地址必须是以 https:// 开头的合法地址，且不含引号、空格或命令字符。' };
    return { key: key, model: model, base: base };
  }

  function buildCmd(d) {
    return [
      '@echo off',
      'setx LWB_AI_PROVIDER "openai_compatible" >nul',
      'setx LWB_AI_MODEL "' + d.model + '" >nul',
      'setx LWB_AI_BASE_URL "' + d.base + '" >nul',
      'setx LWB_AI_API_KEY "' + d.key + '" >nul',
      'echo.',
      'echo Done. Reopen your terminal for changes to take effect.',
      'echo Delete this file now: setup-key.cmd',
      'echo.',
      'pause'
    ].join('\r\n');
  }

  function download(text) {
    var blob = new Blob(['\ufeff' + text], { type: 'application/octet-stream' });
    var url = URL.createObjectURL(blob);
    var a = document.createElement('a');
    a.href = url;
    a.download = 'setup-key.cmd';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
  }

  $('gen').addEventListener('click', function (e) {
    e.preventDefault();
    var d = collect();
    if (d.error) { $('err').textContent = d.error; return; }
    $('err').textContent = '';
    download(buildCmd(d));
    $('out').style.display = 'block';
    $('out').textContent = buildCmd(d);
  });

  $('copy').addEventListener('click', function () {
    var d = collect();
    if (d.error) { $('err').textContent = d.error; return; }
    $('err').textContent = '';
    var cmd = buildCmd(d);
    var ta = document.createElement('textarea');
    ta.value = cmd;
    ta.style.position = 'fixed';
    ta.style.left = '-9999px';
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand('copy'); $('err').textContent = '已复制，粘贴到 PowerShell 里执行即可。'; }
    catch (e2) { $('err').textContent = '复制失败，请手动选中下方文本复制。'; }
    document.body.removeChild(ta);
    $('out').style.display = 'block';
    $('out').textContent = cmd;
  });
})();
