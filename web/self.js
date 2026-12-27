'use strict';
(()=>{
let db=[],period='',total=0,entry=null,submitting=false;
const scale=['完全实现','较好实现','基本实现','较差实现','完全没有实现'];
const key='ABCDE';

const screen=document.getElementById('screen');
const svg=(path,cls='')=>'<svg class="'+cls+'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+path+'</svg>';
const right=svg('<path d="M4 12h16m-6-6 6 6-6 6"/>');
const left=svg('<path d="M20 12H4m6-6-6 6 6 6"/>');
const check=svg('<path d="M5 12l4 4L19 6"/>');
const shield=svg('<path d="M12 3c2 2 6 3 9 3v6c0 5-5 8-9 10-4-2-9-5-9-10V6c3 0 7-1 9-3z"/><path d="M8.5 12l2.5 2.5 5-5"/>');
const escape=s=>String(s).replace(/[&<>"']/g,a=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[a]));
const num=i=>String(i+1).padStart(2,'0');
const fresh=()=>db.map(c=>c.questions.map(()=>-1));
let answers=[], mode='entry', current=0;

const count=i=>answers[i].filter(x=>x!==-1).length;
const all=()=>answers.reduce((n,row,i)=>n+count(i),0);
const full=i=>count(i)===db[i].questions.length;
const firstOpen=(from=0)=>{for(let k=0;k<db.length;k++){const i=(from+k)%db.length;if(!full(i))return i;}return -1;};
const pct=(x,y)=>Math.round(100*x/y);
const track=(x,y,id='')=>'<div class="track" aria-hidden="true"><span '+(id?'id="'+id+'"':'')+' style="width:'+pct(x,y)+'%"></span></div>';
function set(name,html,anchor=''){
  mode=name;
  screen.innerHTML=html;
  const heading=screen.querySelector('h1');
  heading.tabIndex=-1;
  document.title=heading.textContent+' · 体育科学学院';
  heading.focus({preventScroll:true});
  if(anchor) document.getElementById(anchor).scrollIntoView({block:'start'});
  else window.scrollTo(0,0);
}
function home(){
  let n=all();
  set('home',`<div class="head"><div><div class="eyebrow">${period}</div><h1>课程目标匿名自评</h1>
    <p class="lead">请回想本学期的学习经历，按实际情况自评。<br>每门课只填一次，不问姓名、学号或任课教师。</p></div>
    <div class="count"><div class="row"><b>已答题数</b><span><strong>${n}</strong> / ${total}</span></div>${track(n,total)}</div></div>
   <div class="grid" aria-label="本学期课程">${db.map((c,i)=>`<button class="card ${full(i)?'done':''}" type="button" data-action="course" data-id="${i}">
    <div class="row"><span class="index">${num(i)}</span><span class="state">${full(i)?check+'已答完':count(i)?'已答 '+count(i)+' / '+c.questions.length+' 题':c.questions.length+' 题'}</span></div>
    <div class="courseHeader"><h2>${c.title}</h2><span class="go">${full(i)?check:right}</span></div><p>${c.desc}</p></button>`).join('')}</div>
    <div class="foot"><div class="tip">${shield}提交前可修改，刷新页面会清空选择。</div><button type="button" class="primary" data-action="continue">${!n?'开始自评':n===total?'核对选择':'继续自评'}${right}</button></div>`);
}
function course(i){
  current=i;
  const c=db[i],len=c.questions.length;
  set('course',`<div class="subnav"><button type="button" class="back" data-action="home">${left}全部课程</button>
    <span>匿名自评　·　第 ${i+1} 门 / 共 ${db.length} 门</span></div>
    <section class="hero"><div class="heroBody"><div class="eyebrow">课程目标匿名自评</div>
    <h1>${c.title}</h1><p>${c.desc}</p>
    <div class="heroFoot">${track(count(i),len,'bar')}<b id="localProgress" aria-live="polite">已答 ${count(i)} / ${len} 题</b></div></div></section>
    <section class="sheet" aria-label="自评题目"><p class="guide">学完本课，各项目标的实现程度如何？每题单选。</p>
    ${c.questions.map((q,j)=>`<fieldset id="question-${j}"><legend><span class="n">${j+1}</span><span>${q.question}</span></legend><div class="choices">
     ${scale.map((s,k)=>`<label><input type="radio" autocomplete="off" name="q${i}_${j}" value="${k}" data-row="${j}" aria-label="${key[k]} ${s}" ${answers[i][j]===k?'checked':''}><span><em>${key[k]}</em><b>${s.slice(0,-2)}<br>实现</b></span></label>`).join('')}</div></fieldset>`).join('')}</section>
     <div class="navBtns"><button class="outline" type="button" data-action="${i===0?'home':'prev'}">${left}${i===0?'全部课程':'上一门'}</button><button class="primary" type="button" data-action="next" id="next"></button></div>`);
  screen.querySelector('.hero').style.setProperty('--art','url("'+c.art+'")');
  navLabel();
}
function navLabel(){
  const stillOpen=db.some((x,i)=>i!==current&&!full(i));
  document.getElementById('next').innerHTML=(!stillOpen?'核对选择':current<db.length-1&&!full(current+1)?'下一门':'继续未答课程')+right;
}
function advance(){
 const missing=answers[current].indexOf(-1);
 if(missing!==-1){
   const q=document.getElementById('question-'+missing);
   if(!q.classList.contains('error')){
     q.classList.add('error');
     q.insertAdjacentHTML('beforeend','<p id="warn" class="warn" role="alert">第 '+(missing+1)+' 题还没有选择，请先选一项。</p>');
     q.setAttribute('aria-describedby','warn');
   }
   q.scrollIntoView({block:'center'});
   q.querySelector('input').focus({preventScroll:true});return;
 }
 const next=firstOpen(current+1);
 if(next===-1)checkAnswers();else course(next);
}
function checkAnswers(){
  if(all()!==total){course(firstOpen());return;}
  set('review',`<div class="head"><div><div class="eyebrow">已答完 ${db.length} 门课 · ${total} 题</div><h1>核对选择</h1><p class="lead">可返回任一门课修改。确认提交后匿名码失效，无法再修改。</p></div>
  <button class="outline" type="button" data-action="home">全部课程</button></div>
  ${db.map((c,i)=>`<article class="checkcard"><div class="reviewHead"><h2>${c.title}</h2><button type="button" class="minor" data-action="course" data-id="${i}" aria-label="修改${c.title}">修改</button></div>
  <ol class="answerlist">${c.questions.map((q,j)=>`<li><span>${j+1}. ${q.question}</span><b>${key[answers[i][j]]}　${scale[answers[i][j]]}</b></li>`).join('')}</ol></article>`).join('')}
  <div class="foot"><div class="tip">${shield}只统计每道题各档人数。</div><button type="button" class="primary" data-action="finish">确认匿名提交${check}</button></div>`);
}
async function call(path,data){
 const res=await fetch('/api/student/whole/'+path,{method:'POST',credentials:'same-origin',cache:'no-store',
    headers:{'Content-Type':'application/json','X-Course-App':'1'},body:JSON.stringify(data)});
 const out=await res.json();
 if(!res.ok)throw Error(out.detail||'提交失败，请重试。');
 return out;
}
function begin(){
 entry=null;db=[];answers=[];
 set('entry',`<form id="entry" class="sheet" autocomplete="off"><div class="eyebrow">体育教育（师范）专业</div><h1>课程目标匿名自评</h1><p class="lead">用管理员发放的一次性匿名码，评价本学期的课程。全程无需姓名、学号或教师信息。</p>
  <label>匿名码<input name="ticket" maxlength="40" required autocapitalize="characters" spellcheck="false" placeholder="输入或粘贴 14 位匿名码"></label>
  <p class="warn" role="alert"></p><button type="submit" class="primary">查看课程${right}</button>
  <a href="/student.html">其他课程的旧版问卷入口</a></form>`);
 const form=document.getElementById('entry');
 form.onsubmit=async ev=>{
   ev.preventDefault();const b=form.querySelector('button');if(b.disabled)return;b.disabled=true;
   try{
     entry={ref:location.hash.slice(1),ticket:form.elements.ticket.value.trim()};
     const data=await call('check',entry);
     period=escape(data.grade)+' · '+escape(data.term);
     db=data.courses.map(c=>({title:escape(c.title),code:c.code,desc:c.questions.map(q=>escape(q.topic)).join(' · '),
         art:'/goal-'+encodeURIComponent(c.code)+'.webp',questions:c.questions.map(q=>({question:escape(q.title)}))}));
     total=db.reduce((n,c)=>n+c.questions.length,0);answers=fresh();home();
   }catch(ex){form.querySelector('.warn').textContent=ex.message;b.disabled=false;}
 };
}
async function finish(){
 if(mode!=='review'||all()!==total||submitting)return;
 submitting=true;
 const b=screen.querySelector('[data-action="finish"]');b.disabled=true;
 try{
   const map=Object.fromEntries(db.map((c,i)=>[c.code,answers[i].map(x=>key[x])]));
   const res=await call('answer',{...entry,answers:map});
   entry=null;answers=[];db=[];
   set('end',`<div class="sheet endCard">${check}<h1>已匿名提交</h1><p>共 ${res.courses} 门课程，${total} 道题。<br>本次匿名码已使用，感谢你的反馈。</p></div>`);
 }catch(ex){
   screen.querySelector('.tip').textContent=ex.message;b.disabled=false;
 }finally{submitting=false;}
}
screen.addEventListener('change',e=>{
 const input=e.target;
 if(mode!=='course'||!input.matches('input[type="radio"]'))return;
 const row=Number(input.dataset.row);
 answers[current][row]=Number(input.value);
 const field=input.closest('fieldset');
 field.classList.remove('error');field.removeAttribute('aria-describedby');field.querySelector('.warn')?.remove();
 const n=count(current),len=db[current].questions.length;
 document.getElementById('localProgress').textContent='已答 '+n+' / '+len+' 题';
 document.getElementById('bar').style.width=pct(n,len)+'%';
 navLabel();
});
document.addEventListener('click',e=>{
 const b=e.target.closest('button[data-action]');
 if(!b||b.disabled||submitting)return;
 const i=Number(b.dataset.id);
 switch(b.dataset.action){
 case 'home':home();break;
 case 'continue':if(all()===total)checkAnswers();else course(firstOpen());break;
 case 'course':course(i);break;
 case 'prev':course(Math.max(0,current-1));break;
 case 'next':advance();break;
 case 'finish':finish();break;
 }
});
window.addEventListener('pagehide',()=>{entry=null;db=[];answers=[];screen.replaceChildren()});
window.addEventListener('pageshow',e=>{if(e.persisted)begin()});
begin();
})();
