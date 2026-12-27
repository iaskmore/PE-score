'use strict'
// 成绩表、课程目标自评和教师文字均按当前教学班的版本读取。
function sectionHead(no,title,sub=''){
  return `<div class="chapter"><span>${no}</span><h3>${title}</h3><i></i>${sub?`<small>${e(sub)}</small>`:''}</div>`
}
function standardReport(t){
  return Boolean(t.report?.template_version&&t.report?.automatic?.fusion)
}
function reportOverview(t){
  const {publication:p,automatic:m}=t.report, f=m.fusion, a=t.data.avg
  const lows=m.goals.filter(o=>o.minimum)
  const lowest=lows.length===1?lows[0].label:f.lowest+' 并列'
  const trial=t.demo&&t.code==='27D52580'&&t.rule.mat[3]?.join(',')==='10,90,0'
  const jump=(key,name)=>`<button type="button" data-do="reportJump" data-id="${key}">${name}</button>`
  return `<div class="pilotOverview">
    <div class="readingGrid">
      <div><span>${!t.is_course?'本班综合达成度':t.is_teaching?'所教班级综合达成度':'课程整体达成度'}</span><strong>${g(f.overall)}</strong></div>
      <div><span>考核加权值 · ${percent(f.assessment_percent)}</span><strong>${g(a.overall)}</strong></div>
      <div><span>自评加权值 · ${percent(f.student_percent)}</span><strong>${g(f.student_overall)}</strong></div>
    </div>
    <div class="readingMeta"><span>${t.rule.no_total?'不折算个人总评':(t.rule.recorded?'教务核定均分 ':'总评均分 ')+num(a.total)+' 分'}</span><span>有效成绩 ${t.count} 人</span><span>${p.scope==='course'?'全课':''}匿名自评 ${p.received} 份</span></div>
    <div class="readingLow"><span>最低目标</span><b>${e(lowest)}</b><strong>${g(f.minimum)}</strong></div>
    ${trial?'<p class="trialNotice">篮球 L4 暂按课堂 10%、理论 90%、技术 0% 试算，待学院核定。</p>':''}
    <nav aria-label="跳到报告章节">${jump('reportBasis','考核依据')}${jump('reportSurvey',t.is_course?'自评与班级':'学生自评')}${jump('reflection',t.can_write?'填写第五部分':'教学改进')}</nav>
    ${blendRows(m,p,a)}
    <p class="subtext">${t.rule.threshold?'大纲等级仅适用于考核值。':''}${e(t.rule.thresholdText)}${p.scope==='course'?'全课共用一份匿名自评，不按班级或教师拆分。':''}</p>
  </div>`
}
function documentView(t){
  const a=t.data.avg, r=t.rule, rep=t.report, m=rep.automatic, p=rep.publication
  const uniform=standardReport(t)
  const score=(v,tint)=>`<span class="valueBar ${tint}"><span class="barTrack"><i style="width:${100*v}%"></i></span>${g(v)}</span>`
  return `<section class="paper section results analysis">
    <div class="between"><div><small class="docByline">${e(t.title)}　/　${e(t.class_name)}　·　第 ${t.version} 版${uniform?'　/　学院模板 '+e(rep.template_version):''}</small><h2>课程目标达成度分析报告</h2></div>
      ${t.is_course?'':fileBtn('导出 Excel','excel','FileSpreadsheet')}</div>
    ${uniform?reportOverview(t):`<div class="metrics">${[['总评均分',r.no_total?'不折算':num(a.total)],[m.fusion?'认证综合达成度':'课程目标加权值',g(m.fusion?.overall??a.overall)],[m.fusion?'综合最低值':'分目标最低值',g(m.minimum)],['有效成绩人数',t.data.count+' 人']].map(([label,v])=>`<div><small>${label}</small><strong>${v}</strong></div>`).join('')}</div>`}
    ${uniform?'<div class="pilotAnchor" id="reportBasis" tabindex="-1"></div>':''}
    ${sectionHead('一','课程目标与毕业要求','目标简述')}
    <div class="goalGrid"><div class="goalHead"><b>课程目标</b><b>毕业要求指标点</b><b>毕业要求</b></div>
    ${m.goals.map((o,i)=>`<div><div><b>${e(o.label)}</b>${o.text?`<small>${e(o.text)}</small>`:''}</div>
      <span>${e(o.indicators)}</span><span>${e(o.majors)}</span></div>`).join('')}</div>
    ${r.linknote?`<p class="subtext">${e(r.linknote)}</p>`:''}
    ${sectionHead('二','考核依据与总评构成','各项按百分制录入')}
    <div class="overflow"><table class="slim components"><thead><tr><th>考核环节</th><th>总评权重</th><th>原始均分</th><th>折算均分</th></tr></thead><tbody>
    ${r.fields.map((x,i)=>`<tr><td><b>${e(x)}</b>${m.evidence[i]?`<small>${e(m.evidence[i])}</small>`:''}</td><td>${r.grade[i]?percent(r.grade[i]):'仅目标'}</td><td>${num(a.values[i])}</td><td class="green">${num(a.parts[i])}</td></tr>`).join('')}</tbody></table></div>
    <p class="subtext">${r.no_total?'':r.recorded?'个人总评由教务核定，另行录入。':'总评为各环节折算分之和。'}${e(r.detail)}</p>
    ${uniform&&r.notice&&r.notice!==r.linknote?`<p class="subtext">${e(r.notice)}</p>`:''}
    ${sectionHead('三','各项目在课程目标中的权重','按行读取')}
    ${matrix(r)}
    <p class="subtext">每行考核项目权重合计为 100%。最右列用于汇总课程目标加权值。</p>
    ${uniform?'<div class="pilotAnchor" id="reportSurvey" tabindex="-1"></div>':''}
    ${uniform?sectionHead('四',t.is_course?'认证综合达成度与班级对照':'认证综合达成度与学生自评','考核与自评按目标合成'):sectionHead('四',m.fusion?'认证综合达成度':'目标达成与学生自评',m.fusion?'按目标合成 · 试算':'按目标对照')}
    <div class="publishedLine"><strong>管理员已发布 · ${p.scope==='course'?'全课共用，不区分教师或班级':t.is_course?t.classes.length+' 个班':'S'+p.sid}</strong><span>计划回收 ${p.capacity} 份，有效问卷 ${p.received} 份（${num(m.rate,1)}%）</span><small>${e(p.at)}</small></div>
    ${uniform?'':m.fusion?blendRows(m,p,a):`<div class="goalCompare">
      <div class="goalHead"><b>课程目标</b><b>考核达成度</b><b>学生自评值</b></div>
      ${m.goals.map((o,i)=>`<div><span><b>${e(o.label)}</b>${r.threshold?`<small>${e(o.level)}</small>`:''}</span>${score(a.goals[i],'direct')}${score(o.self_score,'indirect')}</div>`).join('')}
    </div>
    <p class="subtext">自评值为该目标的问卷均分除以 100。此版本的学生自评单列，不计入总评和目标达成度。</p>`}
    <aside class="insight"><p>${e(m.finding)}</p>${uniform?'':`<small>${m.fusion&&r.threshold?'以下判定仅用于考核值。':''}${e(r.thresholdText)}</small>`}</aside>
    <details class="trace"><summary>查看计算过程</summary>${m.formulas.map(s=>`<p>${e(s)}</p>`).join('')}<small>按原始分计算，展示值已四舍五入。</small></details>
    ${t.is_course?compareTables(t):''}${t.is_summary?teacherReflections(t):writing(t)}</section>`
}
function writing(t){
  const rep=t.report,editable=t.is_course?t.can_write:user.role==='teacher'&&t.state==='draft'
  if(!editable&&!rep.frozen&&!rep.automatic&&!rep.answers.some(Boolean))return ''
  const done=rep.answers.filter(Boolean).length
  return `<div id="reflection" class="reflection">
    ${sectionHead('五','学习表现分析与持续改进',editable?'由您填写':t.is_course&&!t.is_teaching?'课程负责人填写':'任课教师填写')}
    ${rep.sections.map((name,i)=>`<div class="reflectionField">
      ${editable?`<label for="part${i}">${e(name)}<small id="chars${i}">${rep.answers[i].length} / 400</small></label>
      <textarea id="part${i}" rows="3" maxlength="400" placeholder="${e(rep.prompts[i])}">${e(rep.answers[i])}</textarea>`:
      `<b>${e(name)}</b><p>${e(rep.answers[i]||'待填写')}</p>`}</div>`).join('')}
    ${editable?`<div class="between noteActions"><small id="saveState" role="status">${rep.updated?'已保存 '+e(rep.updated)+' · '+done+' / 3 项':'可分次保存，写完三项后签名。'}</small>
     <div class="row">${btn('保存第五部分','saveAnalysis','Check',rep.ready?'':'primary')}${rep.ready?actionBtn('submit'):''}</div></div>
     ${!rep.publication?'<p class="subtext">管理员发布本班课程目标自评汇总后，可查看完整报告并签名。</p>':''}`:''}
  </div>`
}
function changedWriting(){
  return !!task?.report&&$$('#reflection textarea').some((el,i)=>el.value!==task.report.answers[i])
}
function allowLeave(){
  return !changedWriting()||confirm('第五部分有未保存的内容。确定放弃修改并离开？')
}
let savingNotes=false
async function saveWriting(){
  const t=task, fields=$$('#reflection textarea')
  if(savingNotes||fields.length!==3)return
  savingNotes=true
  fields.forEach(el=>el.readOnly=true)
  try{
    const answers=fields.map(el=>el.value)
    if(t.is_course){
      const fresh=await req('course-runs/'+t.id+'/analysis',{answers,token:t.report.token})
      if(task!==t)return
      await openCourse(t.id,fresh)
      $('#reflection')?.scrollIntoView({block:'center'})
      toast(fresh.report.ready?'第五部分已保存，可签名提交':'第五部分草稿已保存')
      return
    }
    const report=await req('tasks/'+t.id+'/analysis',{answers,version:t.version,rev:t.report.rev})
    if(task!==t)return
    const isNew=report.publication?.id!==t.report.publication?.id
    await openTask(t.id,{...t,report})
    if(!isNew)$('#reflection').scrollIntoView({block:'center'})
    toast(isNew?'自评汇总已更新，请复核完整报告':report.ready?'已保存，核对后即可签名提交':'第五部分已保存')
  }finally{fields.forEach(el=>el.readOnly=false);savingNotes=false}
}
document.addEventListener('input',ev=>{
  if(!ev.target.matches('#reflection textarea'))return
  const fields=$$('#reflection textarea'),dirty=changedWriting()
  $('#chars'+fields.indexOf(ev.target)).textContent=ev.target.value.length+' / 400'
  $('#saveState').textContent=dirty?'有修改，请保存第五部分':'已恢复上次保存的内容'
  $$('[data-do="action"][data-id="submit"]').forEach(b=>b.disabled=dirty)
})
window.addEventListener('beforeunload',ev=>{
  if(changedWriting()){ev.preventDefault();ev.returnValue=''}
})
async function updatePublication(){
  if(task?.is_course||!task?.report||!['empty','draft'].includes(task.state)||user.role!=='teacher'||uploading||savingNotes||changedWriting()||document.activeElement?.matches('textarea'))return
  const t=task,seq=ticket
  const check=await req('tasks/'+t.id+'/report-status')
  if(check.token===t.report.token&&check.state===t.state)return
  const data=await req('tasks/'+t.id)
  if(t!==task||ticket!==seq||uploading||savingNotes||modal.open||changedWriting()||document.activeElement?.matches('textarea'))return
  const y=window.scrollY
  await openTask(t.id,data)
  window.scrollTo(0,y)
  toast('本班课程报告已更新')
}
