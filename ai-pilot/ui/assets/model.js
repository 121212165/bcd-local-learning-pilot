(function () {
  'use strict';
  var config = window.WB_SUPABASE_CONFIG || {};
  function errorMessage(code) {
    return ({
      not_signed_in: '请先登录后管理云端密钥或调用模型',
      not_configured: '云端服务尚未配置',
      invalid_request: '请求参数无效',
      unauthorized: '登录已失效，请重新登录',
      rate_limited: '调用次数已达上限，请稍后再试',
      provider_unavailable: '模型服务暂不可用',
      network_error: '网络连接失败，请稍后重试',
      AUTH_REQUIRED: '请先登录后管理云端密钥或调用模型',
      AUTH_INVALID: '登录已失效，请重新登录',
      INVALID_PROVIDER: '不支持的模型供应商',
      INVALID_KEY: 'API Key 格式无效',
      KEY_NOT_FOUND: '该供应商尚未保存云端密钥',
      RATE_LIMITED: '调用次数已达上限，请稍后再试',
      RATE_LIMIT_UNAVAILABLE: '配额服务暂不可用，请稍后再试',
      PROVIDER_ERROR: '模型供应商暂时无法响应',
      PROVIDER_TIMEOUT: '供应商响应超时，请稍后重试',
      PROXY_FAILED: '模型代理调用失败，请稍后重试',
      PROXY_UNAVAILABLE: '模型代理暂不可用，请稍后重试',
      INVALID_MESSAGES: '对话内容无效',
      INVALID_MAX_TOKENS: '输出长度参数无效',
      INVALID_TEMPERATURE: '温度参数无效',
      INVALID_RESPONSE_FORMAT: '输出格式参数无效',
      INVALID_ENDPOINT: '供应商接口地址无效',
      BODY_TOO_LARGE: '请求内容过长',
      SERVER_CONFIG_ERROR: '云端服务尚未配置',
      DATABASE_ERROR: '云端服务暂时不可用',
      REQUEST_FAILED: '云端请求失败，请稍后重试',
      ORIGIN_FORBIDDEN: '请求来源不受支持',
      METHOD_NOT_ALLOWED: '不支持的请求方式'
    })[code] || '云端请求失败，请稍后重试';
  }
  var functionsBase = String(config.url || '').replace(/\/+$/, '') + '/functions/v1/';
  var vaultEndpoint = functionsBase + 'byok-vault';
  var proxyEndpoint = functionsBase + 'model-proxy';
  function refreshToken() {
    if (!window.WB_AUTH || typeof window.WB_AUTH.forceRefresh !== 'function') return Promise.resolve(null);
    return window.WB_AUTH.forceRefresh();
  }
  function request(endpoint, method, body, retried) {
    var session = window.WB_AUTH && window.WB_AUTH.session && window.WB_AUTH.session();
    if (!config.url || !config.anonKey) return Promise.reject(new Error(errorMessage('not_configured')));
    if (!session || !session.access_token) {
      if (!retried && window.WB_AUTH && window.WB_AUTH.forceRefresh) {
        return refreshToken().then(function (fresh) { return fresh ? request(endpoint, method, body, true) : Promise.reject(new Error(errorMessage('not_signed_in'))); });
      }
      return Promise.reject(new Error(errorMessage('not_signed_in')));
    }
    var headers = { apikey: config.anonKey, Authorization: 'Bearer ' + session.access_token, Accept: 'application/json' };
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    return fetch(endpoint, { method: method, headers: headers, body: body === undefined ? undefined : JSON.stringify(body) })
      .then(function (response) {
        if (response.status === 401 && !retried) {
          return refreshToken().then(function (fresh) {
            if (!fresh) throw new Error(errorMessage('AUTH_INVALID'));
            return request(endpoint, method, body, true);
          });
        }
        return response.json().catch(function () { return {}; }).then(function (data) {
          if (!response.ok) {
            var code = data && (data.code || data.error);
            var message = errorMessage(code);
            if (data && data.detail) message += '：' + String(data.detail).slice(0, 180);
            else if (data && data.upstream_status) message += '（HTTP ' + data.upstream_status + '）';
            throw new Error(message);
          }
          return data;
        });
      })
      .catch(function (error) { if (error && error.message !== 'Failed to fetch' && error.message !== 'NetworkError when attempting to fetch resource.') throw error; throw new Error(errorMessage('network_error')); });
  }
  window.WB_MODEL = {
    saveKey: function (provider, apiKey, baseUrl) {
      var payload = { provider: provider, api_key: apiKey };
      if (baseUrl) payload.base_url = baseUrl;
      return request(vaultEndpoint, 'POST', payload);
    },
    listKeys: function () { return request(vaultEndpoint, 'GET'); },
    deleteKey: function (provider) { return request(vaultEndpoint + '?provider=' + encodeURIComponent(provider), 'DELETE'); },
    chat: function (params) { return request(proxyEndpoint, 'POST', params); }
  };
})();
