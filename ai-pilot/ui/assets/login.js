/* 登录 / 注册页交互（无第三方依赖） */
(function () {
  'use strict';

  var auth = window.WB_AUTH;
  var form = document.getElementById('authForm');
  var emailInput = document.getElementById('email');
  var passwordInput = document.getElementById('password');
  var confirmInput = document.getElementById('confirm');
  var confirmField = document.getElementById('confirmField');
  var submitBtn = document.getElementById('submitBtn');
  var statusEl = document.getElementById('status');
  var toggleBtn = document.getElementById('toggleMode');
  var formTitle = document.getElementById('formTitle');
  var returnHint = document.getElementById('returnHint');

  var mode = 'login';

  var MESSAGES = {
    invalid_credentials: '邮箱或密码不正确',
    email_exists: '该邮箱已注册，请直接登录',
    weak_password: '密码至少 6 位',
    email_not_confirmed: '请先确认邮件后再登录',
    rate_limited: '请求过于频繁，请稍后再试',
    network_error: '网络异常，请检查后重试',
    email_confirmation_required: '确认邮件已发送，请查收后再登录',
    not_configured: '请先运行配置生成脚本后再登录',
    unknown_error: '操作失败，请稍后再试'
  };

  function setStatus(text, kind) {
    statusEl.textContent = text || '';
    statusEl.dataset.kind = kind || '';
  }

  function target() {
    var fromAuth = auth && auth.safeReturn ? auth.safeReturn() : '';
    if (fromAuth) return fromAuth;
    var match = /[?&]return=([^&]+)/.exec(window.location.search || '');
    if (match) {
      var value = '';
      try { value = decodeURIComponent(match[1]); } catch (e) { value = ''; }
      if (/^[A-Za-z0-9._-]+\.html(\?[^#]*)?$/.test(value) && value !== 'login.html') return value;
    }
    return 'workbench-demo.html';
  }

  function applyMode(next) {
    mode = next;
    var isRegister = mode === 'register';
    formTitle.textContent = isRegister ? '注册' : '登录';
    submitBtn.textContent = isRegister ? '注册并登录' : '登录';
    toggleBtn.textContent = isRegister ? '返回登录' : '注册新账号';
    confirmField.hidden = !isRegister;
    passwordInput.setAttribute('autocomplete', isRegister ? 'new-password' : 'current-password');
    setStatus('');
    var dest = target();
    if (dest && dest !== 'workbench-demo.html') {
      returnHint.hidden = false;
      returnHint.textContent = '登录后将返回：' + dest;
    } else {
      returnHint.hidden = true;
      returnHint.textContent = '';
    }
  }

  function validate() {
    var email = (emailInput.value || '').trim();
    var password = passwordInput.value || '';
    if (!email || email.indexOf('@') === -1) return '请输入有效的邮箱地址';
    if (password.length < 6) return '密码至少 6 位';
    if (mode === 'register' && password !== (confirmInput.value || '')) return '两次输入的密码不一致';
    return '';
  }

  function busy(flag) {
    submitBtn.disabled = flag;
    submitBtn.textContent = flag ? '处理中…' : (mode === 'register' ? '注册并登录' : '登录');
  }

  function handle(result) {
    if (result && result.ok) {
      window.location.href = target();
      return;
    }
    var code = (result && result.code) || 'unknown_error';
    setStatus(MESSAGES[code] || MESSAGES.unknown_error, 'error');
  }

  function onSubmit(event) {
    event.preventDefault();
    var problem = validate();
    if (problem) { setStatus(problem, 'error'); return; }
    if (!auth || auth.configError === 'not_configured') {
      setStatus(MESSAGES.not_configured, 'error');
      return;
    }
    busy(true);
    setStatus('正在处理…');
    var email = (emailInput.value || '').trim();
    var password = passwordInput.value;
    var action = mode === 'register' ? auth.signUp(email, password) : auth.signIn(email, password);
    action.then(handle, function () {
      setStatus(MESSAGES.network_error, 'error');
    }).then(function () { busy(false); });
  }

  form.addEventListener('submit', onSubmit);
  toggleBtn.addEventListener('click', function () {
    applyMode(mode === 'login' ? 'register' : 'login');
  });

  applyMode('login');
  if (auth && auth.configError === 'not_configured') setStatus(MESSAGES.not_configured, 'error');

  if (auth && auth.session()) {
    auth.refreshIfNeeded().then(function (s) {
      if (s) window.location.href = target();
    });
  }
})();
