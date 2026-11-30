(()=>{'use strict';
const KEY='learning-workbench-items';
const SUPABASE=window.WB_SUPABASE_CONFIG||{};
const SUPABASE_URL=String(SUPABASE.url||'').replace(/\/+$/,'');
const SUPABASE_ANON_KEY=SUPABASE.anonKey||'';
const SUPABASE_VERSIONS_URL=SUPABASE_URL?SUPABASE_URL+'/rest/v1/versions?select=id,version,title,body,created_at&order=id.desc':'';
const versions=[
  {id:'v4',title:'药物代谢 · 定稿候选',time:'今天 14:36',snapshot:'输入快照 #a3（讲义第 3 章 + 核对意见）',status:'待审核',
   def:'药物代谢（生物转化）是机体将药物转变为极性更高、更易排泄的代谢物的过程，肝脏是主要场所，肠道、肺与肾参与少量转化；代谢既可灭活药物，也可能生成活性代谢物。',
   first:'口服药物经胃肠道吸收后，在进入体循环前先经肠壁和肝脏代谢，使进入体循环的原形药量减少，称为首过效应；其强弱受药物理化性质、剂型、剂量、肝血流量与酶活性影响。',
   check:'定稿候选已合并影响因素，但具体药物举例与生物利用度换算仍留待人工补充；引用页码待核对。',
   diff:[{type:'plus',text:'补充“也可能生成活性代谢物”的说明'},{type:'plus',text:'把首过效应影响因素合并为一句'},{type:'minus',text:'删去核对提示里重复的表述'}]},
  {id:'v3',title:'药物代谢 · 补充首过效应',time:'今天 14:34',snapshot:'输入快照 #a2（讲义第 3 章 + 补充要求）',status:'草稿',
   def:'药物代谢（生物转化）是机体将药物转变为极性更高、更易排泄的代谢物的过程，肝脏是主要场所，肠道、肺与肾也参与少量转化。',
   first:'口服药物经胃肠道吸收后，在进入体循环前先经过肠壁和肝脏代谢，导致进入体循环的原形药量减少。首过效应的强弱与药物本身、给药剂量、肝血流量及酶活性有关。',
   check:'首过效应的影响因素已列出四类，但缺少具体药物举例；与生物利用度的换算关系需要复核。',
   diff:[{type:'plus',text:'增加肠道、肺与肾参与代谢的说明'},{type:'plus',text:'补充首过效应的四类影响因素'},{type:'minus',text:'删去“生物转化”与“代谢”的重复定义句'}]},
  {id:'v2',title:'药物代谢 · 结构调整',time:'昨天 20:12',snapshot:'输入快照 #a1（讲义第 3 章）',status:'草稿',
   def:'药物代谢（生物转化）是机体将药物转变为极性更高、更易排泄的代谢物的过程，肝脏是主要场所。反应分为Ⅰ相（氧化、还原、水解）与Ⅱ相（结合）。',
   first:'口服药物经肠壁与肝脏的首次代谢后，进入体循环的原形药量减少，这一现象称为首过效应。',
   check:'Ⅰ相与Ⅱ相的代表反应仍需逐条核对；活性代谢物部分暂未展开。',
   diff:[{type:'plus',text:'增加Ⅰ相 / Ⅱ相反应的分类'},{type:'plus',text:'补充“首过效应”术语'},{type:'minus',text:'删去只保留教材原句的重复段落'}]},
  {id:'v1',title:'药物代谢 · 初始整理',time:'昨天 20:05',snapshot:'输入快照 #a0（讲义第 3 章）',status:'草稿',
   def:'药物代谢指药物在体内经酶促或非酶促反应发生化学结构改变的过程，主要在肝脏进行，产物通常极性增强、更易排出。',
   first:'部分口服药物在经胃肠道吸收后、进入体循环前即被代谢，使进入体循环的原形药量减少。',
   check:'初始整理只保留了教材定义，尚未区分Ⅰ相与Ⅱ相反应，需对照课程讲义补充。',
   diff:[]}
];
function loadReviewed(){try{const map=JSON.parse(localStorage.getItem('lwb:reviewed:v1')||'{}');return map&&typeof map==='object'?map:{}}catch(error){return {}}}
const state={current:'v4',diffOpen:false,reviewed:loadReviewed()};
let items=[];

function currentSession(){
  try{return window.WB_AUTH&&window.WB_AUTH.session?window.WB_AUTH.session():null}catch(error){return null}
}
async function fetchCloudVersions(allowRefresh){
  if(!SUPABASE_VERSIONS_URL||!SUPABASE_ANON_KEY)return [];
  const session=currentSession();
  const token=session&&session.access_token?session.access_token:SUPABASE_ANON_KEY;
  try{
    const response=await fetch(SUPABASE_VERSIONS_URL,{
      headers:{'apikey':SUPABASE_ANON_KEY,'Authorization':'Bearer '+token,'Accept':'application/json'}
    });
    if(response.status===401&&session&&allowRefresh){
      if(window.WB_AUTH&&window.WB_AUTH.refreshIfNeeded)await window.WB_AUTH.refreshIfNeeded();
      return fetchCloudVersions(false);
    }
    if(!response.ok)throw new Error('supabase_unavailable');
    const rows=await response.json();
    return Array.isArray(rows)?rows:[];
  }catch(error){
    return [];
  }
}
function formatCloudTime(value){
  if(!value)return '时间未知';
  const date=new Date(value);
  if(isNaN(date.getTime()))return String(value);
  const pad=number=>String(number).padStart(2,'0');
  return (date.getMonth()+1)+'月'+date.getDate()+'日 '+pad(date.getHours())+':'+pad(date.getMinutes());
}
function applyCloudVersions(rows){
  const mapped=rows.map((row,index)=>{
    const id=row.id!=null?String(row.id):(row.version?String(row.version):'unknown-'+index);
    const local=row.__local===true;
    return {
      id,
      stableId:row.id!=null?String(row.id):String(id),
      version:row.version||String(id),
      title:row.title||(local?'本机版本 ':'云端版本 ')+id,
      source:local?(row.source||'local-server'):'unknown',
      body:typeof row.body==='string'?row.body:'',
      time:formatCloudTime(row.created_at),
      snapshot:(local?'服务端记录':'云端只读记录')+' · '+formatCloudTime(row.created_at),
      status:'待审核',
      def:row.body||'（该记录未提供正文）',
      first:'该记录未提供该段落。',
      check:'该记录未提供该段落。',
      diff:[]
    };
  });
  versions.splice(0,versions.length,...mapped);
  state.current=versions[0]?versions[0].id:'v4';
  state.reviewed=loadReviewed();
}
function setDataSource(kind){
  const cloud=kind==='cloud';
  const api=kind==='api';
  const mine=cloud&&currentSession();
  const label=cloud?(mine?'数据来自云端 Supabase · 含我的版本':'数据来自云端 Supabase'):(api?'数据来自本机学习服务':'本地数据 · 云端为空或不可达');
  document.getElementById('dataSource').textContent=label;
  document.getElementById('listFoot').replaceChildren('共 '+versions.length+' 个版本',document.createElement('br'),label);
  document.getElementById('sourceHint').textContent=cloud
    ?(mine?'数据来源：云端 Supabase（登录后可见我的版本，匿名仅见公开版本）':'数据来源：云端 Supabase（匿名只读，登录后可读自己的版本）')
    :(api?'数据来源：本机学习服务 /api/versions（与版本来源接口同一数据源）':'数据来源：本机 localStorage（云端为空或不可达）');
}

async function fetchLocalVersions(){
  try{
    const response=await fetch('/api/versions',{headers:{Accept:'application/json'}});
    if(!response.ok)return [];
    const data=await response.json();
    return (Array.isArray(data&&data.items)?data.items:[]).map(row=>Object.assign({},row,{__local:true}));
  }catch(error){return[]}
}
async function loadVersions(){
  const local=await fetchLocalVersions();
  const cloud=local.length?[]:await fetchCloudVersions(true);
  const rows=local.length?local:cloud;
  if(rows.length){
    applyCloudVersions(rows);
    await Promise.all(versions.map(loadProvenance));
    setDataSource(local.length?'api':'cloud');
    renderList();
  }else{
    setDataSource('local');
  }
  return loadItems();
}
async function saveVersion(record){
  if(isAdded(record.stableId))return 'local';
  const next=items.concat(record);
  if(!saveItems(next))return 'failed';
  if(!(window.WB_SYNC&&window.WB_AUTH&&window.WB_AUTH.session()))return 'local';
  const synced=await window.WB_SYNC.pushVersion(record);
  const target=items.find(item=>item&&item.stableId===record.stableId);
  if(target){target.synced=synced;target.source=synced?'cloud':'local';saveItems(items);}
  return synced?'cloud':'pending';
}
async function loadProvenance(version){
  if(!/^\d+$/.test(String(version.stableId)))return;
  try{
    const response=await fetch('/api/version-provenance?version_id='+encodeURIComponent(version.stableId));
    if(!response.ok)return;
    const data=await response.json();
    const record=Array.isArray(data.items)?data.items[0]:data;
    if(record&&record.origin_kind){
      version.source=record.origin_kind;
      version.provider=record.provider||version.provider;
      version.model=record.model||version.model;
    }
  }catch(error){}
}

function loadItems(){
  try{
    const raw=localStorage.getItem(KEY);
    if(raw===null){
      return [];
    }
    const parsed=JSON.parse(raw);
    return Array.isArray(parsed)?parsed:[];
  }catch(error){
    return [];
  }
}
function saveItems(next){
  try{
    localStorage.setItem(KEY,JSON.stringify(next));items=next;
    return true
  }catch(error){return false}
}
function isAdded(id){
  return items.some(item=>item&&item.stableId===id);
}
function currentVersion(){
  return versions.find(version=>version.id===state.current)||versions[0];
}
function previousVersion(){
  const index=versions.findIndex(version=>version.id===state.current);
  return versions[index+1]||null;
}
function displayStatus(version){
  if(state.reviewed[version.id])return '已审核';
  if(isAdded(version.stableId||version.id))return '已加入工作台';
  return version.status;
}

const toast=document.getElementById('toast');
const live=document.getElementById('live');
const compareBtn=document.getElementById('compareBtn');
const addBtn=document.getElementById('addBtn');
const reviewBtn=document.getElementById('reviewBtn');
const backLink=document.getElementById('backLink');
const wrongbookLink=document.getElementById('wrongbookLink');
const diffBox=document.getElementById('diffBox');
let toastTimer,liveTimer;

function notify(message){
  toast.textContent=message;
  toast.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer=setTimeout(()=>toast.classList.remove('show'),2400);
}
function announce(message){
  clearTimeout(liveTimer);
  live.textContent='';
  liveTimer=setTimeout(()=>{live.textContent=message},30);
}

function splitSentences(text){return text.split(/(?<=[。！？.!?；;\n])/).map(value=>value.trim()).filter(Boolean)}
function appendDiffLine(type,value){
  const row=document.createElement('div');row.className='diff-line '+type;
  const sign=document.createElement('span');sign.className='sign';sign.textContent=type==='plus'?'+':'-';
  const text=document.createElement('span');text.textContent=value;row.append(sign,text);diffBox.append(row);
}
function renderDiff(){
  diffBox.hidden=!state.diffOpen;
  diffBox.replaceChildren();
  if(!state.diffOpen)return;
  const version=currentVersion();
  const previous=previousVersion();
  const head=document.createElement('div');
  head.className='diff-head';
  if(!previous){
    head.textContent='差异对比';
    diffBox.append(head);
    const empty=document.createElement('p');
    empty.className='diff-empty';
    empty.textContent='没有更早版本可对比：'+version.id+' 是最早的版本。';
    diffBox.append(empty);
    return;
  }
  head.textContent=previous.id+' → '+version.id+' 差异';
  diffBox.append(head);
  const before=splitSentences(previous.body||[previous.def,previous.first,previous.check].join('\n'));
  const after=splitSentences(version.body||[version.def,version.first,version.check].join('\n'));
  const beforeSet=new Set(before),afterSet=new Set(after);
  after.filter(sentence=>!beforeSet.has(sentence)).forEach(sentence=>appendDiffLine('plus',sentence));
  before.filter(sentence=>!afterSet.has(sentence)).forEach(sentence=>appendDiffLine('minus',sentence));
  if(before.join('')===after.join('')){
    const empty=document.createElement('p');empty.className='diff-empty';empty.textContent='正文没有句子差异。';diffBox.append(empty);
  }
}

function renderList(){
  const list=document.getElementById('versionList');
  list.replaceChildren();
  versions.forEach((version,index)=>{
    const button=document.createElement('button');
    const active=version.id===state.current;
    button.className='version-item'+(active?' active':'');
    button.dataset.version=version.id;
    button.setAttribute('aria-pressed',String(active));

    const line=document.createElement('span');
    line.className='v-line';
    const no=document.createElement('b');
    no.className='v-no';
    no.textContent=version.id;
    line.append(no);
    if(index===0){
      const now=document.createElement('span');
      now.className='now';
      now.textContent='当前';
      line.append(now);
    }

    const title=document.createElement('span');
    title.className='v-title';
    title.textContent=version.title;

    const sub=document.createElement('span');
    sub.className='v-sub';
    const badgeStatus=displayStatus(version);
    const badge=document.createElement('span');
    badge.className='v-status';
    badge.dataset.status='';
    badge.dataset.state=badgeStatus;
    badge.textContent=badgeStatus;
    const time=document.createElement('time');
    time.textContent=version.time;
    sub.append(badge,time);

    button.append(line,title,sub);
    button.addEventListener('click',()=>selectVersion(version.id));
    list.append(button);
  });
}

function render(){
  const version=currentVersion();
  const body=version.body||'';
  const isHtml=/^\s*<(?:!doctype\s+html|html|body|main|section|article|div|p|h[1-6]|ul|ol|li|table|blockquote|pre|figure)\b/i.test(body);
  const preview=document.getElementById('htmlPreview');
  if(preview){
    preview.hidden=!isHtml;
    if(isHtml&&window.WB_RENDER)window.WB_RENDER.previewInto(preview,body);
  }
  const textBody=document.getElementById('textBodySection');
  if(textBody)textBody.hidden=isHtml||!body;
  const safeBody=document.getElementById('versionBody');
  if(safeBody)safeBody.textContent=body;
  const htmlSection=document.getElementById('htmlBodySection');
  if(htmlSection)htmlSection.hidden=!isHtml;
  const hasBody=Boolean(body);
  ['secDefSection','secFirstSection','secCheckSection'].forEach(id=>{
    const section=document.getElementById(id);
    if(section)section.hidden=hasBody;
  });
  document.getElementById('previewTitle').textContent=version.title;
  const sourceLabel=version.source==='wrongbook'
    ?'错题本 · AI 生成'+(version.provider?' · '+version.provider:'')+(version.model?' · '+version.model:'')
    :(version.source==='model'||version.source==='generated'
      ?'模型生成'+(version.provider?' · '+version.provider:'')+(version.model?' · '+version.model:'')
      :(version.source==='manual'?'手工编辑':(version.source==='local-server'?'服务端记录（来源未登记）':'来源未解析')));
  const sourceNote=document.getElementById('previewSource');
  if(sourceNote)sourceNote.textContent='来源：'+sourceLabel;
  if(wrongbookLink)wrongbookLink.hidden=version.source!=='wrongbook';
  document.getElementById('previewMeta').textContent='版本 '+version.id+'　·　'+version.time+'　·　'+version.snapshot;
  document.getElementById('secDef').textContent=version.def;
  document.getElementById('secFirst').textContent=version.first;
  document.getElementById('secCheck').textContent=version.check;

  const status=displayStatus(version);
  const chip=document.getElementById('previewStatus');
  chip.textContent=status;
  chip.dataset.state=status;

  renderList();

  const added=isAdded(version.stableId||version.id);
  addBtn.disabled=added;
  const addedRecord=items.find(item=>item&&item.stableId===(version.stableId||version.id));
  addBtn.textContent=!added?'加入学习工作台':(addedRecord&&addedRecord.synced===false?'已加入 · 待云端同步':'已加入学习工作台 ✓');
  backLink.hidden=!added;

  const reviewed=Boolean(state.reviewed[version.id]);
  reviewBtn.disabled=reviewed;
  reviewBtn.textContent=reviewed?'已审核':'标记为已审核';

  compareBtn.setAttribute('aria-expanded',String(state.diffOpen));
  document.getElementById('chev').textContent=state.diffOpen?'收起':'展开';
  renderDiff();
}

function selectVersion(id){
  if(!versions.some(version=>version.id===id))return;
  state.current=id;
  state.diffOpen=false;
  render();
  const title=document.getElementById('previewTitle');
  if(title){title.setAttribute('tabindex','-1');title.focus()}
  const version=currentVersion();
  announce('已切换到版本 '+version.id+'：'+version.title);
}

compareBtn.addEventListener('click',()=>{
  state.diffOpen=!state.diffOpen;
  render();
  const version=currentVersion();
  const previous=previousVersion();
  if(!state.diffOpen){
    notify('已收起差异');
    announce('已收起差异');
    return;
  }
  if(!previous){
    notify('没有更早版本可对比');
    announce('版本 '+version.id+' 没有更早版本可对比');
  }else{
    notify('已展开 '+previous.id+' 与 '+version.id+' 的差异');
    announce('已展开版本 '+previous.id+' 与 '+version.id+' 的差异');
  }
});

addBtn.addEventListener('click',async()=>{
  const version=currentVersion();
  if(isAdded(version.stableId||version.id))return;
  addBtn.disabled=true;
  const record={stableId:version.stableId||version.id,versionId:version.id,version:version.version||version.id,title:version.title,source:version.source||'unknown',addedAt:new Date().toISOString()};
  const result=await saveVersion(record);
  render();
  if(result==='cloud'){
    notify('已加入学习工作台，并同步到云端账户');
    announce('版本 '+version.id+' 已加入学习工作台并同步到云端');
  }else if(result==='pending'){
    notify('已存本机，云端同步待重试');
    announce('版本 '+version.id+' 已加入本机学习工作台，云端同步待重试');
  }else if(result==='local'){
    notify('已加入本机学习工作台（未登录，仅本机）');
    announce('版本 '+version.id+' 已加入本机学习工作台');
  }else{
    addBtn.disabled=false;
    notify('保存失败：浏览器禁用了本地存储，请检查隐私模式设置');
    announce('保存失败：浏览器本地存储不可用');
  }
});

reviewBtn.addEventListener('click',async()=>{
  const version=currentVersion();
  if(state.reviewed[version.id])return;
  state.reviewed[version.id]=true;
  try{localStorage.setItem('lwb:reviewed:v1',JSON.stringify(state.reviewed))}catch(error){}
  render();
  const synced=window.WB_SYNC&&window.WB_AUTH&&window.WB_AUTH.session()?await window.WB_SYNC.pushReview(version.id):true;
  notify(synced?'已将 '+version.id+' 标记为已审核':'已存本机，待同步');
  announce(synced?'版本 '+version.id+' 的状态已更新为已审核':'审核状态已存本机，待同步');
});

const themeSelect=document.getElementById('themeSelect');
const storedTheme=(()=>{try{return localStorage.getItem('learning-demo-theme')}catch(error){return null}})();const savedTheme=['sage','blue','rose'].includes(storedTheme)?storedTheme:'sage';
document.documentElement.dataset.theme=savedTheme;
themeSelect.value=savedTheme;
themeSelect.addEventListener('change',()=>{
  document.documentElement.dataset.theme=themeSelect.value;
  try{localStorage.setItem('learning-demo-theme',themeSelect.value)}catch(error){}
  announce('主题已切换');
});
new MutationObserver(()=>{const want=themeSelect.value;if(document.documentElement.dataset.theme!==want)document.documentElement.dataset.theme=want}).observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']});

renderList();
loadVersions().then(list=>{
  items=list;render();
  const deepId=new URLSearchParams(location.search).get('id');
  if(deepId){
    const target=versions.find(v=>String(v.id)===deepId);
    if(target){
      selectVersion(target.id);
      const active=document.querySelector('.version-item.active');
      if(active)active.scrollIntoView({block:'center'});
    }
  }
});
if(window.WB_SYNC)window.WB_SYNC.pull().then(()=>{items=loadItems();state.reviewed=loadReviewed();render()});
})();
