'use strict'
// 管理员通过开课表的学期、年级与班级核对本学期课程。发放后只读取固定快照。
const classBase='admin/class-forms'
let lastClass=''
const classLabel=f=>[f.grade||'年级待补充',f.name].join(' · ')
const classMode=f=>f.mode==='ticket'?'扫码＋匿名码':'直接扫码'
function classPanel({groups,forms}){
  const row=f=>`<div class="batchRow"><div><strong>${e(classLabel(f))}</strong>
      <small>${e(f.term)} · ${f.count} 门 · ${classMode(f)}</small></div>
    <div><b>${f.received} / ${f.capacity} 份</b>
    <small>${f.closed?(f.waiting?f.waiting+' 门待发布':f.received?'已发布':'无有效答卷'):f.received===f.capacity?'已收齐，待结束':'收集中'}</small></div>
    ${btn(f.closed?'查看结果':'分发与管理','classForm','ChevronRight','','data-id="'+f.id+'"')}</div>`
  const closed=forms.filter(f=>f.closed),active=forms.filter(f=>!f.closed)
  return `<section class="paper section batchPanel">
    <div class="between"><div class="batchHead"><span>${icon('QrCode',25)}</span><div><h2>一班一码 · 学期自评</h2>
    <p>按本学期开课表生成。学生扫一次，全学期的课程一起评。</p></div></div>
    <div class="row">${demo?'<a class="batchDemo" href="/student.html?preview=semester" target="_blank" rel="noopener">学生端试填示例 ↗</a>':''}
    ${link('刷新','surveyList','RefreshCw')}</div></div>
    ${groups.length?`<div class="batchChoose">
      <label>学期<select id="batchTerm"></select></label><label>年级<select id="batchGrade"></select></label>
      <label>教学班<select id="batchClass"></select></label>
      ${btn('核对课程','batchPlan','ChevronRight','primary','id="batchPlan"')}</div>
      <div class="batchHint" id="batchHint" aria-live="polite"></div>`:
      `<p class="batchHint">请先在「课程汇总」导入本学期开课表。${link('去配置','tab','ArrowRight','data-id="runs"')}</p>`}
    ${active.length?`<h3>正在收集<em>${active.length}</em></h3>${active.map(row).join('')}`:''}
    ${closed.length?`<details class="batchHistory"><summary>已结束的学期问卷（${closed.length}）</summary>${closed.map(row).join('')}</details>`:''}
    </section>`
}
function bindClassPanel(el,{groups}){
  if(!groups.length)return
  const period=$('#batchTerm',el),grade=$('#batchGrade',el),cl=$('#batchClass',el),btn=$('#batchPlan',el)
  const avail=g=>g.courses.filter(c=>!c.reason)
  const preferred=groups.find(g=>g.group===lastClass)||groups.find(g=>g.term===term&&(g.active||avail(g).length))||
    groups.find(g=>g.active||avail(g).length)||groups[0]
  const items=(a,key,v)=>[...new Set(a.map(g=>g[key]))].map(k=>opt(k,k||'待补充',v)).join('')
  period.innerHTML=items(groups,'term',preferred.term)
  function selectGroup(){
    const g=groups.find(k=>k.group===cl.value),rows=avail(g)
    lastClass=g.group;btn._group=g
    btn.disabled=!g.active&&!rows.length
    btn.innerHTML=(g.active?'查看本班问卷':'核对课程')+icon('ChevronRight')
    const blocked=g.courses.length-rows.length
    $('#batchHint',el).textContent=g.active?'本班正在收集，请使用已生成的二维码。':
    !g.grade?'请先到课程汇总补充年级。':!rows.length?'本班课程已有问卷、已回收或已提交。如需查看，请在下方打开已有问卷。':
      '可评价 '+rows.length+' 门 · '+rows.slice(0,4).map(c=>c.title).join('、')+(rows.length>4?' 等':'')+(blocked?'　另有 '+blocked+' 门已发起、已回收或已提交。':'')
  }
  function selectGrade(){
    const a=groups.filter(g=>g.term===period.value&&g.grade===grade.value)
    cl.innerHTML=a.map(g=>opt(g.group,g.name,g.group===preferred.group?preferred.group:null)).join('')
    selectGroup()
  }
  function selectPeriod(){
    grade.innerHTML=items(groups.filter(g=>g.term===period.value),'grade',preferred.grade)
    selectGrade()
  }
  period.onchange=selectPeriod;grade.onchange=selectGrade;cl.onchange=selectGroup
  selectPeriod()
}
function showBatchPlan(g){
  if(g.active)return openClassForm(g.active)
  const capacity=Math.max(0,...g.courses.filter(c=>!c.reason).map(c=>c.limit||0))
  const rows=g.courses.map(c=>{
    const partial=c.limit&&c.limit<capacity
    return `<div class="batchItem" data-task="${c.task}">
      <label><input type="checkbox" class="batchInclude" ${c.reason?'disabled':'checked'}><span>${e(c.title)}
      <small>${e(c.teacher)}${c.limit?' · '+c.limit+' 人':''}${c.pending?' · 权重待核定':''}</small></span></label>
      ${c.reason?'':link('查看 '+c.goals+' 题','batchQuestions','','aria-expanded="false"')}
      ${c.reason?`<small>${e(c.reason)}</small>`:`<label><input type="checkbox" class="batchOptional" ${partial?'checked':''}>允许未修读</label>`}
      </div>`
  }).join('')
  popup('核对课程并生成二维码',`<form id="createClassForm">
    <div class="anonHeading"><div><strong>${e(classLabel(g))}</strong><small>${e(g.term)}</small></div>
      <label class="batchN">班级人数<input type="number" name="capacity" min="1" max="1500" step="1" inputmode="numeric" value="${capacity||''}" required>人</label></div>
    <div class="between batchSummary"><h3 id="batchTotal"></h3><small>只有部分同学选课时，勾选「允许未修读」。</small></div>
    <div id="batchCourses">${rows}</div>
    <details class="batchWeights"><summary>自评占比 · 默认 20%，沿用同课程已设比例</summary>
    <small>其余为考核成绩占比，不改变个人成绩。同一门课各班请用相同比例。</small>
    ${g.courses.filter(c=>!c.reason).map(c=>`<label>${e(c.title)}<input data-mix="${c.task}" type="number" min="0.01" max="99.99" step="0.01" value="${c.percent}" required> %</label>`).join('')}</details>
    <fieldset class="kindGroup anonMode"><legend>如何避免重复填写</legend>
      <label><input type="radio" name="mode" value="scan" ${demo?'checked':''}><span>直接扫码<small>同一浏览器限交一次。更换设备或清除浏览器数据后可重复填写。</small></span></label>
      <label><input type="radio" name="mode" value="ticket" ${demo?'':'checked'}><span>扫码＋匿名码 · 正式统计推荐<small>每人随机领一个码，全学期只输一次。同一个码换手机也不能重复提交。</small></span></label>
    </fieldset>
    <small>发放后课程和题目固定。每个学生只提交一次，系统按课程分别统计。</small>
    ${saveBtn('生成班级二维码')}</form>`,'anonModal')
  const form=$('#createClassForm')
  form._group=g
  function sync(){
    let n=0,count=0
    for(const row of $$('.batchItem',form)){
      const c=g.courses.find(v=>v.task===+row.dataset.task)
      if(c.reason)continue
      const include=$('.batchInclude',row).checked
      const opt=$('.batchOptional',row)
      opt.disabled=!include
      const ratio=$('[data-mix="'+c.task+'"]',form)
      ratio.disabled=!include;ratio.closest('label').hidden=!include
      if(include){n++;count+=c.goals}
    }
    $('#batchTotal').textContent='已选 '+n+' 门 · '+count+' 题'
    $('button.primary',form).disabled=!n
  }
  form.addEventListener('change',sync)
  form.addEventListener('invalid',ev=>{if(ev.target.matches('[data-mix]'))$('.batchWeights',form).open=true},true)
  sync();modal.scrollTop=0
}
async function batchQuestions(button){
  const row=button.closest('.batchItem')
  let box=$('.batchPeek',row)
  if(box)box.hidden=!box.hidden
  else{
    const data=await req('admin/tasks/'+row.dataset.task+'/questions')
    if(!row.isConnected)return
    box=document.createElement('div')
    box.className='batchPeek'
    box.innerHTML=data.questions.map((q,j)=>`<p><b>${j+1}.</b> ${e(q.title)}</p>`).join('')
    row.appendChild(box)
  }
  button.setAttribute('aria-expanded',String(!box.hidden))
  button.textContent=box.hidden?'查看 '+box.children.length+' 题':'收起题目'
}
async function createClassForm(form){
  const {group,stamp}=form._group
  const courses=$$('.batchItem',form).filter(row=>$('.batchInclude',row).checked).map(row=>({
    task:+row.dataset.task,optional:$('.batchOptional',row).checked,percent:$('[data-mix="'+row.dataset.task+'"]',form).valueAsNumber
  }))
  if(!courses.length)throw Error('请至少选择一门课程。')
  const data=await req(classBase,{group,stamp,capacity:form.elements.capacity.valueAsNumber,mode:form.elements.mode.value,courses})
  if(user?.role!=='admin')return
  renderClassForm(data)
  await surveyPanel()
}

async function openClassForm(id){
  const f=await req(classBase+'/'+id)
  if(user?.role==='admin')renderClassForm(f)
}
function renderClassForm(f){
  const attr='data-id="'+f.id+'"',qr='/api/'+classBase+'/'+f.id+'/qr',coded=f.mode==='ticket'
  const waiting=f.courses.filter(c=>c.received&&!c.published),none=f.courses.filter(c=>!c.received)
  popup(f.closed?'学期自评结果':'分发与管理',`<section id="batchDetails">
    <div class="anonHeading"><div><strong>${e(classLabel(f))} · ${f.courses.length} 门</strong>
    <small>${e(f.term)} · ${classMode(f)}</small></div>
    <div class="anonNums">已收 <b>${f.received} / ${f.capacity}</b> 份</div></div>
    ${!f.closed?`<div class="batchAccess"><img alt="本班学期问卷二维码" src="${qr}">
      <div><h3>${coded?'全班扫同一个码，每人另领一个匿名码':'全班扫同一个码，一次提交所有课程'}</h3>
      <small>${coded?'下载后打印、裁开并打乱发放，不登记领用人。请勿在群内发送整份码表。':'同一浏览器限交一次。换设备、清除浏览器数据或使用无痕窗口可能重复提交。'}</small>
      <div class="row"><a class="btn primary" href="${qr}" download="${e(f.term+'_'+f.grade+'_'+f.name)}_学期自评.png">${icon('Download')}保存二维码</a>
      ${btn('复制链接','anonCopy','','','data-url="'+e(f.url)+'"')}
      ${coded?btn('下载匿名码','batchTickets','FileDown','',attr):''}</div>
      ${!entryUrl?'<small class="batchLocal">本机二维码仅限本电脑。手机请在同网试用版或校园站点生成。</small>':''}
      </div></div>`:''}
    <div class="between batchSummary"><h3>各课程回收情况</h3>${link('刷新','classForm','RefreshCw',attr)}</div>
    <div class="batchResults">${f.courses.map(c=>`<div class="batchRow"><div><strong>${e(c.title)}</strong>
      <small>${e(c.teacher)} · ${c.goals} 题 · 自评占 ${c.percent}%${c.optional?' · 允许未修读':''}</small></div>
      <b>${c.received} / ${c.capacity} 份</b>
      ${f.closed?(c.received?link(c.published?'已发布 · 查看':'待发布 · 查看','viewSurvey','ChevronRight','data-id="'+c.sid+'"'):'<small>无有效答卷</small>'):
       `<progress value="${c.received}" max="${c.capacity}"></progress>`}</div>`).join('')}</div>
    <small>${f.closed?'已结束收集，原二维码和匿名码均失效。':'收集中只显示份数。'}「未修读」与未提交不计入对应课程，也不计零分。</small>
    ${f.received&&none.length?'<p class="warning">有 '+none.length+' 门尚未收到有效答卷，将保留待评价状态。</p>':''}
    ${waiting.some(c=>c.received===1)?'<p class="warning">有课程仅收到一份评价。发布后的汇总会直接反映该学生的选择。</p>':''}
    ${err()}<div class="anonFoot"><small>${waiting.length?'发布后，各课程自动采用对应的自评汇总。':f.closed&&f.received?'已发布有有效答卷的课程。':''}</small>
    <div class="row">${f.closed?'':btn('只结束收集','batchStop','','',attr)}
      ${waiting.length?btn(f.closed?'发布课程汇总':'结束并发布','batchPublish','CheckCheck','primary',attr):f.closed?btn('完成','close','','primary'):''}</div>
    </div></section>`,'anonModal')
  $('#batchDetails')._data=f;modal.scrollTop=0
}
async function finishClassForm(publish){
  const f=$('#batchDetails')._data, partial=f.received<f.capacity
  const what=publish?'按课程发布有效答卷汇总':'只结束收集，稍后再发布'
  const text=[f.term+' · '+classLabel(f),'已收到 '+f.received+' / '+f.capacity+' 份。'+(partial&&!f.closed?'尚未收齐，将提前结束。':''),
    f.closed?'':'本班二维码和未使用的匿名码将失效。','确认'+what+'？'].filter(Boolean).join('\n')
  if(!confirm(text))return
  const data=await req(classBase+'/'+f.id+'/finish',{stamp:f.stamp,publish,confirm_partial:partial})
  if(user?.role!=='admin')return
  renderClassForm(data)
  await home()
  toast(publish?'已按课程发布学生自评汇总':'已结束本班收集')
}
async function batchTickets(){
  const f=$('#batchDetails')._data
  const {codes}=await req(classBase+'/'+f.id+'/tickets')
  if(user?.role!=='admin')return
  // 生成只含文字的离线打印页，方便裁切后随机领取。无学生名单、领用记录和外部请求。
  const content=`<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>学期自评 · 匿名码</title>
    <style>@page{size:A4;margin:12mm}body{color:#122e36;font:14px/1.5 sans-serif;max-width:186mm;margin:0 auto}
    section{display:grid;grid-template-columns:repeat(3,minmax(0,1fr))}div{padding:3mm;break-inside:avoid;border:1px dashed #829395;text-align:center;overflow-wrap:anywhere}
    b{font:700 19px/1.8 monospace;letter-spacing:1px;display:block}small{display:block;font-size:11px}@media print{p{display:none}}</style>
    <p>请打印后裁开，打乱顺序，每人随机领取一张。不要记录领取人，不要转发本文件。重复下载得到相同的码。</p>
    <section>${codes.map(k=>`<div><small>${e(f.term)}</small>${e(classLabel(f))}<b>${e(k)}</b><small>扫班级二维码 · 匿名码仅可提交一次</small></div>`).join('')}</section></html>`
  const a=document.createElement('a')
  a.href=URL.createObjectURL(new Blob([content],{type:'text/html;charset=utf-8'}))
  a.download=f.term+'_'+classLabel(f)+'_匿名码_打印用.html'
  document.body.append(a);a.click();a.remove()
  setTimeout(()=>URL.revokeObjectURL(a.href),20000)
  toast('请打开下载的文件打印，裁开后随机发放')
}
