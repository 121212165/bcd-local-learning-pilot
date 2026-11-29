/* Supabase 邮箱登录客户端（无第三方依赖）
 * 密钥通过运行时注入的 window.WB_SUPABASE_CONFIG 提供，本文件不含任何密钥字面量。
 */
(function () {
  'use strict';

  var STORAGE_KEY = 'lwb:auth:v1';
  var TIMEOUT_MS = 10000;
  var cfg = window.WB_SUPABASE_CONFIG || null;
  var config = { url: '', anonKey: '', isLocal: false };
  var configError = '';

  function hostOf(url) {
    try { return new URL(url).hostname.toLowerCase(); } catch (e) { return ''; }
  }

  if (cfg && cfg.url && cfg.anonKey) {
    config.url = String(cfg.url).replace(/\/+$/, '');
    config.anonKey = String(cfg.anonKey);
    config.isLocal = /^(127\.0\.0\.1|localhost)$/.test(hostOf(cfg.url));
  } else {
    configError = 'not_configured';
  }

  function peekSession() {
    try {
      var raw = window.localStorage.getItem(STORAGE_KEY);
      if (!raw) return null;
      var value = JSON.parse(raw);
      if (!value || !value.access_token) return null;
      return value;
    } catch (e) {
      return null;
    }
  }

  function session() {
    var value = peekSession();
    if (!value) return null;
    if (!value.expires_at || Date.now() >= Number(value.expires_at)) {
      clearSession();
      return null;
    }
    return value;
  }

  function saveSession(value) {
    try { window.localStorage.setItem(STORAGE_KEY, JSON.stringify(value)); } catch (e) { /* 存储不可用时忽略 */ }
  }

  function clearSession() {
    try { window.localStorage.removeItem(STORAGE_KEY); } catch (e) { /* 忽略 */ }
  }

  function buildSession(body) {
    if (!body || !body.access_token) return null;
    var user = body.user || {};
    return {
      access_token: body.access_token,
      refresh_token: body.refresh_token || '',
      expires_at: Date.now() + (Number(body.expires_in) || 3600) * 1000,
      user: { id: user.id || '', email: user.email || '' }
    };
  }

  function mapError(body) {
    var text = '';
    if (body && typeof body === 'object') {
      text = [body.error, body.error_code, body.msg, body.message, body.error_description]
        .filter(Boolean).join(' ').toLowerCase();
    }
    if (/invalid_grant|invalid login credentials/.test(text)) return 'invalid_credentials';
    if (/user_already_exists|email_exists/.test(text)) return 'email_exists';
    if (/weak_password/.test(text)) return 'weak_password';
    if (/email_not_confirmed/.test(text)) return 'email_not_confirmed';
    if (/over_email_send_rate_limit|over_request_rate_limit|rate_limit/.test(text)) return 'rate_limited';
    return 'unknown_error';
  }

  function request(path, options) {
    options = options || {};
    if (!config.url || !config.anonKey) {
      return Promise.resolve({ ok: false, status: 0, body: { error: 'not_configured' } });
    }
    var controller = null;
    var timer = null;
    var headers = { apikey: config.anonKey };
    if (options.body !== undefined) headers['Content-Type'] = 'application/json';
    if (options.token) headers.Authorization = 'Bearer ' + options.token;
    if (window.AbortController) {
      controller = new AbortController();
      timer = setTimeout(function () { controller.abort(); }, TIMEOUT_MS);
    }
    var init = {
      method: options.method || 'GET',
      headers: headers,
      signal: controller ? controller.signal : undefined
    };
    if (options.body !== undefined) init.body = JSON.stringify(options.body);
    return fetch(config.url + path, init).then(function (res) {
      return res.text().then(function (text) {
        var body = null;
        if (text) { try { body = JSON.parse(text); } catch (e) { body = { message: text }; } }
        return { ok: res.ok, status: res.status, body: body || {} };
      });
    }).catch(function () {
      return { ok: false, status: 0, body: { error: 'network_error' } };
    }).then(function (result) {
      if (timer) clearTimeout(timer);
      return result;
    });
  }

  function signUp(email, password) {
    return request('/auth/v1/signup', { method: 'POST', body: { email: email, password: password } })
      .then(function (res) {
        if (res.status === 0) return { ok: false, code: 'network_error' };
        var s = buildSession(res.body);
        if (res.ok && s) { saveSession(s); return { ok: true, session: s }; }
        if (res.ok && !s) return { ok: false, code: 'email_confirmation_required' };
        return { ok: false, code: mapError(res.body) };
      });
  }

  function signIn(email, password) {
    return request('/auth/v1/token?grant_type=password', { method: 'POST', body: { email: email, password: password } })
      .then(function (res) {
        if (res.status === 0) return { ok: false, code: 'network_error' };
        var s = buildSession(res.body);
        if (res.ok && s) { saveSession(s); return { ok: true, session: s }; }
        return { ok: false, code: mapError(res.body) };
      });
  }

  function signOut() {
    var s = session();
    clearSession();
    if (!s || !s.access_token) return Promise.resolve(true);
    return request('/auth/v1/logout', { method: 'POST', token: s.access_token })
      .then(function () { return true; }, function () { return true; });
  }

  function authHeader() {
    var s = session();
    var header = { apikey: config.anonKey };
    if (s && s.access_token) header.Authorization = 'Bearer ' + s.access_token;
    return header;
  }

  function getUser() {
    var s = session();
    if (!s || !s.access_token) return Promise.resolve(null);
    return request('/auth/v1/user', { token: s.access_token }).then(function (res) {
      return res.ok && res.body && res.body.id ? res.body : null;
    });
  }

  var refreshPromise = null;

  function doRefresh(current) {
    return request('/auth/v1/token?grant_type=refresh_token', {
      method: 'POST', body: { refresh_token: current.refresh_token }
    }).then(function (res) {
      var s = buildSession(res.body);
      if (res.ok && s) { saveSession(s); return s; }
      clearSession();
      return null;
    });
  }

  function refreshIfNeeded() {
    var s = session();
    if (!s) return Promise.resolve(null);
    if (s.expires_at && (s.expires_at - Date.now()) > 60000) return Promise.resolve(s);
    return forceRefresh();
  }

  function forceRefresh() {
    var current = peekSession();
    if (!current || !current.refresh_token) return Promise.resolve(null);
    if (refreshPromise) return refreshPromise;
    refreshPromise = doRefresh(current).then(function (next) {
      refreshPromise = null;
      return next;
    }, function () {
      refreshPromise = null;
      clearSession();
      return null;
    });
    return refreshPromise;
  }

  function currentFileName() {
    return (window.location.pathname.split('/').pop() || 'workbench-demo.html');
  }

  function safeReturn() {
    var match = /[?&]return=([^&]+)/.exec(window.location.search || '');
    var value = '';
    if (match) { try { value = decodeURIComponent(match[1]); } catch (e) { value = ''; } }
    if (/^[A-Za-z0-9._-]+\.html(\?[^#]*)?$/.test(value) && value !== 'login.html') return value;
    return '';
  }

  function mountAccount() {
    var target = document.querySelector('.top-actions') || document.querySelector('.top-right');
    if (!target) return;
    var avatar = target.querySelector('.avatar');
    Array.prototype.forEach.call(target.querySelectorAll('[data-account]'), function (node) {
      node.parentNode.removeChild(node);
    });

    var s = session();
    if (!s) {
      var link = document.createElement('a');
      link.setAttribute('data-account', '');
      link.className = 'account-link';
      link.href = 'login.html?return=' + encodeURIComponent(currentFileName());
      link.textContent = '登录';
      if (avatar) target.insertBefore(link, avatar); else target.appendChild(link);
      return;
    }

    var email = (s.user && s.user.email) || '';
    var initial = (email.charAt(0) || '?').toUpperCase();

    var badge = document.createElement('span');
    badge.setAttribute('data-account', '');
    badge.className = 'account-email';
    badge.title = email;
    badge.textContent = initial;

    var logout = document.createElement('button');
    logout.setAttribute('data-account', '');
    logout.id = 'logoutBtn';
    logout.className = 'account-link';
    logout.textContent = '退出';
    logout.addEventListener('click', function () {
      signOut().then(function () { window.location.href = 'login.html'; });
    });

    if (avatar) {
      avatar.textContent = initial;
      target.insertBefore(badge, avatar);
      target.insertBefore(logout, avatar);
    } else {
      target.appendChild(badge);
      target.appendChild(logout);
    }
  }

  window.WB_AUTH = {
    config: config,
    configError: configError,
    storageKey: STORAGE_KEY,
    session: session,
    signUp: signUp,
    signIn: signIn,
    signOut: signOut,
    authHeader: authHeader,
    getUser: getUser,
    refreshIfNeeded: refreshIfNeeded,
    forceRefresh: forceRefresh,
    safeReturn: safeReturn,
    mountAccount: mountAccount
  };
})();
