'use strict'
// 问卷只在用户最后确认时发出一次。试填模式不调用答题接口。
const offlineNode=document.getElementById('offlineSurvey')
const offlineSet=offlineNode?JSON.parse(offlineNode.textContent):null
const artFor=(key)=>offlineSet?offlineSet.art[key]:'/'+key
let picks=[],atQuestion=0,showingReview=false,sending=false,fromReview=false
const nextIcon='<svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 12h16m-6-6 6 6-6 6"/></svg>'
const tickIcon='<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="m3 8 3.2 3.2L13 4.8"/></svg>'
async function openPreview(code){
  let data
  if(offlineSet){
    const course=offlineSet.courses[code]
    if(!course)throw Error('未找到课程')
    data={...course,preview:true,scale:'likert5-v1',options:offlineSet.options,catalog:offlineSet.catalog}
  }else{
    const res=await fetch('/api/student/preview?code='+encodeURIComponent(code),{cache:'no-store'})
    data=await res.json()
    if(!res.ok)throw Error(data.detail||'请使用学院发放的个人链接')
  }
  survey=data
  if(!offlineSet)history.replaceState(null,'',location.pathname+'?preview='+encodeURIComponent(code))
  showFive()
}
function showFive(){
  picks=Array(survey.questions.length).fill('')
  atQuestion=0;showingReview=false;fromReview=false
  document.body.classList.add('ratingMode')
  document.title=survey.title+' · 课程目标自评'
  $('#mode').textContent=survey.preview?'问卷试填':survey.demo?'模拟试用':'学生自评'
  const old=document.querySelector('.responseCard>header')
  old.hidden=true
  area.removeAttribute('aria-live')
  const tennis=survey.title.includes('乒乓球')
  area.innerHTML=`<aside class="rateSide">
    <div class="rateArt ${tennis?'ping':''}">
      <div class="rateSubject"><span>课程目标匿名自评</span><h1>${e(survey.title)}</h1>
      <small>${e(survey.code)}　·　${picks.length} 个目标</small></div>
      <img src="${artFor(tennis?'table-tennis.webp':'athletics-small.webp')}" alt="">
    </div>
    ${survey.preview?`<label class="demoSelect">试填课程<select id="rateCourse" aria-label="选择试填课程">${survey.catalog.map(o=>`<option value="${e(o.code)}" ${o.code===survey.code?'selected':''}>${e(o.title)}</option>`).join('')}</select></label>`:
     `<div class="rateClass"><strong>${e(survey.class_name)}</strong><span>${e(survey.term)}</span><span>任课教师　${e(survey.teacher_name)}</span></div>`}
    <div class="rateSteps" id="steps"></div>
    <p class="sideHint">${survey.preview?'仅供试填。选择不会保存，也不会进入班级统计。':'匿名填写，无需姓名、学号。系统只统计各选项人数，不保存个人答卷。'}</p>
    ${survey.preview&&trialClasses[survey.code]?`<button type="button" class="viewExample" id="viewExample">查看班级试算示例 ${nextIcon}</button>`:''}
    </aside><section id="rateMain"  aria-label="五级自评问卷"></section>`
  $('.responseFoot').textContent=survey.preview?'所有课程均可试填，切换课程会重新开始。':'学生自评用于课程目标达成度分析，不改变你的个人成绩。'
  renderQuestion(false)
  window.scrollTo(0,0)
}
function progressFive(){
  const answered=picks.filter(Boolean).length
  $('#steps').innerHTML=`<div class="rateStepsTitle"><b>答题进度</b><span aria-live="polite">已选 ${answered} / ${picks.length}</span></div>
    <div class="segments" aria-hidden="true">${picks.map(v=>`<i class="${v?'filled':''}"></i>`).join('')}</div>
    <nav class="stepLinks" aria-label="跳至课程目标">${survey.questions.map((q,i)=>
      `<button type="button" data-goto="${i}" ${sending?'disabled':''} class="${picks[i]?'answered':''}" ${!showingReview&&atQuestion===i?'aria-current="step"':''}><span>${q.label}</span>${e(q.topic)}${picks[i]?tickIcon:''}</button>`).join('')}</nav>`
}
function renderQuestion(focus=true){
  if($('#viewExample'))$('#viewExample').hidden=false
  const i=atQuestion,q=survey.questions[i],last=i===picks.length-1
  showingReview=false
  progressFive()
  $('#rateMain').innerHTML=`<form id="rateForm">
    <div class="questionTop"><span>第 ${i+1} 题 / 共 ${picks.length} 题</span><span>单选</span></div>
    <h2 tabindex="-1" id="qFocus">${e(q.topic)}</h2>
    <fieldset class="rateOptions"><legend>${e(q.title)}</legend>
    <div class="rateButtons">${survey.options.map(o=>`<label class="level"><input type="radio" name="degree" value="${o.key}" ${picks[i]===o.key?'checked':''} required>
      <span class="levelKey">${o.key}</span><span>${e(o.label)}</span><span class="levelCheck">${tickIcon}</span></label>`).join('')}</div></fieldset>
    <details class="goalSource"><summary>查看大纲原文</summary><p>${e(q.detail)}</p></details>
    <div class="rateFooter">${i>0?'<button type="button" data-prev>上一题</button>':'<small>请选择最符合你情况的一项</small>'}
    <button type="submit" class="btn primary" id="nextGoal" ${picks[i]?'':'disabled'}>${fromReview?'返回核对':last?'核对答案':'下一题'} ${nextIcon}</button></div>
    </form>`
  if(focus)focusFive()
}
function focusFive(){
  $('#qFocus')?.focus({preventScroll:true})
  if(window.innerWidth<761)window.scrollTo(0,0)
}
function reviewFive(){
  const empty=picks.indexOf('')
  if(empty!==-1){atQuestion=empty;fromReview=false;renderQuestion();return}
  showingReview=true;fromReview=false;progressFive()
  $('#rateMain').innerHTML=`<div class="questionTop"><span>已完成全部 ${picks.length} 题</span></div><h2 tabindex="-1" id="qFocus">核对你的选择</h2>
  <p class="reviewHint">点击任一题可修改。${survey.preview?'完成试填后可查看赋值。':survey.shared?'请核对班级，每人只填一次。本浏览器会保存本轮匿名提交标记，提交后无法更改。':'提交后无法更改，同一评价码只能使用一次。'}</p>
  <div class="checkList">${survey.questions.map((q,i)=>{
    const o=survey.options.find(option=>option.key===picks[i])
    return `<button type="button" data-goto="${i}"><span><small>${q.label}　</small>${e(q.topic)}</span><b>${o.key}　${e(o.label)}</b>${nextIcon}</button>`
  }).join('')}</div>
  <p class="reviewHint">${survey.preview?'试填不会保存结果。':'系统仅统计每个目标各档人数，结果用于课程目标达成度分析，不改变个人成绩。'}</p>
  ${msg()}<div class="rateFooter"><button type="button" data-prev>返回</button><button type="button" id="finishFive" class="btn primary">${survey.preview?'完成试填':'确认提交'} ${tickIcon}</button></div>`
  focusFive()
}
function trialDone(){
  const result=picks.map(v=>survey.options.find(o=>o.key===v))
  $('#steps').innerHTML=''
  $('#rateMain').innerHTML=`<div class="questionTop"><span>模拟问卷 · 未提交</span></div><h2 id="qFocus" tabindex="-1">本次试填的选项赋值</h2>
    <div class="trialRows">${result.map((o,i)=>`<div><span>L${i+1}　${e(survey.questions[i].topic)}</span><span>${o.key}　${e(o.label)}</span><b>${o.weight.toFixed(1)}</b></div>`).join('')}</div>
    <p class="reviewHint">班级自评按每道题的有效作答比例计算。每个目标的自评值与考核值按本班设置合成，个人成绩不变。</p>
    <div class="formulaDemo">A 占比 × 1 ＋ B 占比 × 0.8 ＋ C 占比 × 0.6 ＋ D 占比 × 0.4 ＋ E 占比 × 0.2</div>
    <div class="rateFooter"><button type="button" data-recheck>查看选择</button><button type="button" id="againFive" class="btn primary">重新试填</button></div>`
  focusFive()
}
async function sendFive(){
  if(sending||!showingReview||picks.includes(''))return
  if(survey.preview){trialDone();return}
  sending=true
  area.querySelectorAll('button').forEach(n=>n.disabled=true)
  $('#finishFive').textContent='正在提交…'
  try{
    await post('answer',{ref:reference,code:ticket,choices:picks})
    ticket='';reference='';picks=[];survey=null;showingReview=false
    history.replaceState(null,'',location.pathname)
    document.body.classList.remove('ratingMode')
    area.innerHTML='<div class="replyDone"><span>✓</span><h2>评价已提交</h2><p>已计入本班匿名统计。感谢你的反馈，可以关闭页面了。</p></div>'
    window.scrollTo(0,0)
  }catch(ex){
    area.querySelectorAll('button').forEach(n=>n.disabled=false)
    $('#finishFive').textContent='确认提交'
    fail(ex)
  }finally{sending=false}
}
area.addEventListener('change',async ev=>{
  if(sending)return
  const el=ev.target
  if(el.id==='rateCourse'){
    if(picks.some(Boolean)&&!showingReview&&!confirm('切换后会清空当前试填内容，继续吗？')){el.value=survey.code;return}
    el.disabled=true
    try{await openPreview(el.value)}
    catch(ex){el.value=survey.code;el.disabled=false;$('.responseFoot').textContent=ex.message}
  }
  if(el.name==='degree'){
    picks[atQuestion]=el.value;$('#nextGoal').disabled=false;progressFive()
  }
})
area.addEventListener('click',ev=>{
  const b=ev.target.closest('button')
  if(!b||sending)return
  if(b.id==='viewExample'){if(!$('#trialPct'))classExample();return}
  if(b.dataset.goto!==undefined){fromReview=showingReview;atQuestion=Number(b.dataset.goto);renderQuestion()}
  else if(b.hasAttribute('data-prev')){atQuestion=showingReview?picks.length-1:Math.max(0,atQuestion-1);fromReview=false;renderQuestion()}
  else if(b.id==='finishFive')sendFive()
  else if(b.id==='againFive')showFive()
  else if(b.hasAttribute('data-recheck'))reviewFive()
})
area.addEventListener('submit',ev=>{
  if(ev.target.id!=='rateForm')return
  ev.preventDefault();ev.stopPropagation()
  if(!picks[atQuestion])return
  if(fromReview||atQuestion===picks.length-1||picks.every(Boolean))reviewFive()
  else {atQuestion++;renderQuestion()}
})


// 已核对的两门课模拟班数据，仅供试填时说明合成办法。
const trialClasses={
  '27D53141':{exam:[.835,.795,.825,.810],student:[.88,.80,.84,.72],weights:[15,40,25,20]},
  '27EX2120':{exam:[.77,.81,.83],student:[.76,.88,.84],weights:[35,30,35]}
}
function classExample(){
  if(!survey.preview||!trialClasses[survey.code])return
  const {exam,student,weights}=trialClasses[survey.code]
  const complete=!!$('#againFive')
  $('#viewExample').hidden=true
  const onBack=()=>{
    $('#viewExample').hidden=false
    if(complete)trialDone()
    else if(showingReview)reviewFive()
    else renderQuestion()
  }
  $('#rateMain').innerHTML=`<div class="questionTop"><span>模拟班级 · 6 人成绩，5 份有效问卷</span></div>
    <h2 tabindex="-1" id="qFocus">认证综合达成度试算</h2>
    <p class="reviewHint">拖动滑块，查看各目标及最低值的变化。这里使用固定样例，试填答案不会加入统计。</p>
    <label class="demoRange"><span id="trialShares"></span><input type="range" id="trialPct" aria-label="自评占比" min="1" max="99" step="1" value="20"></label>
    <div id="trialScores" aria-live="polite"></div>
    <p class="reviewHint">每个目标按上方比例合成，再乘大纲目标权重后求和。正式比例由管理员发布，个人总评保持不变。</p>
    <div class="rateFooter"><button type="button" id="trialReset">恢复 80% / 20%</button><button class="btn primary" type="button" id="trialBack">返回试填</button></div>`
  const range=$('#trialPct')
  const update=()=>{
    const share=Number(range.value),f=share/100
    const display=v=>(Math.round(v*1e4+1e-9)/1e4).toFixed(4)
    const total=xs=>xs.reduce((sum,v,i)=>sum+v*weights[i]/100,0)
    const combined=exam.map((v,i)=>v*(1-f)+student[i]*f),low=Math.min(...combined)
    $('#trialShares').innerHTML=`<b>考核 ${100-share}%</b><b>自评 ${share}%</b>`
    range.setAttribute('aria-valuetext',share+'%')
    $('#trialScores').innerHTML=`<div class="trialLine"><b>目标</b><b>考核</b><b>自评</b><b>综合</b></div>
    ${combined.map((v,i)=>`<div class="trialLine"><span>L${i+1} · ${weights[i]}%</span><span>${display(exam[i])}</span><span>${display(student[i])}</span><strong>${display(v)}</strong></div>`).join('')}
    <div class="trialLine sumLine"><b>大纲加权</b><span>${display(total(exam))}</span><span>${display(total(student))}</span><strong>${display(total(combined))}</strong></div>
    <p class="trialLow">综合最低值　${display(low)}　·　${combined.map((v,i)=>Math.abs(v-low)<1e-10?'L'+(i+1)+' '+e(survey.questions[i].topic):'').filter(Boolean).join('、')}</p>`
  }
  range.oninput=update
  $('#trialReset').onclick=()=>{range.value='20';update()}
  $('#trialBack').onclick=onBack
  update();focusFive()
}
