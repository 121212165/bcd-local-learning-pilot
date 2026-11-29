(function(){
  var items=[
    ['今日','workbench-demo.html','◷','workbench'],
    ['课程与资料','library.html','▤','library'],
    ['自测','quiz.html','◇','quiz'],
    ['错题本','wrongbook.html','↺','wrongbook'],
    ['复习单','review.html','▣','review'],
    ['版本管理','versions-demo.html','▤','versions'],
    ['搜索资料','search.html','⌕','search'],
    ['设置','settings.html','S','settings']
  ];

  function links(list,active){
    return list.map(function(item){
      var on=item[3]===active;
      return '<a href="'+item[1]+'"'+(on?' class="active" aria-current="page"':'')+'><span class="ico">'+item[2]+'</span>'+item[0]+'</a>';
    }).join('');
  }

  window.WB_NAV={mount:function(options){
    var active=(options&&options.active)||'';
    var side=document.getElementById('appSide');
    if(side&&!side.children.length){
      side.className='side';
      side.innerHTML='<a class="brand" href="workbench-demo.html"><span class="mark">知</span><span>学习工作台</span></a>'+
        '<div><div class="nav-label">学习空间</div><nav class="nav" aria-label="学习空间">'+links(items.slice(0,5),active)+'</nav></div>'+
        '<div><div class="nav-label">整理</div><nav class="nav" aria-label="整理">'+links(items.slice(5),active)+'</nav></div>'+
        '<div class="side-foot">本机学习空间<br>进度自动保存 · 不用打卡</div>';
    }
    var mobile=document.getElementById('appMobile');
    if(mobile){
      mobile.className='mobile-nav';
      mobile.innerHTML=links([items[0],items[1],items[2],items[4],items[7]],active);
    }
    if(!document.getElementById('themeSelect')){
      var top=document.querySelector('.top-actions,.top-right,.topbar,.top');
      if(top){
        var select=document.createElement('select');
        select.id='themeSelect';select.className='theme-select';select.setAttribute('aria-label','选择界面样式');
        [['sage','书页绿'],['blue','静谧蓝'],['rose','暖沙粉']].forEach(function(option){
          var node=document.createElement('option');node.value=option[0];node.textContent=option[1];select.append(node);
        });
        top.append(select);
      }
    }
    if(window.WB_AUTH&&window.WB_AUTH.mountAccount) window.WB_AUTH.mountAccount();
  }};

  document.addEventListener('DOMContentLoaded',function(){
    window.WB_NAV.mount({active:document.body.dataset.page});
  });
})();
