(function(){
  'use strict';
  var providers = {
    deepseek: { baseUrl: 'https://api.deepseek.com', model: 'deepseek-chat' },
    qwen: { baseUrl: 'https://dashscope.aliyuncs.com/compatible-mode/v1', model: 'qwen-plus' },
    doubao: { baseUrl: 'https://ark.cn-beijing.volces.com/api/v3', model: '' },
    kimi: { baseUrl: 'https://api.moonshot.cn/v1', model: 'moonshot-v1-8k' },
    zhipu: { baseUrl: 'https://open.bigmodel.cn/api/paas/v4', model: 'glm-4-flash' },
    custom: { baseUrl: '', model: '' }
  };
  var defaults = { provider: 'deepseek', model: providers.deepseek.model, baseUrl: providers.deepseek.baseUrl };
  var $ = function(id){ return document.getElementById(id); };
  var saved = {};
  try { saved = JSON.parse(localStorage.getItem('learning-model-settings') || '{}'); } catch (_) {}
  var config = Object.assign({}, defaults, saved);
  $('provider').value = config.provider;
  $('modelName').value = config.model;
  $('baseUrl').value = config.baseUrl;
  function persistConfig(){
    config.provider = $('provider').value;
    config.model = $('modelName').value.trim();
    config.baseUrl = $('baseUrl').value.trim();
    try { localStorage.setItem('learning-model-settings', JSON.stringify(config)); } catch (_) {}
  }
  function updateProvider(){
    var id = $('provider').value;
    $('baseUrlField').hidden = id !== 'custom';
    if (id !== 'custom') {
      $('modelName').value = providers[id].model;
      $('baseUrl').value = providers[id].baseUrl;
    }
    persistConfig();
  }
  async function savePersistentKey(){
    if (!window.WB_AUTH || !window.WB_AUTH.session || !window.WB_AUTH.session()) { $('persistentKeyMeta').textContent = '请先登录后保存云端密钥'; $('loginLink').hidden = false; return; }
    var value = $('vaultKey').value;
    if (!value) { $('persistentKeyMeta').textContent = '请输入 API Key'; return; }
    try { await window.WB_MODEL.saveKey($('vaultProvider').value, value); $('vaultKey').value = ''; $('persistentKeyMeta').textContent = '已加密保存；明文不会回显'; await listKeyMeta(); }
    catch (error) { $('persistentKeyMeta').textContent = error.message; }
  }
  async function deletePersistentKey(){
    if (!window.WB_AUTH || !window.WB_AUTH.session || !window.WB_AUTH.session()) { $('persistentKeyMeta').textContent = '请先登录后删除云端密钥'; $('loginLink').hidden = false; return; }
    try { await window.WB_MODEL.deleteKey($('vaultProvider').value); $('persistentKeyMeta').textContent = '云端密钥已删除'; await listKeyMeta(); }
    catch (error) { $('persistentKeyMeta').textContent = error.message; }
  }
  async function listKeyMeta(){
    if (!window.WB_AUTH || !window.WB_AUTH.session || !window.WB_AUTH.session()) { $('persistentKeyMeta').textContent = '请先登录以查看云端密钥'; return; }
    try { var result = await window.WB_MODEL.listKeys(); var rows = Array.isArray(result) ? result : (result.keys || []); $('persistentKeyMeta').textContent = rows.map(function(row){ return row.provider + ' · ••••' + row.last4 + ' · ' + row.updated_at; }).join('；') || '尚未配置云端密钥'; }
    catch (error) { $('persistentKeyMeta').textContent = error.message; }
  }
  window.savePersistentKey = savePersistentKey;
  window.deletePersistentKey = deletePersistentKey;
  window.listKeyMeta = listKeyMeta;
  $('persistentKeyButton').addEventListener('click', savePersistentKey);
  $('deletePersistentKey').addEventListener('click', deletePersistentKey);
  $('vaultProvider').addEventListener('change', listKeyMeta);
  listKeyMeta();
  $('provider').addEventListener('change', updateProvider);
  $('modelName').addEventListener('change', persistConfig);
  $('baseUrl').addEventListener('change', persistConfig);
  $('testConnectivity').addEventListener('click', function(){
    persistConfig();
    $('requestPreview').textContent = '请求预览（未发送）：POST ' + (config.baseUrl || '(未设置 Base URL)').replace(/\/+$/, '') + '/chat/completions · model=' + (config.model || '(未设置模型)');
  });
  $('exportData').addEventListener('click', function(){
    var payload = {
      progress: localStorage.getItem('wbl:progress:v1'),
      reviewed: localStorage.getItem('lwb:reviewed:v1'),
      modelSettings: localStorage.getItem('learning-model-settings')
    };
    var blob = new Blob([JSON.stringify(payload, null, 2)], {type:'application/json'});
    var url = URL.createObjectURL(blob);
    var link = document.createElement('a'); link.href = url; link.download = 'learning-data.json'; link.click(); URL.revokeObjectURL(url);
  });
  $('clearData').addEventListener('click', function(){
    if (!window.confirm('确定清空本机学习数据？此操作不可撤销。')) return;
    ['wbl:progress:v1', 'lwb:reviewed:v1', 'learning-model-settings'].forEach(function(key){ localStorage.removeItem(key); });
    location.reload();
  });
  $('provider').value = config.provider;
  $('baseUrlField').hidden = config.provider !== 'custom';
  $('testConnectivity').addEventListener('click', function(){
    persistConfig();
    $('requestPreview').textContent = '请求预览（未发送）：POST ' + (config.baseUrl || '(未设置 Base URL)').replace(/\/+$/, '') + '/chat/completions · model=' + (config.model || '(未设置模型)');
  });
  $('accountState').textContent = window.WB_AUTH && window.WB_AUTH.session ? '登录状态由账户服务提供' : '未登录';
  if (window.WB_AUTH && window.WB_AUTH.session) {
    var user = window.WB_AUTH.session();
    $('accountState').textContent = user ? '已登录' : '未登录';
    $('accountEmail').textContent = user && user.email ? user.email : '';
    $('loginLink').hidden = !!user;
    $('logoutButton').hidden = !user;
  } else { $('loginLink').hidden = false; }
  $('logoutButton').addEventListener('click', function(){ if (window.WB_AUTH && window.WB_AUTH.signOut) window.WB_AUTH.signOut(); });
})();
