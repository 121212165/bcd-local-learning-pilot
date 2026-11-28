try{const t=localStorage.getItem('learning-demo-theme');document.documentElement.dataset.theme=['sage','blue','rose'].includes(t)?t:'sage'}catch(error){document.documentElement.dataset.theme='sage'}

(() => {
  'use strict';

  const $ = (id) => document.getElementById(id);
  const toast = $('toast');
  let toastTimer;

  function notify(text) {
    toast.textContent = text;
    toast.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toast.classList.remove('show'), 2400);
  }

  function lsGet(key, fallback) {
    try {
      const raw = localStorage.getItem(key);
      return raw === null ? fallback : raw;
    } catch (error) {
      return fallback;
    }
  }
  function lsSet(key, value) {
    try {
      localStorage.setItem(key, value);
      return true;
    } catch (error) {
      return false;
    }
  }

  /* ---------- 审核状态：与版本管理页共用 lwb:reviewed:v1 ---------- */
  function reviewedMap() {
    try {
      const map = JSON.parse(lsGet('lwb:reviewed:v1', '{}'));
      return map && typeof map === 'object' ? map : {};
    } catch (error) {
      return {};
    }
  }
  let reviewed = reviewedMap();
  function isReviewed(id) { return Boolean(reviewed[id]); }
  function markReviewed(id) {
    reviewed[id] = true;
    lsSet('lwb:reviewed:v1', JSON.stringify(reviewed));
  }

  /* ---------- 版本数据（新版本持久化到本机） ---------- */
  const EXTRA_KEY = 'lwb-assistant-versions:v1';
  const versionData = {
    3: { id: 3, title: '药物代谢', meta: '版本 v3　·　今天 14:36　·　输入快照 v1', first: '口服药物经胃肠道吸收后，在进入体循环前先经肠壁和肝脏代谢，导致进入体循环的原形药量减少。', status: '待审核' },
    2: { id: 2, title: '药物代谢 · 首过效应补充', meta: '版本 v2　·　今天 14:34　·　输入快照 v1', first: '口服药物在进入体循环前经肠壁和肝脏代谢。首过效应强弱与药物、剂量及肝血流等因素有关。', status: '草稿' },
    1: { id: 1, title: '药物代谢 · 初始整理', meta: '版本 v1　·　今天 14:32　·　输入快照 v1', first: '部分口服药物在进入体循环前会发生代谢，使生物利用度降低。', status: '草稿' }
  };
  (function loadExtras() {
    try {
      const rows = JSON.parse(lsGet(EXTRA_KEY, '[]'));
      if (!Array.isArray(rows)) return;
      rows.forEach((row) => {
        if (row && Number.isFinite(Number(row.id)) && Number(row.id) > 3) {
          const id = Number(row.id);
          versionData[id] = {
            id,
            title: String(row.title || '药物代谢 · 新版本'),
            meta: String(row.meta || '版本 v' + id + '　·　本机保存'),
            first: String(row.first || ''),
            status: '待审核'
          };
        }
      });
    } catch (error) { /* 忽略损坏的本机记录 */ }
  })();
  function persistExtras() {
    const rows = Object.keys(versionData).map(Number).filter((id) => id > 3).sort((a, b) => a - b)
      .map((id) => ({ id, title: versionData[id].title, meta: versionData[id].meta, first: versionData[id].first }));
    lsSet(EXTRA_KEY, JSON.stringify(rows));
  }
  function maxId() {
    return Math.max.apply(null, Object.keys(versionData).map(Number));
  }
  function sortedIds() {
    return Object.keys(versionData).map(Number).sort((a, b) => b - a);
  }

  let currentVersion = sortedIds()[0];

  function statusOf(version) {
    if (isReviewed(version.id)) return '已审核';
    return version.status || '待审核';
  }

  const versionListEl = document.querySelector('.version-list');
  const diffBox = $('diffBox');
  const preview = $('preview');

  function renderVersionList() {
    if (!versionListEl) return;
    versionListEl.replaceChildren();
    sortedIds().forEach((id) => {
      const version = versionData[id];
      const btn = document.createElement('button');
      btn.className = 'version' + (id === currentVersion ? ' active' : '');
      btn.dataset.version = String(id);
      const left = document.createElement('span');
      const title = document.createElement('b');
      title.textContent = 'v' + id + (id === currentVersion ? ' · 当前' : ' · ' + version.title);
      const br = document.createElement('br');
      const small = document.createElement('small');
      small.textContent = statusOf(version) + ' · ' + (id === currentVersion ? '正在查看' : '点击查看');
      left.append(title, br, small);
      const dot = document.createElement('span');
      dot.textContent = id === currentVersion ? '●' : '○';
      btn.append(left, dot);
      btn.addEventListener('click', () => selectVersion(id));
      versionListEl.append(btn);
    });
  }

  function sentences(text) {
    return String(text || '').split('。').map((s) => s.trim()).filter(Boolean);
  }
  function renderDiff() {
    if (!diffBox) return;
    const ids = sortedIds();
    const index = ids.indexOf(currentVersion);
    const previousId = index > -1 ? ids[index + 1] : null;
    diffBox.replaceChildren();
    const head = document.createElement('b');
    if (previousId === null) {
      head.textContent = '差异对比';
      diffBox.append(head);
      const empty = document.createElement('p');
      empty.className = 'muted small';
      empty.textContent = '没有更早版本可对比：v' + currentVersion + ' 是最早的版本。';
      diffBox.append(empty);
      return;
    }
    head.textContent = 'v' + previousId + ' → v' + currentVersion + ' 差异（按句子比对）';
    diffBox.append(head);
    const cur = sentences(versionData[currentVersion].first);
    const old = sentences(versionData[previousId].first);
    const added = cur.filter((s) => old.indexOf(s) === -1);
    const removed = old.filter((s) => cur.indexOf(s) === -1);
    if (!added.length && !removed.length) {
      const same = document.createElement('p');
      same.className = 'muted small';
      same.textContent = '两版正文一致，没有句子级差异。';
      diffBox.append(same);
      return;
    }
    added.forEach((text) => {
      const line = document.createElement('span');
      line.className = 'plus';
      line.textContent = '＋ ' + text + '。';
      diffBox.append(line); diffBox.append(document.createElement('br'));
    });
    removed.forEach((text) => {
      const line = document.createElement('span');
      line.className = 'minus';
      line.textContent = '− ' + text + '。';
      diffBox.append(line); diffBox.append(document.createElement('br'));
    });
  }

  function renderStatus() {
    const version = versionData[currentVersion];
    const status = statusOf(version);
    $('reviewStatus').textContent = status;
    const btn = $('reviewBtn');
    btn.disabled = status === '已审核';
    btn.textContent = status === '已审核' ? '已审核' : '标记为已审核';
  }

  function selectVersion(id) {
    if (!versionData[id]) return;
    currentVersion = Number(id);
    const data = versionData[currentVersion];
    $('previewTitle').textContent = data.title;
    $('previewMeta').textContent = data.meta;
    $('firstPass').textContent = data.first;
    document.querySelectorAll('[data-version]').forEach((item) => {
      item.classList.toggle('active', Number(item.dataset.version) === currentVersion);
    });
    document.querySelectorAll('.tab').forEach((tab) => {
      const on = tab.dataset.tab === 'preview';
      tab.classList.toggle('active', on);
      tab.setAttribute('aria-selected', String(on));
    });
    if (preview) preview.style.display = '';
    if (diffBox) diffBox.classList.remove('open');
    hideRequest();
    api.pending = null;
    $('confirmBar').hidden = true;
    renderVersionList();
    renderStatus();
    renderDiff();
  }

  /* ---------- 对话 ---------- */
  const chat = $('chat');
  function appendUser(text) {
    const message = document.createElement('div');
    message.className = 'message user';
    const label = document.createElement('label');
    label.textContent = '你 · 刚刚';
    message.append(label, document.createTextNode(text));
    chat.append(message);
    chat.scrollTop = chat.scrollHeight;
  }
  function appendAssistant(labelText, bodyText, citeText) {
    const message = document.createElement('div');
    message.className = 'message assistant';
    const label = document.createElement('label');
    label.textContent = labelText;
    const body = document.createElement('div');
    body.textContent = bodyText;
    message.append(label, body);
    if (citeText) {
      const cite = document.createElement('span');
      cite.className = 'cite';
      cite.textContent = citeText;
      message.append(cite);
    }
    chat.append(message);
    chat.scrollTop = chat.scrollHeight;
  }

  /* ---------- BYOK ---------- */
  const BYOK_STORAGE = 'lwb-byok-key';
  const BYOK_BASE_URL = 'https://api.deepseek.com';
  const BYOK_MODEL = 'deepseek-flash';
  const BYOK_PATH = '/chat/completions';
  const BYOK_SYSTEM = '你是学习内容整理助手。只输出一个 JSON 对象，形如 {"html":"...","suggestion":"..."}，不要输出 JSON 之外的内容。';

  const providerSelect = $('providerSelect');
  const providerMode = $('providerMode');
  const confirmBar = $('confirmBar');
  const pipelineStatus = $('pipelineStatus');
  const connBadge = $('connBadge');
  const composeNote = $('composeNote');
  const byokKeyInput = $('byokKey');
  const byokBaseUrlInput = $('byokBaseUrl');
  const byokModelInput = $('byokModel');
  const byokEndpointRow = $('byokEndpointRow');
  const byokEndpointNote = $('byokEndpointNote');
  const api = { online: false, csrf: null, providers: [], pending: null, busy: false };

  function storedByokKey() { return lsGet(BYOK_STORAGE, '') || ''; }
  function currentByokKey() {
    const typed = byokKeyInput && byokKeyInput.value ? byokKeyInput.value : '';
    return (typed || storedByokKey()).trim();
  }
  function focusByok() {
    if (byokKeyInput) byokKeyInput.focus();
    notify('请先填写「我的 API Key」并保存到本机');
  }
  function customEndpointActive() {
    const id = providerSelect.value;
    return Boolean(id) && id !== 'synthetic' && id !== 'deepseek';
  }
  function currentBaseUrl() {
    return customEndpointActive() ? (byokBaseUrlInput.value || '').trim() : BYOK_BASE_URL;
  }
  function currentModel() {
    return customEndpointActive() ? (byokModelInput.value || '').trim() : BYOK_MODEL;
  }
  function joinEndpoint(base) {
    let url = String(base || '').trim().replace(/\/+$/, '');
    if (!url.endsWith(BYOK_PATH)) url += BYOK_PATH;
    return url;
  }
  function toggleEndpointInputs() {
    const active = customEndpointActive();
    if (byokEndpointRow) byokEndpointRow.hidden = !active;
    if (byokEndpointNote) byokEndpointNote.hidden = !active;
  }
  function setPipelineStatus(text) {
    pipelineStatus.textContent = text || '';
    pipelineStatus.hidden = !text;
  }
  function showRequest(value) {
    const pre = $('requestJson');
    document.querySelectorAll('#preview > :not(#requestJson)').forEach((el) => { el.style.display = 'none'; });
    pre.hidden = false;
    pre.textContent = JSON.stringify(value, null, 2);
  }
  function hideRequest() {
    const pre = $('requestJson');
    if (!pre) return;
    pre.hidden = true;
    pre.textContent = '';
    document.querySelectorAll('#preview > :not(#requestJson)').forEach((el) => { el.style.display = ''; });
  }
  function renderProviderMode() {
    const id = providerSelect.value;
    if (!id || id === 'synthetic') {
      providerMode.textContent = '仅本地合成';
      providerMode.classList.remove('live');
      return;
    }
    const item = api.providers.find((provider) => provider.id === id);
    if (id === 'deepseek') {
      const key = currentByokKey();
      providerMode.textContent = (key ? 'BYOK 直连 · ' : (api.online ? '服务端调用 · ' : 'BYOK 直连 · ')) + 'DeepSeek';
      providerMode.classList.add('live');
      return;
    }
    if (item && item.callable) {
      providerMode.textContent = '将真实调用 · ' + item.name;
      providerMode.classList.add('live');
      return;
    }
    providerMode.textContent = '自定义直连 · 未验证 · ' + (item ? item.name : '该供应商');
    providerMode.classList.add('live');
  }
  function goOffline() {
    api.online = false;
    api.csrf = null;
    connBadge.textContent = '离线演示模式 · 未连接服务端';
    connBadge.classList.add('conn-offline');
    composeNote.textContent = '离线演示：消息不自动外发；可填自带 Key 直连所选供应商（需人工确认）';
    renderProviderMode();
    setPipelineStatus('');
  }
  async function loadProviders() {
    const response = await fetch('/api/providers', { headers: { Accept: 'application/json' }, credentials: 'same-origin' });
    if (!response.ok) throw new Error('providers_unavailable');
    const data = await response.json();
    const list = Array.isArray(data && data.providers) ? data.providers : [];
    api.providers = list;
    Array.from(providerSelect.options).forEach((option) => {
      if (option.dataset.keep !== '1') option.remove();
    });
    list.forEach((item) => {
      if (!item || typeof item.id !== 'string') return;
      const option = document.createElement('option');
      option.value = item.id;
      option.textContent = item.callable ? item.name + ' · 已验证' : item.name + ' · 未验证';
      providerSelect.append(option);
    });
  }
  function postJson(path, body) {
    return fetch(path, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json', 'X-CSRF-Token': api.csrf || '' },
      body: JSON.stringify(body)
    });
  }
  function renderResult(node, provider) {
    const aiRun = node && node.aiRun;
    appendAssistant(
      '学习助手 · ' + (provider === 'synthetic' ? '合成候选' : '真实调用结果') + ' · 需人工复核',
      aiRun ? '运行状态：' + (aiRun.status || 'unknown') + (aiRun.errorCode ? ' · errorCode：' + aiRun.errorCode : '') + '　｜　runId：' + (aiRun.runId || '-')
        : '候选已写入本地服务 · 状态：' + ((node && node.status) || 'unknown') + '　｜　节点：' + ((node && node.id) || '-'),
      '本条结果为候选内容，需人工复核后才能进入正式内容。'
    );
  }
  function renderByokResult(content) {
    let text = String(content == null ? '' : content);
    try {
      const parsed = JSON.parse(text);
      if (parsed && typeof parsed === 'object') {
        text = [parsed.suggestion, parsed.html].filter((item) => typeof item === 'string' && item).join('\n\n') || text;
      }
    } catch (error) { /* 非 JSON 时直接展示原文 */ }
    appendAssistant('学习助手 · BYOK 直连结果 · 需人工复核', text || '（供应商返回空内容）',
      '本结果由浏览器直连供应商获得，未经服务端校验，需人工复核后才能进入正式内容。');
  }

  async function generatePreview(instruction) {
    if (api.busy) return;
    const provider = providerSelect.value || 'synthetic';
    const item = api.providers.find((entry) => entry.id === provider);
    if (provider !== 'synthetic' && provider !== 'deepseek' && (!item || !item.callable)) {
      notify('该供应商当前不可调用，已阻止请求');
      return;
    }
    api.busy = true;
    setPipelineStatus('正在生成发送预览…');
    try {
      const response = await postJson('/api/preview', { instruction, provider, template_version: 'learning-html-v1' });
      const data = await response.json().catch(() => ({}));
      if (!response.ok || !data.session || !data.approval) throw new Error(data.error || ('http_' + response.status));
      api.pending = { session: data.session, approval: data.approval, provider: data.provider || provider };
      showRequest(data.request);
      confirmBar.hidden = false;
      setPipelineStatus(provider === 'synthetic' ? '已生成预览 · 确认后写入本地合成候选'
        : '已生成预览 · 确认后将对 ' + ((item && item.name) || provider) + ' 发起一次真实调用');
      notify('已生成发送预览，尚未调用任何服务');
    } catch (error) {
      api.pending = null;
      confirmBar.hidden = true;
      hideRequest();
      const code = error && error.message ? error.message : 'preview_failed';
      setPipelineStatus('预览失败：' + code);
      notify('预览失败：' + code);
    } finally {
      api.busy = false;
    }
  }

  async function confirmSend() {
    if (api.busy || !api.pending) return;
    const pending = api.pending;
    if (pending.mode === 'byok') { await confirmByok(pending); return; }
    api.busy = true;
    setPipelineStatus('正在发送确认请求…');
    try {
      const response = await postJson('/api/confirm', { session: pending.session, approval: pending.approval });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.error || ('http_' + response.status));
      renderResult(data, pending.provider);
      api.pending = null;
      confirmBar.hidden = true;
      hideRequest();
      setPipelineStatus('调用完成 · 结果需人工复核');
    } catch (error) {
      const code = error && error.message ? error.message : 'confirm_failed';
      setPipelineStatus('发送失败：' + code);
      notify('发送失败：' + code);
    } finally {
      api.busy = false;
    }
  }

  function collectByok(instruction) {
    const key = currentByokKey();
    if (!key) { focusByok(); return null; }
    if (customEndpointActive() && !currentBaseUrl()) {
      notify('请填写供应商接口地址');
      byokBaseUrlInput.focus();
      return null;
    }
    if (customEndpointActive() && !currentModel()) {
      notify('请填写供应商模型名');
      byokModelInput.focus();
      return null;
    }
    return {
      mode: 'byok',
      url: joinEndpoint(currentBaseUrl()),
      body: {
        model: currentModel(),
        messages: [{ role: 'system', content: BYOK_SYSTEM }, { role: 'user', content: instruction || '整理学习知识点' }],
        temperature: 0,
        response_format: { type: 'json_object' }
      }
    };
  }
  function byokPreview(instruction) {
    const pending = collectByok(instruction);
    if (!pending) return;
    api.pending = pending;
    showRequest({ method: 'POST', url: pending.url, headers: { 'Content-Type': 'application/json', Authorization: '***' }, body: pending.body });
    confirmBar.hidden = false;
    setPipelineStatus('已生成 BYOK 预览 · 确认后由本机浏览器直连 ' + pending.url + '，Key 不经过本服务');
    notify('已生成预览，尚未发送任何请求');
  }
  async function confirmByok(pending) {
    const key = currentByokKey();
    if (!key) { focusByok(); return; }
    api.busy = true;
    setPipelineStatus('正在直连 ' + pending.url + '…');
    try {
      const response = await fetch(pending.url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + key },
        body: JSON.stringify(pending.body)
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        const err = data && data.error;
        const detail = err && err.message ? (typeof err.message === 'string' ? err.message : JSON.stringify(err.message))
          : (typeof err === 'string' ? err : 'unknown_error');
        setPipelineStatus('直连失败：HTTP ' + response.status + ' · ' + detail + '（未自动重试）');
        notify('直连失败：HTTP ' + response.status);
        return;
      }
      const message = data && data.choices && data.choices[0] ? data.choices[0].message : null;
      renderByokResult(message ? message.content : '');
      api.pending = null;
      confirmBar.hidden = true;
      hideRequest();
      setPipelineStatus('直连完成 · 结果需人工复核');
      notify('已收到供应商返回，请人工复核');
    } catch (error) {
      setPipelineStatus('直连失败：' + (error && error.message ? error.message : 'network_error') + '（未自动重试）');
      notify('直连失败，请检查网络或 Key');
    } finally {
      api.busy = false;
    }
  }

  /* ---------- 离线本地版本 ---------- */
  function localPreview(instruction) {
    const base = versionData[currentVersion] || versionData[3];
    const nextId = maxId() + 1;
    const title = '药物代谢 · ' + instruction.slice(0, 16);
    versionData[nextId] = {
      id: nextId,
      title,
      meta: '版本 v' + nextId + '　·　刚刚　·　输入快照 v1',
      first: base.first + ' 修改要求：' + instruction,
      status: '待审核'
    };
    persistExtras();
    appendAssistant('学习助手 · 本地版本 v' + nextId + ' · 待人工审核',
      '已按你的修改要求生成新的本地候选版本。内容为页面内合成示例，请对照课程材料核实。',
      '来源范围：药理学讲义 · 第 3 章 · 本机合成，未调用外部模型');
    selectVersion(nextId);
    notify('已创建 v' + nextId + '，新版本已保存在本机');
  }

  /* ---------- 事件绑定 ---------- */
  providerSelect.addEventListener('change', () => {
    api.pending = null;
    confirmBar.hidden = true;
    hideRequest();
    toggleEndpointInputs();
    renderProviderMode();
  });

  $('byokSave').addEventListener('click', () => {
    const value = (byokKeyInput.value || '').trim();
    if (!value) { focusByok(); return; }
    if (lsSet(BYOK_STORAGE, value)) {
      byokKeyInput.value = value;
      renderProviderMode();
      notify('API Key 已保存到本机浏览器，未发送到服务器');
    } else {
      notify('保存失败：浏览器禁用了本地存储');
    }
  });
  $('byokClear').addEventListener('click', () => {
    try { localStorage.removeItem(BYOK_STORAGE); } catch (error) { /* 忽略 */ }
    byokKeyInput.value = '';
    renderProviderMode();
    notify('已从本机清除 API Key');
  });

  $('confirmBtn').addEventListener('click', confirmSend);
  $('cancelBtn').addEventListener('click', () => {
    api.pending = null;
    confirmBar.hidden = true;
    hideRequest();
    setPipelineStatus('已取消 · 未发送任何调用');
    notify('已取消，未发送任何调用');
  });

  $('reviewBtn').addEventListener('click', () => {
    if (isReviewed(currentVersion)) return;
    markReviewed(currentVersion);
    renderStatus();
    renderVersionList();
    notify('已将 v' + currentVersion + ' 标记为已审核，版本管理页同步');
  });

  $('copyBtn').addEventListener('click', () => {
    const text = [$('previewTitle').textContent, $('previewMeta').textContent, $('firstPass').textContent].join('\n');
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(() => notify('已复制 v' + currentVersion + ' 的预览文本'))
        .catch(() => notify('复制失败：浏览器未授予剪贴板权限'));
    } else {
      notify('复制不可用：当前环境不支持剪贴板 API');
    }
  });

  $('newTask').addEventListener('click', () => {
    $('prompt').value = '';
    $('taskSelect').value = '整理学习知识点';
    const note = document.querySelector('.system-note');
    chat.querySelectorAll('.message').forEach((node) => node.remove());
    if (note) note.textContent = '新任务 · 使用课程讲义的合成片段，不包含个人信息。离线模式不连接模型服务。';
    selectVersion(maxId());
    $('prompt').focus();
    notify('已新建整理任务，输入你的要求');
  });

  document.querySelector('.tabs').addEventListener('click', (event) => {
    const tab = event.target.closest('[data-tab]');
    if (!tab) return;
    document.querySelectorAll('.tab').forEach((item) => {
      const on = item === tab;
      item.classList.toggle('active', on);
      item.setAttribute('aria-selected', String(on));
    });
    const showDiff = tab.dataset.tab === 'diff';
    if (diffBox) diffBox.classList.toggle('open', showDiff);
    if (preview) preview.style.display = showDiff ? 'none' : '';
    renderDiff();
    notify(showDiff ? '差异按句子级文本比对生成' : '已切回版本预览');
  });

  (async function initBackend() {
    try {
      const response = await fetch('/api/session', { headers: { Accept: 'application/json' }, credentials: 'same-origin' });
      if (!response.ok) throw new Error('session_unavailable');
      const data = await response.json();
      if (!data || typeof data.csrf !== 'string' || !data.csrf) throw new Error('csrf_missing');
      api.csrf = data.csrf;
      api.online = true;
      connBadge.textContent = '已连接本地服务';
      connBadge.classList.remove('conn-offline');
      composeNote.textContent = '两步确认：生成预览不会发送，确认后才调用一次';
      try { await loadProviders(); } catch (error) { /* 目录失败不影响合成模式 */ }
      toggleEndpointInputs();
      renderProviderMode();
    } catch (error) {
      goOffline();
    }
  })();

  byokKeyInput.value = storedByokKey();

  $('composer').addEventListener('submit', (event) => {
    event.preventDefault();
    const field = $('prompt');
    const value = field.value.trim();
    const task = $('taskSelect') ? $('taskSelect').value : '整理学习知识点';
    const provider = providerSelect.value || 'synthetic';
    const instruction = value ? task + '：' + value : task;

    if (provider === 'synthetic' && !value) {
      notify('先输入你希望补充或修改的内容');
      field.focus();
      return;
    }
    appendUser(value || task);

    const key = currentByokKey();
    if (provider === 'deepseek' && key) { byokPreview(instruction); return; }
    if (api.online && (provider === 'synthetic' || provider === 'deepseek')) { generatePreview(instruction); return; }
    if (provider !== 'synthetic') { byokPreview(instruction); return; }
    localPreview(value || task);
    field.value = '';
  });

  const themeSelect = $('themeSelect');
  const storedTheme = lsGet('learning-demo-theme', 'sage');
  const savedTheme = ['sage', 'blue', 'rose'].includes(storedTheme) ? storedTheme : 'sage';
  document.documentElement.dataset.theme = savedTheme;
  themeSelect.value = savedTheme;
  themeSelect.addEventListener('change', () => {
    document.documentElement.dataset.theme = themeSelect.value;
    lsSet('learning-demo-theme', themeSelect.value);
  });

  const panel = $('versionPanel');
  const shell = document.querySelector('.shell');
  $('versionsTab').addEventListener('click', () => {
    panel.classList.add('mobile-show');
    shell.classList.add('versions-mode');
    $('versionsTab').classList.add('active');
    $('chatTab').classList.remove('active');
  });
  $('chatTab').addEventListener('click', () => {
    panel.classList.remove('mobile-show');
    shell.classList.remove('versions-mode');
    $('chatTab').classList.add('active');
    $('versionsTab').classList.remove('active');
  });

  selectVersion(currentVersion);
})();
