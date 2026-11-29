(function () {
  var config = window.WB_SUPABASE_CONFIG || {};
  var base = String(config.url || '').replace(/\/$/, '');

  function session() {
    return window.WB_AUTH && window.WB_AUTH.session ? window.WB_AUTH.session() : null;
  }

  function request(path, options, retried) {
    var current = session();
    if (!current || !current.access_token || !base || !config.anonKey) return Promise.reject(new Error('not_authenticated'));
    var headers = Object.assign({
      apikey: config.anonKey,
      Authorization: 'Bearer ' + current.access_token,
      'Content-Type': 'application/json'
    }, options && options.headers || {});
    return new Promise(function (resolve, reject) {
      var controller = window.AbortController ? new AbortController() : null;
      var timedOut = false;
      var timer = setTimeout(function () { timedOut = true; if (controller) controller.abort(); }, 10000);
      var init = Object.assign({}, options || {}, { headers: headers });
      if (controller) init.signal = controller.signal;
      fetch(base + '/rest/v1/' + path, init)
        .then(function (response) {
          clearTimeout(timer);
          if (timedOut) throw new Error('cloud_timeout');
          if (response.status === 401 && !retried && window.WB_AUTH && window.WB_AUTH.refreshIfNeeded) {
            return window.WB_AUTH.refreshIfNeeded().then(function (fresh) {
              if (!fresh) throw new Error('session_refresh_failed');
              return request(path, options, true);
            });
          }
          if (!response.ok) throw new Error('cloud_http_' + response.status);
          if (response.status === 204 || response.headers.get('content-length') === '0') return null;
          return response.json();
        }).then(resolve, function (error) { clearTimeout(timer); reject(error); });
    });
  }

  window.WB_CLOUD = {
    request: request,
    get: function (table, query) { return request(table + (query ? '?' + query : ''), { method: 'GET' }); },
    upsert: function (table, rows) { return request(table, { method: 'POST', headers: { Prefer: 'resolution=merge-duplicates,return=minimal' }, body: JSON.stringify(rows) }); },
    remove: function (table, query) { return request(table + '?' + query, { method: 'DELETE', headers: { Prefer: 'return=minimal' } }); }
  };
})();
