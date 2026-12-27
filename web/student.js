'use strict'
const $=s=>document.querySelector(s)
const e=s=>String(s??'').replace(/[<>&"']/g,k=>({'<':'&lt;','>':'&gt;','&':'&amp;','"':'&quot;',"'":'&#39;'}[k]))
const area=$('#answerArea')
const classLink=location.hash.startsWith('#class=')
let [reference='',ticket='']=classLink?[location.hash.slice(7),'']:location.hash.slice(1).split('.')
if(ticket)history.replaceState(null,'',location.pathname+(reference?'#'+reference:''))
let survey=null,trialMode=false
const msg=()=>'<div class="error" hidden role="alert" id="message"></div>'
function fail(ex){
  const v=$('#message')
  if(!v)return
  v.hidden=false;v.textContent=ex instanceof TypeError?'连接失败，请确认网络后重试。':ex.message
  v.scrollIntoView({block:'nearest'})
}
async function post(action,payload){
  const r=await fetch('/api/student/'+action,{method:'POST',cache:'no-store',headers:{'Content-Type':'application/json','X-Course-App':'1'},body:JSON.stringify(payload)})
  const data=await r.json()
  if(!r.ok)throw Error(data.detail||'暂时无法提交，请稍后重试。')
  return data
}
function promptCode(){
  area.innerHTML=`<h2>请输入个人评价码</h2>
    <p>收到链接或班级二维码，可直接打开或扫码。收到个人评价码，请在下方输入。无需提供姓名、学号或账号密码。</p>
    <form id="entryForm" class="stack"><label>评价码<input type="text" id="pass" autocomplete="off" autocapitalize="characters" spellcheck="false" placeholder="12 位字母和数字" maxlength="22" required></label>
      ${msg()}<button class="btn primary long">进入评价</button></form>
    <p class="muted">如果没有收到评价码，请联系学院管理员。</p>
    ${trialMode?'<a class="previewLink" href="/student.html?preview=semester">试填学期自评 · 一次评多门课</a><a class="previewLink" href="/student.html?preview=27D53141">试填五级自评 · 乒乓球等课程</a>':''}`
}
async function check(){
  survey=await post('check',{ref:reference,code:ticket});reference=survey.ref
  if(survey.scale==='likert5-v1'){showFive();return}
  $('#heading').textContent=survey.kind_name
  $('#subtitle').textContent=survey.title
  const ping=survey.title.includes('乒乓球')
  $('.responseCard .cover').classList.toggle('blue',ping)
  if(ping)$('.responseCard .cover img').src='/table-tennis.webp'
  area.innerHTML=`<div class="answerTitle"><h2>${e(survey.class_name)}</h2><p><span>${e(survey.term)}</span><span>任课教师 ${e(survey.teacher_name)}</span></p></div>
    <div class="noticeBox">${survey.kind==='goals'?'请评价自己对以下课程目标的掌握程度。此轮沿用旧版百分制。':'请根据本人上课体验评价任课教师。'}每项 0 至 100 分，分值越高表示评价越高。${survey.demo?'当前仅供模拟试用。':''}</div>
    <form id="responseForm">
      ${survey.questions.map((q,i)=>`<div class="responseQ">
        <label for="v${i}"><b>${e(q.label)}</b>${e(q.title)}</label>
        ${q.detail?`<details><summary>查看大纲原文</summary><p>${e(q.detail)}</p></details>`:''}
        <div><input id="v${i}" type="number" min="0" max="100" step="0.01" inputmode="decimal" required placeholder="0 – 100"><span> / 100 分</span></div>
      </div>`).join('')}
      <small>系统仅保存各题合计和回收份数。提交后评价码失效，不能再次填写。</small>
      ${msg()}<button class="btn primary long">提交评价</button>
    </form>`
}
document.addEventListener('submit',async ev=>{
  ev.preventDefault()
  const form=ev.target,btn=form.querySelector('button')
  if(btn.disabled)return
  btn.disabled=true;$('#message').hidden=true
  try{
    if(form.id==='entryForm'){ticket=$('#pass').value.trim();await check()}
    else if(form.id==='responseForm'){
      const scores=survey.questions.map((q,i)=>Number($('#v'+i).value))
      if(!confirm('确认提交本次评价？提交后不能修改。'))return
      await post('answer',{ref:reference,code:ticket,scores})
      ticket='';reference='';survey=null
      history.replaceState(null,'',location.pathname)
      $('#subtitle').textContent='感谢参与'
      area.innerHTML='<div class="replyDone"><span>✓</span><h2>评价已提交</h2><p>本次评价码已失效。现在可以关闭此页面。</p></div>'
      window.scrollTo(0,0)
    }
  }catch(ex){fail(ex)}finally{btn.disabled=false}
})
window.addEventListener('pageshow',ev=>{if(ev.persisted)location.reload()})
window.addEventListener('hashchange',()=>location.reload())
window.addEventListener('DOMContentLoaded',async()=>{
  try{
    if(offlineSet){await openPreview('27D53141');return}
    const status=await (await fetch('/api/status',{cache:'no-store'})).json()
    if(!status.demo&&!location.hash){location.replace('/self.html');return}
    trialMode=status.demo
    if(status.demo)$('#mode').textContent='模拟试用'
    const code=new URLSearchParams(location.search).get('preview')
    if(status.demo&&code==='semester'&&!location.hash){await termPreview();return}
    if(status.demo&&code&&!reference&&!ticket){await openPreview(code);return}
    if(status.session){
      area.innerHTML='<h2>此浏览器已登录教职工账号</h2><p>请学生在自己的手机浏览器中打开管理员发放的问卷，自行填写。</p><a href="/" class="studentLink">返回工作台</a>'
      return
    }
    if(location.hash.startsWith('#term=')){await enterTerm(location.hash.slice(6));return}
    if(classLink){
      area.innerHTML='<h2>课程目标匿名自评</h2>'+msg()
      await check()
      return
    }
    promptCode()
    if(ticket)await check()
  }catch(ex){if(!$('#message'))promptCode();fail(ex)}
})
