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
    3: { id: 3, version: 'v3', title: '药物代谢', meta: '版本 v3　·　今天 14:36　·　输入快照 v1', first: '口服药物经胃肠道吸收后，在进入体循环前先经肠壁和肝脏代谢，导致进入体循环的原形药量减少。', status: '待审核' },
    2: { id: 2, version: 'v2', title: '药物代谢 · 首过效应补充', meta: '版本 v2　·　今天 14:34　·　输入快照 v1', first: '口服药物在进入体循环前经肠壁和肝脏代谢。首过效应强弱与药物、剂量及肝血流等因素有关。', status: '草稿' },
    1: { id: 1, version: 'v1', title: '药物代谢 · 初始整理', meta: '版本 v1　·　今天 14:32　·　输入快照 v1', first: '部分口服药物在进入体循环前会发生代谢，使生物利用度降低。', status: '草稿' }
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
            version: String(row.version || ''),
            title: String(row.title || '药物代谢 · 新版本'),
            meta: String(row.meta || '版本 v' + id + '　·　本机保存'),
            first: String(row.first || ''),
            body: String(row.body || ''),
            status: '待审核'
          };
        }
      });
    } catch (error) { /* 忽略损坏的本机记录 */ }
  })();
  function persistExtras() {
    const seen = new Set();
    const rows = Object.keys(versionData).map(Number).filter((id) => id > 3).sort((a, b) => b - a)
      .filter((id) => {
        const version = versionData[id].version || '';
        if (!version) return true;
        if (seen.has(version)) return false;
        seen.add(version);
        return true;
      })
      .sort((a, b) => a - b)
      .map((id) => ({ id, version: versionData[id].version || '', title: versionData[id].title, meta: versionData[id].meta, first: versionData[id].first, body: versionData[id].body || '' }));
    lsSet(EXTRA_KEY, JSON.stringify(rows));
  }
  function maxId() {
    return Math.max.apply(null, Object.keys(versionData).map(Number));
  }
  async function refreshVersions() {
    const response = await fetch('/api/versions', { credentials: 'same-origin', headers: { Accept: 'application/json' } });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.error || '版本列表刷新失败');
    const rows = Array.isArray(payload.items) ? payload.items : [];
    const cloud = new Set();
    rows.forEach((row) => {
      const version = String(row.version || '');
      if (!version) return;
      cloud.add(version);
      const existingId = Object.keys(versionData).map(Number).find((key) => versionData[key].version === version);
      const id = existingId || (Math.max.apply(null, Object.keys(versionData).map(Number)) + 1);
      if (!Number.isFinite(id) || id <= 3) return;
      versionData[id] = {
        id, version, title: String(row.title || '药物代谢 · 新版本'),
        meta: '版本 ' + version + '　·　已保存',
        first: String(row.body || ''), body: String(row.body || ''), status: versionData[id] && versionData[id].status === '来源保存失败' ? '来源保存失败' : '待审核'
      };
    });
    Object.keys(versionData).map(Number).filter((id) => id > 3).forEach((id) => {
      const version = versionData[id].version || '';
      if (/^candidate-/.test(version) && !cloud.has(version)) delete versionData[id];
    });
    if (!versionData[currentVersion]) currentVersion = maxId();
    persistExtras();
    renderVersionList();
    return rows;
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
      btn.addEventListener('click', () => selectVersion(id, true));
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

  function selectVersion(id, moveFocus) {
    if (!versionData[id]) return;
    currentVersion = Number(id);
    const data = versionData[currentVersion];
    $('previewTitle').textContent = data.title;
    $('previewMeta').textContent = data.meta;
    $('firstPass').textContent = data.first;
    const modelFrame = $('modelPreview');
    if (data.body && window.WB_RENDER) {
      window.WB_RENDER.previewInto(modelFrame, window.WB_RENDER.sanitizeHtml(data.body));
      modelFrame.hidden = false;
      $('preview').querySelectorAll(':scope > :not(#modelPreview):not(#requestJson)').forEach((el) => { el.hidden = true; });
    } else {
      modelFrame.hidden = true;
      $('preview').querySelectorAll(':scope > :not(#modelPreview):not(#requestJson)').forEach((el) => { el.hidden = false; });
    }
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
    if (moveFocus) {
      const title = $('previewTitle');
      title.setAttribute('tabindex', '-1');
      title.focus();
    }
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
  function readModelConfig() {
    try { return JSON.parse(lsGet('learning-model-settings', '{}')) || {}; }
    catch (error) { return {}; }
  }
  let savedModelConfig = readModelConfig();

  const PROXY_PROVIDERS = ['deepseek', 'qwen', 'doubao', 'kimi', 'zhipu', 'custom'];
  const MAX_REQUEST_BYTES = 64 * 1024;
  const providerSelect = $('providerSelect');
  function hasOption(id) {
    return Array.from(providerSelect.options).some((option) => option.value === id);
  }
  if (savedModelConfig.provider && hasOption(savedModelConfig.provider)) providerSelect.value = savedModelConfig.provider;
  const bridgePayload = (() => {
    const raw = window.WB_BRIDGE && window.WB_BRIDGE.decodeBridge(new URLSearchParams(location.search).get('bridge'));
    if (!raw) return null;
    const questions = raw.questions.slice(0, 5).filter((item) => item && typeof item === 'object'
      && typeof item.stem === 'string' && Array.isArray(item.options) && item.options.length > 0
      && item.options.every((option) => typeof option === 'string')
      && Number.isInteger(item.answer) && item.answer >= 0 && item.answer < item.options.length);
    if (!questions.length) return null;
    return {
      version: 1,
      source: 'wrongbook',
      task: String(raw.task || 'AI 讲解错题').slice(0, 120),
      preset: String(raw.preset || '联想记忆').slice(0, 60),
      questions,
      truncated: Boolean(raw.truncated)
    };
  })();
  const composer = $('composer');
  const promptSelect = document.createElement('select');
  promptSelect.id = 'promptSelect'; promptSelect.setAttribute('aria-label', '选择记忆方法');
  window.WB_PROMPTS.methods.forEach((item) => { const option = document.createElement('option'); option.value = item.id; option.textContent = item.name; promptSelect.append(option); });
  const templateSelect = document.createElement('select');
  templateSelect.id = 'templateSelect'; templateSelect.setAttribute('aria-label', '选择呈现样式');
  window.WB_PROMPTS.styles.forEach((item) => { const option = document.createElement('option'); option.value = item.id; option.textContent = item.name; templateSelect.append(option); });
  const promptRow = document.createElement('div'); promptRow.className = 'provider-row';
  const promptLabel = document.createElement('label'); promptLabel.htmlFor = 'promptSelect'; promptLabel.textContent = '记忆方法';
  promptRow.append(promptLabel, promptSelect);
  const templateRow = document.createElement('div'); templateRow.className = 'provider-row';
  const templateLabel = document.createElement('label'); templateLabel.htmlFor = 'templateSelect'; templateLabel.textContent = '呈现样式';
  templateRow.append(templateLabel, templateSelect);
  const composerAnchor = $('prompt').closest('.composer-box') || $('prompt');
  composer.insertBefore(promptRow, composerAnchor);
  composer.insertBefore(templateRow, composerAnchor);
  if (bridgePayload) {
    const q = bridgePayload.questions.map((item, index) => '错题' + (index + 1) + '（' + String(item.subject || '') + ' · ' + String(item.chapter || '') + '）：' + item.stem + '；选项：' + item.options.join(' / ') + '；正确答案：' + item.options[item.answer] + '；解析：' + String(item.explain || '') + '；章节要点：' + (Array.isArray(item.points) ? item.points.map(String).join('；') : String(item.points || ''))).join('\n\n');
    const taskSelect = $('taskSelect');
    if (taskSelect.querySelector('option[value="generate"]') && bridgePayload.task.indexOf('再出') >= 0) taskSelect.value = 'generate';
    $('prompt').value = bridgePayload.task + '。\n' + q + '\n\n请使用“' + bridgePayload.preset + '”方法完成任务。';
    if (promptSelect.querySelector('option[value="association"]')) promptSelect.value = 'association';
    const note = document.querySelector('.system-note');
    if (note) note.textContent = '错题桥接预填 · 当前未发送。批量内容最多 5 题。';
    if (bridgePayload.truncated) notify('批量错题已截断，仅包含前 5 道');
  }
  const providerMode = $('providerMode');
  const confirmBar = $('confirmBar');
  const pipelineStatus = $('pipelineStatus');
  const connBadge = $('connBadge');
  const composeNote = $('composeNote');
  const api = { online: false, csrf: null, providers: [], pending: null, busy: false };
  const intake = window.WB_INTAKE;
  function renderIntake() {
    const box = $('intakeChips');
    if (!box || !intake) return;
    box.replaceChildren();
    intake.items.forEach((item, index) => {
      const chip = document.createElement('span');
      chip.className = 'provider-mode';
      chip.textContent = item.name + ' ';
      const remove = document.createElement('button');
      remove.type = 'button'; remove.textContent = '×'; remove.setAttribute('aria-label', '删除 ' + item.name);
      remove.addEventListener('click', () => { intake.remove(index); renderIntake(); });
      chip.append(remove); box.append(chip);
    });
  }
  $('fileInput').addEventListener('change', async (event) => {
    for (const file of event.target.files) {
      try { await intake.addFile(file); renderIntake(); }
      catch (error) { notify(error.message || '文件读取失败'); }
    }
    event.target.value = '';
  });
  $('addLinkBtn').addEventListener('click', async () => {
    const value = $('linkInput').value.trim();
    const detected = window.WB_LINKS.detectLink(value);
    if (!detected) { notify('请输入有效的 HTTP/HTTPS 链接'); return; }
    if (detected.note) { notify(detected.note); return; }
    if (!detected.fetchable) { intake.addText(detected.label, '请下载文件后使用文件按钮导入。'); renderIntake(); return; }
    if (!api.online || !api.csrf) { notify('当前为静态/离线模式，无法抓取链接；请导出文本或上传文件'); return; }
    try {
      const response = await postJson('/api/link', { url: detected.url });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || '抓取失败');
      intake.addText(data.title || detected.label, data.text, { url: detected.url }); renderIntake(); $('linkInput').value = '';
    } catch (error) { notify('未能读取链接，请导出文本或上传文件'); }
  });

  function currentModel() {
    return savedModelConfig.model || 'deepseek-chat';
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
    if (PROXY_PROVIDERS.includes(id)) {
      providerMode.textContent = '安全代理调用 · ' + (item ? item.name : id);
      providerMode.classList.add('live');
      return;
    }
    providerMode.textContent = '仅目录 · 未接入代理（不可调用）';
    providerMode.classList.remove('live');
  }
  function cloudReady() {
    return !!(window.WB_AUTH && window.WB_AUTH.session && window.WB_AUTH.session() && savedModelConfig.provider && savedModelConfig.model);
  }
  function goOffline() {
    api.online = false;
    api.csrf = null;
    if (cloudReady()) {
      if (providerSelect.value === 'synthetic' && hasOption(savedModelConfig.provider)) providerSelect.value = savedModelConfig.provider;
      connBadge.textContent = '云端代理模式 · 本地服务未连接';
      connBadge.classList.remove('conn-offline');
      composeNote.textContent = '真实模型经云端安全代理调用；本地服务未连接只影响链接抓取';
      const note = document.querySelector('.system-note');
      if (note) note.textContent = '云端模式 · 真实模型经安全代理调用，确认后才会发送。';
    } else {
      connBadge.textContent = '离线演示模式 · 未连接服务端';
      connBadge.classList.add('conn-offline');
      composeNote.textContent = '离线演示：真实供应商仅在登录并确认后通过安全代理调用；合成模式可离线使用';
    }
    renderProviderMode();
    setPipelineStatus('');
  }
  async function loadProviders() {
    const response = await fetch('/api/providers', { headers: { Accept: 'application/json' }, credentials: 'same-origin' });
    if (!response.ok) throw new Error('providers_unavailable');
    const data = await response.json();
    const list = Array.isArray(data && data.providers) ? data.providers : [];
    api.providers = list;
    list.forEach((item) => {
      if (!item || typeof item.id !== 'string') return;
      const option = Array.from(providerSelect.options).find((entry) => entry.value === item.id);
      if (!option) return;
      option.textContent = PROXY_PROVIDERS.includes(item.id)
        ? item.name + (item.callable ? ' · 已验证' : ' · 代理已接入')
        : item.name + ' · 仅目录';
      option.disabled = !PROXY_PROVIDERS.includes(item.id);
    });
    if (!hasOption(providerSelect.value)) providerSelect.value = 'synthetic';
  }
  function postJson(path, body) {
    return fetch(path, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json', 'X-CSRF-Token': api.csrf || '' },
      body: JSON.stringify(body)
    });
  }
  function requestBytes(body) {
    try { return new TextEncoder().encode(JSON.stringify(body)).length; }
    catch (error) { return 0; }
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
    let parsed;
    try { parsed = JSON.parse(String(content == null ? '' : content)); }
    catch (error) { throw new Error('模型返回内容不是有效 JSON'); }
    if (!parsed || typeof parsed !== 'object' || typeof parsed.html !== 'string') throw new Error('模型未返回有效 HTML');
    const renderer = window.WB_RENDER;
    if (!renderer || typeof renderer.normalizeModelOutput !== 'function' || typeof renderer.sanitizeHtml !== 'function' || typeof renderer.previewInto !== 'function') {
      throw new Error('安全预览组件不可用');
    }
    const normalized = renderer.normalizeModelOutput(content);
    const html = renderer.sanitizeHtml(normalized.html);
    renderer.previewInto($('modelPreview'), html);
    $('preview').querySelectorAll(':scope > :not(#modelPreview):not(#requestJson)').forEach((el) => { el.hidden = true; });
    $('modelPreview').hidden = false;
    appendAssistant('学习助手 · 安全代理结果 · 需人工复核', normalized.suggestion || '已生成安全预览，请在右侧检查候选内容。',
      '本结果由安全模型代理返回，需人工复核后才能进入正式内容。');
    return { html, suggestion: normalized.suggestion };
  }

  async function generatePreview(instruction) {
    if (api.busy) return;
    const provider = providerSelect.value || 'synthetic';
    if (provider !== 'synthetic' && (!window.WB_AUTH || !window.WB_AUTH.session || !window.WB_AUTH.session())) {
      notify('请先登录后调用真实模型');
      return;
    }
    if (provider !== 'synthetic') {
      byokPreview(instruction);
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
      setPipelineStatus('已生成预览 · 合成模式只使用内置合成样例，你的自由输入与附件不会发送' + (intake && intake.items.length ? '（已忽略 ' + intake.items.length + ' 个附件）' : ''));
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
    if (pending.provider !== 'synthetic') { await confirmByok(pending); return; }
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

  function buildByokBody(instruction) {
    const promptSpec = window.WB_PROMPTS.composePrompt(promptSelect.value, templateSelect.value, instruction);
    return {
      mode: 'byok',
      source: bridgePayload ? 'wrongbook' : 'model',
      prompt_id: promptSpec.prompt_id,
      template_id: promptSpec.template_id,
      provider: providerSelect.value,
      url: '云端安全模型代理',
      body: {
        provider: providerSelect.value,
        model: currentModel(),
        messages: [{ role: 'system', content: promptSpec.systemPrompt }, { role: 'user', content: promptSpec.instruction }],
        temperature: 0,
        max_tokens: 2048,
        response_format: { type: 'json_object' }
      }
    };
  }
  function collectByok(instruction) {
    if (!window.WB_AUTH || !window.WB_AUTH.session || !window.WB_AUTH.session()) {
      notify('请先登录并在密钥设置中保存该供应商的云端 Key');
      return null;
    }
    const provider = providerSelect.value || savedModelConfig.provider || 'deepseek';
    if (!PROXY_PROVIDERS.includes(provider)) {
      notify('该供应商尚未接入安全代理，请选择 DeepSeek 等已接入项');
      return null;
    }
    const pending = buildByokBody(instruction);
    pending.provider = provider;
    return pending;
  }
  function byokPreview(instruction) {
    const pending = collectByok(instruction);
    if (!pending) return;
    const bytes = requestBytes(pending.body);
    if (bytes > MAX_REQUEST_BYTES) {
      api.pending = null;
      confirmBar.hidden = true;
      hideRequest();
      const kb = Math.ceil(bytes / 1024);
      setPipelineStatus('请求内容过长（413）：约 ' + kb + 'KB，超过 64KB 上限，请精简附件或输入后重试');
      notify('内容过长（413）：约 ' + kb + 'KB，请精简后再发送');
      return;
    }
    api.pending = pending;
    showRequest({ method: 'POST', url: pending.url, headers: { 'Content-Type': 'application/json', Authorization: '***' }, body: pending.body });
    confirmBar.hidden = false;
    setPipelineStatus('已生成 BYOK 预览 · 确认后经安全模型代理调用，不会向供应商直接发送浏览器请求');
    notify('已生成预览，尚未发送任何请求');
  }
  async function confirmByok(pending) {
    if (!window.WB_AUTH || !window.WB_AUTH.session || !window.WB_AUTH.session()) {
      notify('请先登录并在密钥设置中保存该供应商的云端 Key');
      return;
    }
    if (pending.paid && !pending.candidate) {
      notify('上次模型调用未返回可用内容；为避免重复计费，请取消后重新生成预览');
      return;
    }
    api.busy = true;
    try {
      let candidate = pending.candidate;
      if (!candidate) {
        setPipelineStatus('正在通过安全模型代理调用…');
        const result = await window.WB_MODEL.chat(pending.body);
        pending.paid = true;
        candidate = renderByokResult(result.content || '');
        pending.candidate = candidate;
        api.pending = pending;
      } else {
        setPipelineStatus('模型已调用，正在重试保存正文（不会重复调用模型）…');
      }
      let savedId = pending.savedId;
      let nextId = pending.nextId;
      const version = pending.version || ('candidate-' + Date.now());
      pending.version = version;
      if (!savedId) {
        setPipelineStatus('正在保存候选版本…');
        const versionResponse = await postJson('/api/versions', { version, title: '药物代谢 · AI 候选 ' + version, body: candidate.html, source: pending.source });
        const saved = await versionResponse.json().catch(() => ({}));
        if (!versionResponse.ok || !saved.id) throw new Error(saved.error || '版本保存失败');
        savedId = saved.id;
        nextId = maxId() + 1;
        pending.savedId = savedId;
        pending.nextId = nextId;
        versionData[nextId] = {
          id: nextId, version, title: saved.title || ('药物代谢 · AI 候选 ' + version),
          meta: '版本 ' + version + '　·　刚刚　·　AI 候选', first: candidate.suggestion || '', status: '来源保存中', body: candidate.html
        };
        persistExtras();
      }
      setPipelineStatus('正在保存来源信息…');
      const provenanceResponse = await postJson('/api/version-provenance', {
        version_id: savedId, origin_kind: pending.source || 'model', template_id: pending.template_id, prompt_id: pending.prompt_id,
        provider: pending.provider, model: pending.body.model
      });
      const provenance = await provenanceResponse.json().catch(() => ({}));
      if (!provenanceResponse.ok || !provenance.id) {
        versionData[nextId].status = '来源保存失败';
        persistExtras();
        selectVersion(nextId, true);
        throw new Error('正文已保存，但来源信息保存失败：' + (provenance.error || 'provenance_failed'));
      }
      versionData[nextId].status = '待审核';
      versionData[nextId].first = candidate.suggestion || versionData[nextId].first;
      await refreshVersions();
      selectVersion(nextId, true);
      api.pending = null; confirmBar.hidden = true; hideRequest();
      setPipelineStatus('调用完成 · 候选版本及来源信息已保存，结果需人工复核');
    } catch (error) {
      const message = error.message || '模型调用失败';
      if (pending.candidate) {
        pending.paid = true;
        api.pending = pending;
        setPipelineStatus('模型已调用成功，但正文保存失败：' + message + '。再次点击“确认发送”只重试保存，不会重复调用模型。');
      } else {
        setPipelineStatus(message);
      }
      notify(message);
    } finally { api.busy = false; }
  }

  /* ---------- 离线本地版本 ---------- */
  function localPreview(instruction) {
    const base = versionData[currentVersion] || versionData[3];
    const nextId = maxId() + 1;
    const title = '药物代谢 · ' + instruction.slice(0, 16);
    versionData[nextId] = {
      id: nextId,
      version: 'local-' + nextId,
      title,
      meta: '版本 v' + nextId + '　·　刚刚　·　输入快照 v1',
      first: base.first + ' 修改要求：' + instruction,
      status: '待审核'
    };
    persistExtras();
    appendAssistant('学习助手 · 本地版本 v' + nextId + ' · 待人工审核',
      '已按你的修改要求生成新的本地候选版本。内容为页面内合成示例，请对照课程材料核实。',
      '来源范围：药理学讲义 · 第 3 章 · 本机合成，未调用外部模型');
    selectVersion(nextId, true);
    notify('已创建 v' + nextId + '，新版本已保存在本机');
  }

  function syncModelConfig() {
    const next = readModelConfig();
    savedModelConfig = next;
    if (next.provider && hasOption(next.provider)) providerSelect.value = next.provider;
    renderProviderMode();
  }
  window.addEventListener('storage', (event) => { if (event.key === 'learning-model-settings') syncModelConfig(); });
  window.addEventListener('focus', syncModelConfig);

  /* ---------- 事件绑定 ---------- */
  providerSelect.addEventListener('change', () => {
    api.pending = null;
    confirmBar.hidden = true;
    hideRequest();
    renderProviderMode();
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
    selectVersion(maxId(), true);
    $('prompt').focus();
    notify('已新建整理任务，输入你的要求');
  });

  function activateTab(tab) {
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
  }
  document.querySelector('.tabs').addEventListener('click', (event) => {
    const tab = event.target.closest('[data-tab]');
    if (!tab) return;
    activateTab(tab);
  });
  document.querySelector('.tabs').addEventListener('keydown', (event) => {
    if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
    const tabs = Array.from(document.querySelectorAll('.tab'));
    const index = tabs.indexOf(document.activeElement);
    if (index < 0) return;
    event.preventDefault();
    const next = tabs[(index + (event.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length];
    next.focus();
    activateTab(next);
  });
  document.querySelectorAll('.tab').forEach((tab) => {
    tab.addEventListener('focus', () => {
      const panel = tab.dataset.tab === 'diff' ? diffBox : preview;
      if (panel && panel.id) tab.setAttribute('aria-controls', panel.id);
    });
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
      renderProviderMode();
    } catch (error) {
      goOffline();
    }
  })();


  $('composer').addEventListener('submit', (event) => {
    event.preventDefault();
    const field = $('prompt');
    const value = field.value.trim();
    const task = $('taskSelect') ? $('taskSelect').value : '整理学习知识点';
    const provider = providerSelect.value || 'synthetic';
    const context = intake ? intake.getContext() : '';
    const instruction = (value ? task + '：' + value : task) + context;

    if (bridgePayload) {
      const configured = savedModelConfig.provider && savedModelConfig.model;
      if (!configured || provider === 'synthetic') {
        notify('尚未设置或选择模型，请先前往设置配置 Key');
        location.href = 'settings.html';
        return;
      }
      appendUser(value || task);
      byokPreview(instruction);
      field.value = '';
      return;
    }
    appendUser(value || task);

    if (provider !== 'synthetic') { byokPreview(instruction); field.value = ''; return; }
    if (api.online) {
      const ignored = [value ? '自由输入' : '', intake && intake.items.length ? intake.items.length + ' 个附件' : ''].filter(Boolean).join('、');
      setPipelineStatus('合成模式按任务类型生成' + (ignored ? '；已忽略' + ignored + '（仅真实模型调用会带上上下文）' : '') + '。');
      generatePreview(task); return;
    }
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
