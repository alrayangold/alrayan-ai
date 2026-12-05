(function(){
"use strict";
var KEY="alr_tour_v1";
function cur(){var p=location.pathname||"/";p=p.replace(/\.html$/,"");if(p.length>1&&p.charAt(p.length-1)==="/")p=p.slice(0,-1);return p||"/";}
var STEPS=[
 {page:"/",title:"أهلاً بيك في الريان AI 👋",text:"جولة سريعة في دقيقة — هنشوف كل حاجة الموقع بيعملها. تقدر تتخطى في أي وقت."},
 {page:"/",sel:"#t",title:"اتكلم مع الريان",text:"اكتب أي حاجة هنا: سؤال، فكرة، طلب… وهو بيرد عليك بالمصري."},
 {page:"/",sel:"#mic",title:"بصوتك كمان",text:"🎤 تسجيل صوتي، و🎙️ محادثة صوتية متواصلة — اتكلم وهو يرد عليك بصوته."},
 {page:"/",sel:"#plus",title:"كل الأدوات في زرار واحد",text:"＋ بيفتح: صورة من وصف، فيديو، موقع، تعديل صور وفيديو، تحليل صورة، ونطق."},
 {page:"/",sel:"#topbars",title:"اختصارات سريعة",text:"بحث ويب، جدولة مهمة، ألعاب، أدوات بايثون، وفيديو تيك توك — كله من هنا."},
 {page:"/",sel:"#moreb",open:"moreb",title:"المزيد ⋯",text:"من هنا: مكتبتك بكل اللي عملته، لوحتك، والتطبيق."},
 {page:"/games",title:"🎮 صانع الألعاب",text:"تعمل لعبة من وصف بسيط وتلعبها هنا على طول."},
 {page:"/games",sel:"#d",title:"اوصف لعبتك",text:"اكتب اللعبة اللي في دماغك — صاروخ، تحديات، نقاط… والريان يكتبها."},
 {page:"/games",sel:"#m2d",title:"2D ولا 3D؟",text:"اختار نوع اللعبة، دوس «اعمل اللعبة»، والعبها هنا على طول."},
 {page:"/library",title:"📚 مكتبتك",text:"كل صورة وفيديو عملتهم محفوظين هنا — ترجع لهم في أي وقت."},
 {page:"/library",sel:"#vidsH",title:"فيديوهاتك",text:"اضغط على أي فيديو تشغله أو تنزّله."},
 {page:"/py",title:"🐍 أدوات بايثون",text:"آخر محطة: اعمل أداة بايثون من وصف بسيط وشغّلها في المتصفح."},
 {page:"/py",sel:"#d",title:"اوصف الأداة",text:"زي «حاسبة أقساط» أو «حاسبة سن» — والريان يكتبهالك بايثون 3."},
 {page:"/py",sel:"#term",title:"شغّلها هنا",text:"دوس «شغّل الأداة» — بتشتغل في بيئة معزولة آمنة. وإجابات أي أسئلة بتتكتب في الخانة اللي تحتها."},
 {page:"/py",sel:"#dl",title:"ونزّلها كمان",text:"تقدر تنزّل الكود كملف .py وتشغله في Pydroid أو أي مكان.",last:true}
];
function get(){try{var v=JSON.parse(localStorage.getItem(KEY)||"null");return (v&&typeof v.i==="number"&&v.on)?v:null;}catch(e){return null;}}
function set(i){try{localStorage.setItem(KEY,JSON.stringify({i:i,on:1}));}catch(e){}}
function clear(){try{localStorage.removeItem(KEY);}catch(e){}}
var ov=null,ring=null,card=null;
function kill(){if(ov&&ov.parentNode)ov.parentNode.removeChild(ov);if(ring&&ring.parentNode)ring.parentNode.removeChild(ring);if(card&&card.parentNode)card.parentNode.removeChild(card);ov=ring=card=null;var b=document.getElementById("tr-btn");if(b){b.style.display="";}else{pill();}}
function btn(label,bg,fg,fn){var b=document.createElement("button");b.type="button";b.textContent=label;b.style.cssText="border:0;border-radius:10px;padding:10px 14px;font-size:14px;font-weight:bold;font-family:inherit;cursor:pointer;background:"+bg+";color:"+fg+";white-space:nowrap";b.onclick=function(e){e.preventDefault();e.stopPropagation();fn();};return b;}
function render(i){
  kill();
  var s=STEPS[i];
  if(!s){clear();return;}
  if(s.open){var t=document.getElementById(s.open);if(t){try{t.click();}catch(e){}}}
  var pill=document.getElementById("tr-btn");if(pill)pill.style.display="none";
  ov=document.createElement("div");
  ov.style.cssText="position:fixed;inset:0;z-index:9998;background:rgba(0,0,0,.45);pointer-events:none";
  document.body.appendChild(ov);
  var target=s.sel?document.querySelector(s.sel):null;
  var rect=null;
  if(target){try{target.scrollIntoView({block:"center",behavior:"smooth"});}catch(e){}rect=target.getBoundingClientRect();if(rect.width<4||rect.height<4)rect=null;}
  if(rect){
    ring=document.createElement("div");
    var pad=6;
    ring.style.cssText="position:fixed;z-index:9997;pointer-events:none;border-radius:12px;border:2px solid #f5c542;box-shadow:0 0 0 9999px rgba(0,0,0,.55);left:"+(rect.left-pad)+"px;top:"+(rect.top-pad)+"px;width:"+(rect.width+pad*2)+"px;height:"+(rect.height+pad*2)+"px";
    document.body.appendChild(ring);
  }
  card=document.createElement("div");
  card.setAttribute("dir","rtl");
  var low=rect?(rect.top+rect.height/2)>window.innerHeight/2:false;
  card.style.cssText="position:fixed;z-index:9999;left:10px;right:10px;"+(low?"top:12px":"bottom:14px")+";max-width:520px;margin:0 auto;background:#14171d;color:#eee;border:1px solid #f5c542;border-radius:14px;padding:14px 14px 12px;box-shadow:0 10px 30px rgba(0,0,0,.6);font-family:inherit;text-align:right;direction:rtl";
  var h=document.createElement("div");h.textContent=s.title;h.style.cssText="font-weight:bold;color:#f5c542;font-size:16px;margin-bottom:6px";
  var p=document.createElement("div");p.textContent=s.text;p.style.cssText="font-size:14px;line-height:1.8;color:#ddd";
  var row=document.createElement("div");row.style.cssText="display:flex;gap:8px;align-items:center;margin-top:12px;flex-wrap:wrap";
  var cnt=document.createElement("span");cnt.textContent="خطوة "+(i+1)+" من "+STEPS.length;cnt.style.cssText="font-size:12px;color:#8b93a1;flex:1";
  row.appendChild(cnt);
  if(s.last){
    row.appendChild(btn("🔁 إعادة الجولة","#2b2f3a","#eee",function(){set(0);if(cur()!=="/"){location.href="/";}else{render(0);}}));
    row.appendChild(btn("خلصت ✓","#f5c542","#111",function(){clear();kill();}));
  }else{
    row.appendChild(btn("تخطي","#2b2f3a","#eee",function(){clear();kill();}));
    row.appendChild(btn("التالي ←","#f5c542","#111",function(){
      var n=i+1;
      if(!STEPS[n]){clear();kill();return;}
      set(n);
      if(STEPS[n].page!==cur()){location.href=STEPS[n].page;}else{render(n);}
    }));
  }
  card.appendChild(h);card.appendChild(p);card.appendChild(row);
  document.body.appendChild(card);
}
function pill(){
  if(document.getElementById("tr-btn"))return;
  var b=document.createElement("button");
  b.type="button";b.id="tr-btn";b.textContent="🎓 جولة";
  b.setAttribute("aria-label","جولة تعليمية في الموقع");
  b.style.cssText="position:fixed;z-index:9996;left:8px;bottom:82px;border:1px solid #f5c542;background:rgba(20,23,29,.92);color:#f5c542;border-radius:20px;padding:8px 14px;font-size:13px;font-weight:bold;font-family:inherit;box-shadow:0 4px 14px rgba(0,0,0,.4);cursor:pointer";
  b.onclick=function(e){e.preventDefault();e.stopPropagation();var g=get();if(g&&STEPS[g.i]&&STEPS[g.i].page===cur()){render(g.i);}else{set(0);if(cur()!=="/"){location.href="/";}else{render(0);}}};
  document.body.appendChild(b);
}
function boot(){
  var g=get();
  if(g){
    var s=STEPS[g.i];
    if(s&&s.page===cur()){render(g.i);return;}
    if(s&&s.page!==cur()){clear();}
  }
  pill();
}
if(document.readyState==="loading"){document.addEventListener("DOMContentLoaded",boot);}else{boot();}
})();
/* عداد المستخدمين الحقيقي — دايرة بتلف والرقم جواها (بيقرأ /account?pub=users: رقم بس) */
(function(){
  "use strict";
  var lastN=0,last=0;
  function css(){
    if(document.getElementById("ucount-css")) return;
    var st=document.createElement("style");
    st.id="ucount-css";
    st.textContent="#ucount{display:inline-flex;flex-direction:column;align-items:center;gap:10px;margin:22px auto 8px}"+
      "#ucount .ucr{position:relative;width:158px;height:158px;border-radius:50%;display:grid;place-items:center;background:conic-gradient(from 0deg,#f5c542,rgba(245,197,66,.10) 45%,#f5c542);animation:ucspin 5.5s linear infinite;box-shadow:0 0 34px rgba(245,197,66,.28)}"+
      "#ucount .uci{width:140px;height:140px;border-radius:50%;background:radial-gradient(circle at 50% 30%,#1b1e26,#12141a 70%);display:grid;place-items:center;animation:ucspinr 5.5s linear infinite}"+
      "#ucount .ucn{font-size:44px;font-weight:900;color:#ffdf8e;line-height:1;font-family:inherit;text-shadow:0 0 18px rgba(245,197,66,.35)}"+
      "#ucount .ucl{font-size:14px;color:#ffdf8e;font-weight:700}"+
      "@keyframes ucspin{to{transform:rotate(360deg)}}"+
      "@keyframes ucspinr{to{transform:rotate(-360deg)}}"+
      "@media (prefers-reduced-motion:reduce){#ucount .ucr,#ucount .uci{animation:none}}";
    document.head.appendChild(st);
  }
  function paint(n){
    var hero=document.getElementById("hero");
    if(!hero) return;
    css();
    var el=document.getElementById("ucount");
    if(!el){
      el=document.createElement("div"); el.id="ucount";
      el.setAttribute("role","img");
      var anchor=hero.querySelector(".chips")||document.getElementById("hbtn");
      if(anchor&&anchor.parentNode===hero){hero.insertBefore(el,anchor);}else{hero.appendChild(el);}
    }
    var txt=n.toLocaleString("ar-EG");
    el.setAttribute("aria-label","انضم لـ "+txt+" مستخدم");
    el.innerHTML='<div class="ucr"><div class="uci"><span class="ucn">'+txt+'</span></div></div><span class="ucl">مستخدم انضم للريان</span>';
  }
  function load(){
    if(!document.getElementById("hero")) return;
    var now=Date.now(), el=document.getElementById("ucount");
    if(el&&el.innerHTML&&now-last<20000) return;
    if(!el&&lastN>0){paint(lastN);}
    last=now;
    fetch("/account?pub=users",{credentials:"same-origin"}).then(function(r){return r.json();}).then(function(d){
      var n=parseInt(d&&d.users,10);
      if(n>0){lastN=n;paint(n);}
    }).catch(function(){});
  }
  var t=null;
  function schedule(){ if(t) return; t=setTimeout(function(){ t=null; load(); },600); }
  if(document.readyState==="loading"){document.addEventListener("DOMContentLoaded",load);}else{load();}
  try{ new MutationObserver(schedule).observe(document.body,{childList:true,subtree:true}); }catch(e){}
  setInterval(load,120000);
})();

/* ---- صاحب القرآن: entry points (menu + tools) ---- */
(function(){
  function add(){
    try{
      var bars=document.getElementById("topbars");
      if(bars&&!document.getElementById("qbar")){
        var b=document.createElement("button");
        b.type="button"; b.id="qbar";
        b.innerHTML='<span class="ic">📖</span><span class="tx"><b>صاحب القرآن</b><small>تلاوة وحفظ ومراجعة وتسميع مع تصحيح الأخطاء</small></span><span class="chev">‹</span>';
        b.onclick=function(){location.href="/quran.html";};
        var tls=document.getElementById("tlsbar");
        if(tls&&tls.parentNode===bars){bars.insertBefore(b,tls);}else{bars.appendChild(b);}
      }
      var tools=document.getElementById("tools");
      if(tools&&!document.getElementById("qtool")){
        var a=document.createElement("a");
        a.id="qtool"; a.href="/quran.html"; a.textContent="📖 صاحب القرآن";
        var bld=document.getElementById("bld");
        if(bld&&bld.parentNode===tools){tools.insertBefore(a,bld);}else{tools.appendChild(a);}
      }
      var more=document.getElementById("more");
      if(more&&!document.getElementById("qmore")){
        var m=document.createElement("a");
        m.id="qmore"; m.href="/quran.html"; m.textContent="📖 صاحب القرآن";
        var dash=document.getElementById("dashbtn");
        if(dash&&dash.parentNode===more){more.insertBefore(m,dash.nextSibling);}else{more.appendChild(m);}
      }
    }catch(e){}
  }
  if(document.readyState==="loading"){document.addEventListener("DOMContentLoaded",add);}else{add();}
  setTimeout(add,1200);
})();

/* ---- المساعد الشخصي: entry points ---- */
(function(){
  function add(){
    try{
      var bars=document.getElementById("topbars");
      if(bars&&!document.getElementById("abar")){
        var b=document.createElement("button");
        b.type="button"; b.id="abar";
        b.innerHTML='<span class="ic">🤖</span><span class="tx"><b>مساعدي الشخصي</b><small>شات بيفتكرك ويشغّل أدوات الموقع</small></span><span class="chev">‹</span>';
        b.onclick=function(){location.href="/assistant.html";};
        var q=document.getElementById("qbar");
        if(q&&q.parentNode===bars){bars.insertBefore(b,q);}else{bars.appendChild(b);}
      }
      var tools=document.getElementById("tools");
      if(tools&&!document.getElementById("atool")){
        var a=document.createElement("a");
        a.id="atool"; a.href="/assistant.html"; a.textContent="🤖 مساعدي الشخصي";
        var qt=document.getElementById("qtool");
        if(qt&&qt.parentNode===tools){tools.insertBefore(a,qt);}else{tools.appendChild(a);}
      }
      var more=document.getElementById("more");
      if(more&&!document.getElementById("amore")){
        var m=document.createElement("a");
        m.id="amore"; m.href="/assistant.html"; m.textContent="🤖 مساعدي الشخصي";
        var qm=document.getElementById("qmore");
        if(qm&&qm.parentNode===more){more.insertBefore(m,qm);}else{more.appendChild(m);}
      }
    }catch(e){}
  }
  if(document.readyState==="loading"){document.addEventListener("DOMContentLoaded",add);}else{add();}
  setTimeout(add,1300);
})();

/* Python learning entry points */
(function(){
  function add(){
    if(location.pathname.replace(/\/$/, "")==="/topup") return;
    var bars=document.getElementById("topbars");
    if(bars&&!document.getElementById("learnbar")){
      var style=document.createElement("style");style.textContent="#learnbar{flex:0 0 auto!important;min-width:146px!important;width:auto!important;display:flex!important;align-items:center!important;justify-content:center!important;gap:6px!important;padding:10px!important}#learnbar .tx{display:block!important}#learnbar .tx b{display:block!important;font-size:14px!important;white-space:nowrap!important}#learnbar .tx small,#learnbar .chev{display:none!important}";document.head.appendChild(style);
      var b=document.createElement("button");b.type="button";b.id="learnbar";
      b.innerHTML='<span class="ic">🎓</span><span class="tx"><b>تعلّم بايثون</b><small>ابدأ من الصفر، شرح خطوة بخطوة وتدريبات وشهادات</small></span><span class="chev">‹</span>';
      b.onclick=function(){location.href="/learn.html";};
      b.style.cssText="width:100%!important;min-height:44px!important;margin:8px 0!important;background:#f5c542!important;color:#17130b!important;border:0!important;border-radius:12px!important;cursor:pointer!important";bars.parentNode.insertBefore(b,bars);
    }
    [["tools","learntool"],["more","learnmore"]].forEach(function(pair){
      var host=document.getElementById(pair[0]);if(!host||document.getElementById(pair[1]))return;
      var a=document.createElement("a");a.id=pair[1];a.href="/learn.html";a.textContent="🎓 تعلّم بايثون";host.insertBefore(a,host.firstChild);
    });
  }
  if(document.readyState==="loading"){document.addEventListener("DOMContentLoaded",add);}else{add();}
  setTimeout(add,1400);
})();

/* Consistent RTL tool shortcut cards */
(function(){
 if(!document.getElementById("topbars"))return;
 var st=document.createElement("style");
 st.textContent="#topbars{display:flex!important;flex-wrap:nowrap!important;gap:10px!important;overflow-x:auto!important;overflow-y:hidden!important;direction:rtl!important;align-items:stretch!important;padding:8px 12px 12px!important;scroll-snap-type:x proximity;-webkit-overflow-scrolling:touch;scrollbar-width:thin;width:100%!important;max-width:100%!important}#topbars>button{flex:0 0 132px!important;width:132px!important;min-width:132px!important;max-width:132px!important;height:82px!important;padding:10px 6px!important;border-radius:14px!important;display:flex!important;flex-direction:column!important;align-items:center!important;justify-content:center!important;gap:8px!important;background:#171a21!important;color:#f4e5b7!important;border:1px solid #52462c!important;scroll-snap-align:start;overflow:hidden!important}#topbars>button .ic{display:block!important;flex:none!important;width:auto!important;height:auto!important;font-size:24px!important;line-height:1!important}#topbars>button .tx{display:block!important;flex:none!important;width:100%!important;min-width:0!important;text-align:center!important}#topbars>button .tx b{display:block!important;font-size:13px!important;line-height:1.4!important;white-space:nowrap!important;color:#f4e5b7!important;overflow:hidden!important;text-overflow:ellipsis!important}#topbars>button .tx small,#topbars>button .chev{display:none!important}";
 document.head.appendChild(st);
})();

/* fit header, learn bar and shortcut row inside the phone viewport */
(function(){
 var st=document.createElement("style");
 st.textContent="@media (max-width:640px){body>#top,body>#learnbar,#topbars{width:auto!important;max-width:calc(100% - 16px)!important;margin-left:8px!important;margin-right:8px!important;align-self:stretch!important;box-sizing:border-box!important}#topbars{margin-left:0!important;margin-right:0!important;max-width:100%!important;padding:8px 8px 12px!important}}";
 document.head.appendChild(st);
})();
