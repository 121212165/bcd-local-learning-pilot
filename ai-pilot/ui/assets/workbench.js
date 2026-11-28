(()=>{'use strict';const toast=document.getElementById('toast');let timer;function notify(message){toast.textContent=message;toast.classList.add('show');clearTimeout(timer);timer=setTimeout(()=>toast.classList.remove('show'),2600)}document.querySelectorAll('[data-toast]').forEach(button=>button.addEventListener('click',()=>notify(button.dataset.toast)));document.getElementById('continueBtn').addEventListener('click',()=>{const btn=document.getElementById('continueBtn');location.href=btn.dataset.href||'quiz.html?subject=pharm'});const searchBtn=document.getElementById('searchBtn');if(searchBtn)searchBtn.addEventListener('click',()=>{location.href='search.html'});const themeSelect=document.getElementById('themeSelect');let savedTheme='sage';try{savedTheme=localStorage.getItem('learning-demo-theme');if(!['sage','blue','rose'].includes(savedTheme))savedTheme='sage'}catch(error){savedTheme='sage'}document.documentElement.dataset.theme=savedTheme;themeSelect.value=savedTheme;themeSelect.addEventListener('change',()=>{document.documentElement.dataset.theme=themeSelect.value;try{localStorage.setItem('learning-demo-theme',themeSelect.value)}catch(error){}});new MutationObserver(()=>{const want=themeSelect.value;if(document.documentElement.dataset.theme!==want)document.documentElement.dataset.theme=want}).observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']});document.addEventListener('keydown',event=>{if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='k'){event.preventDefault();location.href='search.html'}});const joinedList=document.getElementById('joinedList'),joinedEmpty=document.getElementById('joinedEmpty');async function loadVersions(){try{const response=await fetch('/api/versions',{headers:{'Accept':'application/json'}});if(!response.ok)throw new Error('api_unavailable');const data=await response.json();const list=Array.isArray(data&&data.items)?data.items:[];return list.map(item=>({version:item.version,title:item.title,addedAt:item.created_at}))}catch(error){let items=[];try{items=JSON.parse(localStorage.getItem('learning-workbench-items')||'[]')}catch(error){items=[]}return Array.isArray(items)?items:[]}}async function renderJoined(){const items=await loadVersions();joinedList.textContent='';if(!items.length){joinedList.hidden=true;joinedEmpty.hidden=false;joinedEmpty.textContent='还没有从版本管理加入的版本。打开版本管理，选择版本后点「加入学习工作台」。';return}joinedEmpty.hidden=true;joinedList.hidden=false;items.slice().reverse().forEach(item=>{const li=document.createElement('li');const name=document.createElement('b');name.textContent=(item.version||'版本')+' · '+(item.title||'未命名版本');const meta=document.createElement('small');const when=item.addedAt?new Date(item.addedAt):null;meta.textContent=when&&!isNaN(when)?'加入于 '+when.toLocaleString('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'}):'本机记录';li.append(name,meta);joinedList.append(li)})}renderJoined();window.addEventListener('storage',event=>{if(event.key==='learning-workbench-items')renderJoined()});window.addEventListener('focus',renderJoined);document.addEventListener('visibilitychange',()=>{if(!document.hidden)renderJoined()})})();


(()=>{
'use strict';
const store=window.WB_STORE;
if(!store)return;
const subjects=window.WB_DATA.subjects;
const WEEK=['星期日','星期一','星期二','星期三','星期四','星期五','星期六'];
const now=new Date();
document.getElementById('todayDate').textContent=now.getFullYear()+' 年 '+(now.getMonth()+1)+' 月 '+now.getDate()+' 日　·　'+WEEK[now.getDay()];

const all=store.overall();
document.getElementById('statAnswered').textContent=all.answered;
document.getElementById('statAccuracy').textContent=all.accuracy+'%';
document.getElementById('statWrong').textContent=all.wrong;
document.getElementById('statToday').textContent=all.today;

const last=store.lastAnswer();
if(last){
  const subject=store.subjectById(last.subject);
  const found=store.questionById(last.qid);
  if(subject&&found){
    document.getElementById('continueEyebrow').textContent='继续上次 · '+(subject.short||subject.name);
    document.getElementById('continueTitle').textContent=subject.name+' · '+found.question.chapter;
    document.getElementById('continueMeta').textContent='上次做到「'+found.question.chapter+'」，接着往下做一组。';
    const next=store.nextQuestionId(last.subject)||last.qid;
    const btn=document.getElementById('continueBtn');
    btn.dataset.href='quiz.html?subject='+encodeURIComponent(last.subject)+'&q='+encodeURIComponent(next);
    btn.innerHTML='继续学习 <span aria-hidden="true">→</span>';
  }
}

document.getElementById('subjectGrid').innerHTML=subjects.map(subject=>{
  const p=store.progressOf(subject.id);
  const chapters=subject.chapters.length;
  return '<article class="card subject">'+
    '<div class="subject-top"><h3>'+subject.name+'</h3><small>'+(p.done?'已答 '+p.done+' 题':'尚未开始')+'</small></div>'+
    '<p>'+subject.intro+'</p>'+
    '<div class="progress"><i style="width:'+p.percent+'%"></i></div>'+
    '<div class="subject-foot"><span>已答 '+p.done+' / '+p.total+' 题</span><span>'+p.percent+'%</span></div>'+
    '<a class="assist-link" style="margin-top:10px;display:inline-block" href="library.html?subject='+subject.id+'">'+chapters+' 个章节 · 查看资料 →</a>'+
  '</article>';
}).join('');

const rows=store.recentAnswers(3);
if(rows.length){
  document.getElementById('recentRows').innerHTML=rows.map(row=>{
    const when=new Date(row.ts).toLocaleString('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'});
    return '<div class="recent-row"><div class="book">'+(row.correct?'✓':'✗')+'</div>'+
      '<div><b>'+row.subjectName+' · '+row.chapter+'</b><small>'+(row.correct?'答对':'答错')+'　·　'+when+'</small></div>'+
      '<a class="assist-link" href="quiz.html?subject='+encodeURIComponent(row.subject)+'&q='+encodeURIComponent(row.qid)+'">重做</a></div>';
  }).join('');
}

document.getElementById('limitsBox').innerHTML='<h2 id="limitsTitle">当前能力与边界</h2><ul class="limits-list">'+
  [['已实现','课程资料：三门课 14 个章节的结构化知识点，支持搜索与跳转自测'],
   ['已实现','自测与错题：答题即时判分，错题自动进入错题本，可标记已掌握'],
   ['已实现','复习单：按科目与章节汇总错题，可隐藏解析并打印'],
   ['已实现','搜索资料：全站搜索课程、题目、错题与页面入口'],
   ['已实现','版本管理：Supabase 匿名只读，版本可加入本机学习工作台'],
   ['部分','学习助手：合成模式可用；BYOK 直连需自备 Key 并人工确认'],
   ['未实现','账户与登录：进度、错题与审核状态只在本机浏览器，换设备不保留'],
   ['未实现','云端写入：匿名只能读 Supabase，提交版本需登录（下一版）']]
  .map(item=>'<li><span class="limits-tag">'+item[0]+'</span><span>'+item[1]+'</span></li>').join('')+
  '</ul><p class="limits-foot">学习进度、错题与审核状态仅保存在本机浏览器。</p>';
if(window.WB_SYNC)window.WB_SYNC.pull().then(()=>location.reload());
})();
