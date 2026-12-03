(function(){
  'use strict';
  var prefixes=['lwb:','wbl:','learning-'];
  var $=function(id){return document.getElementById(id);};
  var credentials=[];
  var catalog={models:[],default_model_id:null};
  var persistedDefaultModelId=null;
  var defaultModelWritePending=false;
  var providerNames={deepseek:'DeepSeek',qwen:'通义千问',doubao:'豆包',kimi:'Kimi',zhipu:'智谱',custom:'自定义'};
  function element(tag,text){var node=document.createElement(tag);node.textContent=text;return node;}
  function updateStatus(message){$('persistentKeyMeta').textContent=message;}
  function authReady(){return !!(window.WB_AUTH&&window.WB_AUTH.session&&window.WB_AUTH.session());}
  function refreshVault(){return Promise.all([window.WB_MODEL.listKeys(),window.WB_MODEL.listModels()]).then(function(results){credentials=Array.isArray(results[0])?results[0]:[];catalog=results[1]||{models:[],default_model_id:null};catalog.models=Array.isArray(catalog.models)?catalog.models:[];renderVault();}).catch(function(error){updateStatus('加载失败：'+error.message);$('credentialList').textContent='密钥加载失败，请检查登录或网络后重试。';$('modelList').textContent='模型加载失败，请检查登录或网络后重试。';throw error;});}
  function renderVault(){
    var keys=$('credentialList');keys.textContent='';
    if(!credentials.length)keys.appendChild(element('p','尚无云端密钥。'));
    credentials.forEach(function(row){
      var item=document.createElement('div');item.className='vault-item';
      var matching=catalog.models.filter(function(model){return model.credential_id===row.id;}).map(function(model){return model.model;});
      item.appendChild(element('strong',(row.label||row.provider)+' · '+(providerNames[row.provider]||row.provider)+' · ••••'+row.last4));
      item.appendChild(element('p','模型：'+(matching.join('、')||'无')+' · Base URL：'+(row.base_url||'供应商默认')+' · Key 版本：'+(row.key_version||'未知')+' · 创建：'+(row.created_at||'未知')+' · 更新：'+(row.updated_at||'未知')));
      function credentialAction(label,fn,danger){var button=document.createElement('button');button.type='button';button.className='btn'+(danger?' danger':'');button.textContent=label;button.addEventListener('click',fn);item.appendChild(button);}
      credentialAction('修改标签',function(){var label=window.prompt('输入新的密钥标签',row.label||'');if(label===null)return;window.WB_MODEL.updateCredential(row.id,{label:label}).then(function(){return refreshVault();}).catch(function(e){updateStatus('更新失败：'+e.message);});});
      credentialAction('替换 Key',function(){var key=window.prompt('输入新 API Key（不会回显或保存到本机）');if(!key)return;window.WB_MODEL.updateCredential(row.id,{api_key:key}).then(function(){return refreshVault();}).catch(function(e){updateStatus('替换失败：'+e.message);});});
      credentialAction('删除',function(){if(!window.confirm('删除此密钥及其关联模型？'))return;window.WB_MODEL.deleteCredential(row.id).then(refreshVault).catch(function(e){updateStatus('删除失败：'+e.message);});},true);keys.appendChild(item);
    });
    var select=$('modelCredential');select.textContent='';credentials.forEach(function(row){var option=element('option',(row.label||row.provider)+' · ••••'+row.last4);option.value=row.id;select.appendChild(option);});$('addModelButton').disabled=!credentials.length;
    var defaultSelect=$('defaultModelSelect');defaultSelect.textContent='';var emptyOption=element('option','不设默认模型');emptyOption.value='';defaultSelect.appendChild(emptyOption);
    catalog.models.forEach(function(row){var option=element('option',row.model+' · '+(providerNames[row.provider]||row.provider));option.value=row.id;defaultSelect.appendChild(option);});
    if(!defaultModelWritePending){persistedDefaultModelId=catalog.default_model_id||'';defaultSelect.value=persistedDefaultModelId;if(defaultSelect.dataset.previousValue===undefined)defaultSelect.dataset.previousValue=persistedDefaultModelId;}else defaultSelect.value=defaultSelect.dataset.previousValue||'';
    var models=$('modelList');models.textContent='';
    catalog.models.forEach(function(row){var item=document.createElement('div');item.className='vault-item';item.appendChild(element('strong',row.model+' · '+(providerNames[row.provider]||row.provider)));var owner=credentials.find(function(c){return c.id===row.credential_id;});item.appendChild(element('p','密钥：'+(owner?(owner.label||owner.provider)+' ••••'+owner.last4:'不可用')));
      function action(label,fn,danger){var button=document.createElement('button');button.type='button';button.className='btn'+(danger?' danger':'');button.textContent=label;button.addEventListener('click',fn);item.appendChild(button);}
      action(catalog.default_model_id===row.id?'默认模型':'设为默认',function(){window.WB_MODEL.setDefaultModel(row.id).then(refreshVault).catch(function(e){updateStatus('设置默认失败：'+e.message);});});
      action('重命名模型',function(){var name=window.prompt('模型 ID',row.model);if(name===null)return;window.WB_MODEL.updateModel(row.id,name).then(refreshVault).catch(function(e){updateStatus('模型更新失败：'+e.message);});});
      action('测试连通性',function(){updateStatus('正在测试模型 '+row.model+' …');window.WB_MODEL.testModel(row.id).then(function(r){updateStatus('连通成功：'+String(r.content||'(空响应)').slice(0,80));}).catch(function(e){updateStatus('测试失败：'+e.message);});});
      action('删除模型',function(){window.WB_MODEL.deleteModel(row.id).then(refreshVault).catch(function(e){updateStatus('删除模型失败：'+e.message);});},true);models.appendChild(item);
    });
  }
  async function savePersistentKey(){if(!authReady()){$('persistentKeyMeta').textContent='请先登录后保存云端密钥';$('loginLink').hidden=false;return;}var value=$('vaultKey').value;if(!value){updateStatus('请输入 API Key');return;}var provider=$('vaultProvider').value;var baseUrl=provider==='custom'?$('vaultBaseUrl').value.trim():'';if(provider==='custom'&&!baseUrl){updateStatus('自定义供应商需要填写 Base URL');return;}var label=$('credentialLabel').value.trim();if(!label){updateStatus('请输入密钥标签');return;}try{await window.WB_MODEL.saveKey(provider, value, baseUrl, label);$('vaultKey').value='';$('credentialLabel').value='';updateStatus('已加密保存；明文不会回显');try{await refreshVault();}catch(error){updateStatus('已保存，但同步失败：'+error.message);}}catch(error){updateStatus(error.message);}}
  async function addModel(){var credentialId=$('modelCredential').value;var credential=credentials.find(function(row){return row.id===credentialId;});var model=$('modelId').value.trim();if(!credential){updateStatus('请先创建并选择密钥');return;}if(!model){updateStatus('请输入模型 ID');return;}try{await window.WB_MODEL.createModel(credentialId,credential.provider,model);$('modelId').value='';updateStatus('模型已添加');try{await refreshVault();}catch(error){updateStatus('模型已添加，但同步失败：'+error.message);}}catch(error){updateStatus('添加模型失败：'+error.message);}}
  async function listKeyMeta(){if(!authReady()){updateStatus('请先登录以查看云端密钥');return;}updateStatus('正在加载云端密钥与模型…');await refreshVault();}
  window.savePersistentKey=savePersistentKey;window.listKeyMeta=listKeyMeta;
  $('persistentKeyButton').addEventListener('click',savePersistentKey);$('addModelButton').addEventListener('click',addModel);
  $('defaultModelSelect').addEventListener('change',function(){var select=this;var selectedValue=select.value;defaultModelWritePending=true;select.disabled=true;var operation=selectedValue?window.WB_MODEL.setDefaultModel(selectedValue):window.WB_MODEL.clearDefaultModel();operation.then(function(){persistedDefaultModelId=selectedValue;select.dataset.previousValue=selectedValue;return refreshVault();}).catch(function(error){if(select.dataset.previousValue!==selectedValue)select.value=select.dataset.previousValue||'';updateStatus((select.dataset.previousValue===selectedValue?'默认已保存但同步失败：':'设置默认失败：')+error.message);}).finally(function(){defaultModelWritePending=false;select.disabled=false;});});
  function allLocalKeys(){var keys=[];try{for(var i=0;i<localStorage.length;i++){var key=localStorage.key(i);if(key&&prefixes.some(function(prefix){return key.indexOf(prefix)===0;}))keys.push(key);}}catch(_){}return keys;}
  $('exportData').addEventListener('click',function(){var local={};allLocalKeys().forEach(function(key){local[key]=localStorage.getItem(key);});var payload={progress:localStorage.getItem('wbl:progress:v1'),reviewed:localStorage.getItem('lwb:reviewed:v1'),local:local};var blob=new Blob([JSON.stringify(payload,null,2)],{type:'application/json'});var url=URL.createObjectURL(blob);var link=document.createElement('a');link.href=url;link.download='learning-data.json';link.click();URL.revokeObjectURL(url);});
  $('clearData').addEventListener('click',function(){if(!window.confirm('确定清空本机学习数据（含登录令牌与同步队列）？此操作不可撤销。'))return;allLocalKeys().forEach(function(key){localStorage.removeItem(key);});location.reload();});
  listKeyMeta();if(window.WB_PLUGIN&&window.WB_PLUGIN.refresh)window.WB_PLUGIN.refresh();$('accountState').textContent=window.WB_AUTH&&window.WB_AUTH.session?'登录状态由账户服务提供':'未登录';if(window.WB_AUTH&&window.WB_AUTH.session){var user=window.WB_AUTH.session();$('accountState').textContent=user?'已登录':'未登录';$('accountEmail').textContent=user&&user.email?user.email:'';$('loginLink').hidden=!!user;$('logoutButton').hidden=!user;}else $('loginLink').hidden=false;$('logoutButton').addEventListener('click',function(){if(window.WB_AUTH&&window.WB_AUTH.signOut)window.WB_AUTH.signOut();});
})();
