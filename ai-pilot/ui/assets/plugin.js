/* TRAE 插件令牌管理（无第三方依赖）
 * 明文令牌仅出现在本次 DOM 中，不写入本地存储、URL 或日志。
 */
(function () {
  'use strict';

  var config = window.WB_SUPABASE_CONFIG || {};
  var base = String(config.url || '').replace(/\/+$/, '');
  var authEndpoint = base + '/functions/v1/plugin-auth';
  var usageEndpoint = base + '/rest/v1/rpc/model_call_usage';
  var refreshPromise = null;

  function $(id) { return document.getElementById(id); }
  function element(tag, text) { var node = document.createElement(tag); node.textContent = text; return node; }
  function session() { return window.WB_AUTH && window.WB_AUTH.session ? window.WB_AUTH.session() : null; }
  function signedIn() { var current = session(); return !!(base && config.anonKey && current && current.access_token); }
  function setStatus(message) { var node = $('pluginStatus'); if (node) node.textContent = message; }
  function setUsage(message) { var node = $('pluginUsage'); if (node) node.textContent = message; }

  function request(endpoint, method, body, tokenOverride) {
    if (!base || !config.anonKey) return Promise.reject(new Error('云端服务尚未配置'));
    var bearer = tokenOverride !== undefined ? tokenOverride : (session() && session().access_token);
    if (!bearer) return Promise.reject(new Error('请先登录'));
    var headers = { apikey: config.anonKey, Authorization: 'Bearer ' + bearer, Accept: 'application/json' };
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    return fetch(endpoint, { method: method, headers: headers, body: body === undefined ? undefined : JSON.stringify(body) })
      .then(function (response) {
        return response.json().catch(function () { return {}; }).then(function (data) {
          if (!response.ok) {
            var code = data && (data.error || data.code);
            throw new Error(code || '请求失败（HTTP ' + response.status + '）');
          }
          return data;
        });
      });
  }

  function renderTokens(tokens) {
    var list = $('pluginTokenList');
    if (!list) return;
    list.textContent = '';
    if (!tokens.length) { list.appendChild(element('p', '尚无插件令牌。')); return; }
    tokens.forEach(function (row) {
      var item = document.createElement('div');
      item.className = 'vault-item';
      var revoked = !!row.revoked_at;
      item.appendChild(element('strong', row.name || '未命名令牌'));
      item.appendChild(element('p', '创建：' + (row.created_at || '未知') + ' · 最近使用：' + (row.last_used_at || '未使用') + ' · 状态：' + (revoked ? '已撤销' : '可用')));
      var button = document.createElement('button');
      button.type = 'button';
      button.className = 'btn danger';
      button.textContent = '撤销';
      button.disabled = revoked;
      button.addEventListener('click', function () { revokeToken(row.id); });
      item.appendChild(button);
      list.appendChild(item);
    });
  }

  function showSecret(token) {
    var value = $('pluginTokenValue');
    var secret = $('pluginTokenSecret');
    if (value) value.textContent = token;
    if (secret) secret.hidden = false;
  }

  function listTokens() {
    var list = $('pluginTokenList');
    if (!signedIn()) {
      if (list) list.textContent = '登录后可管理插件令牌。';
      return Promise.resolve([]);
    }
    return request(authEndpoint + '?action=tokens', 'GET').then(function (data) {
      var tokens = data && Array.isArray(data.tokens) ? data.tokens : [];
      renderTokens(tokens);
      return tokens;
    }).catch(function (error) {
      if (list) list.textContent = '令牌加载失败：' + error.message;
      throw error;
    });
  }

  function createToken() {
    if (!signedIn()) { setStatus('请先登录后创建插件令牌'); return Promise.resolve(null); }
    setStatus('正在创建插件令牌…');
    return request(authEndpoint + '?action=ticket', 'POST', {}).then(function (data) {
      var ticket = data && data.ticket;
      if (!ticket) throw new Error('未获取到登录票据');
      return request(authEndpoint + '?action=exchange', 'POST', {}, ticket);
    }).then(function (data) {
      var token = data && data.token;
      if (!token) throw new Error('未获取到插件令牌');
      showSecret(token);
      setStatus('令牌已创建，仅显示一次，请立即复制保存');
      return listTokens().catch(function () { return []; });
    }).catch(function (error) {
      setStatus('创建失败：' + error.message);
      return null;
    });
  }

  function createTicket() {
    if (!signedIn()) { setStatus('请先登录后生成登录票据'); return Promise.resolve(null); }
    setStatus('正在生成登录票据…');
    return request(authEndpoint + '?action=ticket', 'POST', {}).then(function (data) {
      var ticket = data && data.ticket;
      if (!ticket) throw new Error('未获取到登录票据');
      var value = $('pluginTicketValue');
      var secret = $('pluginTicketSecret');
      if (value) value.textContent = ticket;
      if (secret) secret.hidden = false;
      setStatus('登录票据已生成，5 分钟内有效，请粘贴到命令行 login.mjs');
      return ticket;
    }).catch(function (error) {
      setStatus('生成登录票据失败：' + error.message);
      return null;
    });
  }

  function revokeToken(id) {
    if (!signedIn()) { setStatus('请先登录后撤销插件令牌'); return Promise.resolve(); }
    if (!window.confirm('撤销后该令牌将立即失效，确定撤销？')) return Promise.resolve();
    return request(authEndpoint + '?action=tokens&id=' + encodeURIComponent(id), 'DELETE').then(function () {
      setStatus('已撤销该令牌');
      return listTokens().catch(function () { return []; });
    }).catch(function (error) {
      setStatus('撤销失败：' + error.message);
    });
  }

  function getUsage() {
    if (!signedIn()) { setUsage('登录后可查看本月用量'); return Promise.resolve(null); }
    return request(usageEndpoint, 'POST', {}).then(function (data) {
      var row = Array.isArray(data) ? data[0] : data;
      var plan = (row && row.plan) || 'free';
      var quota = Number(row && row.quota);
      var used = Number(row && row.used);
      if (!isFinite(quota)) quota = 0;
      if (!isFinite(used)) used = 0;
      setUsage('套餐 ' + plan + ' · 本月 ' + used + '/' + quota + ' 次');
      return row;
    }).catch(function () {
      setUsage('用量暂不可用');
      return null;
    });
  }

  function refresh() {
    if (!signedIn()) {
      setUsage('登录后可查看本月用量');
      var list = $('pluginTokenList');
      if (list) list.textContent = '登录后可管理插件令牌。';
      return Promise.resolve([]);
    }
    if (refreshPromise) return refreshPromise;
    refreshPromise = Promise.all([listTokens().catch(function () { return []; }), getUsage()]).then(function (results) {
      refreshPromise = null;
      return results;
    });
    return refreshPromise;
  }

  window.WB_PLUGIN = {
    listTokens: listTokens,
    createToken: createToken,
    createTicket: createTicket,
    revokeToken: revokeToken,
    getUsage: getUsage,
    refresh: refresh
  };

  var createButton = $('createPluginToken');
  if (createButton) createButton.addEventListener('click', createToken);
  var ticketButton = $('createPluginTicket');
  if (ticketButton) ticketButton.addEventListener('click', createTicket);
  refresh();
})();
