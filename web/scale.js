'use strict'
const isFive=s=>s.scale==='likert5-v1'
const blendName=f=>`考核 ${f.assessment_percent}% ＋ 自评 ${f.student_percent}%`
const fiveRule='自评值 = A 占比 × 1 ＋ B 占比 × 0.8 ＋ C 占比 × 0.6 ＋ D 占比 × 0.4 ＋ E 占比 × 0.2'
function surveyOnlyTask(t){
  const p=t.report?.publication
  $('#main').innerHTML=`<div class="crumb">${link('返回列表','home','ArrowLeft')} <span>${e(t.term)}</span></div>
    <div class="titleRow between"><div><div class="row"><h1>${e(t.title)}</h1>${badge(t.state)}</div>
    <p>${e(t.class_name)}　·　${e(t.code)}　·　任课教师 ${e(t.teacher_name)}</p></div>
    ${user.role==='admin'?btn('管理学生评价','manageSurvey','ClipboardList','primary'):btn('刷新','reload','RefreshCw')}</div>
    <section class="paper section"><h2>课程目标自评</h2><p class="subtext">本课的考核权重待核定，当前仅开放自评。${e(t.rule.notice||'')}</p>
    <div class="noticeBox">${p?'管理员已发布 S'+p.sid+' · 有效问卷 '+p.received+' 份':'等待管理员发布自评汇总'}</div>
    <div class="surveySummary">${t.rule.texts.map((x,i)=>`<div><strong>L${i+1}</strong><span>${e(x)}</span><b>${g(p?.values?.[i])}</b></div>`).join('')}</div>
    <p class="subtext">${fiveRule}</p></section>`
  window.scrollTo(0,0)
}
async function previewQuestions(t){
  const box=$('#goalHint')
  box.dataset.task=t.id
  box.textContent='正在读取本班课程目标…'
  try{
    const d=await req('admin/tasks/'+t.id+'/questions')
    if(box!==$('#goalHint')||box.dataset.task!==String(t.id))return
    const text=['included','filed'].includes(t.state)?'该课程已签批，不能发起新的目标自评。':['office','dept','archived'].includes(t.state)?'签批已开始，本轮只能导出，不能覆盖已签名的报告。':t.state==='survey'?'权重待核，本班只开放自评汇总。':'发布时可调整考核和自评在认证分析中的占比。'
    box.innerHTML=`<details class="questionPeek"><summary>查看 ${d.questions.length} 道自评题 · 按本班大纲生成</summary>${d.questions.map(q=>`<p><b>${e(q.label)} · ${e(q.topic)}</b><br>${e(q.title)}</p>`).join('')}</details>${text}`
  }catch(ex){if(box.dataset.task===String(t.id))box.textContent=ex.message}
}
function scaleSummary(s){
  if(!s.received)return '<div class="noticeBox">本轮没有有效答卷，目标自评值留空。</div>'
  return `<div class="degreeStats"><p class="subtext">${fiveRule}</p>
    <div class="choiceLegend">${s.options.map(o=>`<span><b>${o.key}</b> ${e(o.label)}</span>`).join('')}</div>
    ${s.questions.map((q,i)=>`<details open><summary>${e(q.label)}　${e(q.topic)}<b>${g(s.values[i])}</b></summary>
      <div class="counts">${s.options.map((o,j)=>`<div><span>${o.key} · ${s.counts[i][j]} 人</span><i><i style="width:${s.shares[i][j]*100}%"></i></i><strong>${num(s.shares[i][j]*100,1)}%</strong></div>`).join('')}</div>
      <p class="subtext">${e(q.title)}</p></details>`).join('')}
    ${s.weights?`<p class="row"><strong>自评加权值　${g(s.weighted)}</strong><span>大纲权重　${s.weights.map(percent).join(' / ')}</span></p>`:''}
    <p class="subtext">每题按有效答卷人数计算。未提交的问卷不计入，显示的百分比经四舍五入。</p></div>`
}
function publicationBox(s){
  if(s.kind!=='goals')return '<div class="noticeBox">学生评教仅在管理端汇总，教师和审批人均不可见。</div>'
  const notice=s.published?`<div class="noticeBox">已于 ${e(s.published)} 发布至本班。${s.survey_only?'任课教师可查看各目标自评值。':s.has_ratio?'认证试算采用'+blendName({assessment_percent:complement(s.student_percent),student_percent:s.student_percent})+'。':'原版本仅列出自评结果。'}</div>`:''
  if(s.locked)return notice+'<div class="noticeBox">签批已开始，当前报告已锁定。</div>'
  if(s.survey_only&&s.published)return notice
  if(!s.received)return '<div class="noticeBox">没有有效答卷，无法发布。</div>'
  const action=s.published?(s.has_ratio?'更新试算比例':'纳入认证分析'):s.current_sid?'替换已发布汇总':s.survey_only||s.awaiting_rule?'发布自评汇总':'发布至课程报告'
  return notice+(s.awaiting_rule?'<div class="noticeBox">可以先发布自评并保存试算比例。管理员核定并更新本班规则后，才能生成完整报告。</div>':'')+`<div class="noticeBox mixPanel">
    ${s.survey_only?'本班仅发布自评汇总，考核权重待核定。':`<strong>认证综合达成度 · 本班试算比例</strong>
    <div class="blendInputs"><span>考核 <b id="assessmentPercent">${complement(s.student_percent)}%</b></span><label>自评 <input id="studentPercent" type="number" inputmode="decimal" min="0.01" max="99.99" step="0.01" value="${s.student_percent}" required> %</label></div>
    <p>各目标先按此比例合成，再按大纲目标权重汇总。学生个人成绩保持不变。教师签名前可调整比例。</p>`}
    ${s.current_sid&&!s.published?'将替换本班已发布的 S'+s.current_sid+' 汇总。':''}
    ${btn(action,'publish','Check','primary',`data-id="${s.id}" data-current="${s.current_sid||''}" data-pub="${s.current_id||''}"`)}</div>`
}
function complement(v){return Number((100-v).toFixed(2))}
document.addEventListener('input',ev=>{
  if(ev.target.id==='studentPercent')$('#assessmentPercent').textContent=ev.target.validity.valid?complement(ev.target.valueAsNumber)+'%':'—'
})
async function publishSummary(node,id){
  const current=Number(node.dataset.current)||null,field=$('#studentPercent')
  const payload={current_sid:current,current_id:Number(node.dataset.pub)||null}
  let msg=current&&current!==Number(id)?'将替换已发布的 S'+current+' 汇总。':''
  if(field){
    if(!field.reportValidity())return
    payload.student_percent=field.valueAsNumber
    msg+='认证分析将按考核 '+complement(field.valueAsNumber)+'% 和自评 '+field.valueAsNumber+'% 试算。'
  }
  if(!confirm(msg+'确定向本班发布 S'+id+' 自评汇总吗？'))return
  await req('admin/surveys/'+id+'/publish',payload)
  await surveyPanel()
  await surveyDetails(+id)
  toast('本班自评汇总已发布')
}
function blendRows(m,p,a){
  const f=m.fusion
  return `<div class="goalCompare blended">
    <div class="goalHead"><b>目标</b><b>考核 ${f.assessment_percent}%</b><b>自评 ${f.student_percent}%</b><b>综合</b></div>
    ${m.goals.map((o,i)=>`<div><span><b>${e(o.label)}</b><small>权重 ${o.weight}%${o.minimum?' · 最低':''}</small></span>
      <span class="direct">${g(a.goals[i])}${o.level&&o.level!=='仅列数值'?`<small>${e(o.level)}</small>`:''}</span><span class="indirect">${g(f.student[i])}</span>
      <strong class="combined">${g(o.combined)}</strong></div>`).join('')}
    <div class="blendTotals"><b>大纲加权</b><b>${g(a.overall)}</b><b>${g(f.student_overall)}</b><strong class="combined">${g(f.overall)}</strong></div></div>
    <p class="subtext">${isFive(p)?fiveRule:'自评值 = 本目标百分制自评均分 ÷ 100'}。<br>认证试算采用${blendName(f)}，再按各目标权重汇总。个人总评仍按原考核规则计算。</p>`
}
function confirmValues(t){
  const f=t.report?.automatic?.fusion
  return f?`<span>认证综合 ${g(f.overall)}</span><span>${blendName(f)}</span><span>最低 ${e(f.lowest)} · ${g(f.minimum)}</span>`:
    `<span>考核加权 ${g(t.overall)}</span><span>最低 ${g(Math.min(...t.data.avg.goals))}</span>`
}
