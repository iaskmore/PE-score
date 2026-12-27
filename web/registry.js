'use strict'

function gradeText(r) {
  if(r.no_total)return '仅分析课程目标，不折算个人总评'
  return r.fields.map((v,i)=>r.grade[i]?e(v)+' × '+percent(r.grade[i]):'').filter(Boolean).join(' ＋ ')
}
function ruleState(r) {
  const count=r.mat.filter(Boolean).length
  return r.pending?`目标 ${count}/${r.goals.length} 可算`:`${r.goals.length} 个目标可算`
}
function reviewEvidence(r){
  const v=r.review
  return `<div class="regNote"><b>${e(v.ref)}</b><p>${e(v.source)}</p><p>${e(v.point)}</p>
    ${r.decision?`<p>本班使用　${e(r.decision.description)}</p>`:`<p>${e(v.change)}</p>`}</div>`
}
function newRuleInfo(r) {
  return `<input type="hidden" name="revision" value="${r.revision}">
    <div class="hint"><b>${r.pending?'可上传、导出和发布自评，核定后才能签批':'可生成分析报告'} · ${ruleState(r)}</b>
    <p>${gradeText(r)}</p><p>${e(r.notice||r.review?.change)}</p>
    <details><summary>查看权重 · 大纲第 ${r.page} 页起</summary>${r.review?reviewEvidence(r):''}${matrix(r)}</details></div>
    ${r.needs_check?'<label class="warning"><input type="checkbox" name="reviewed" required> 我已阅读本班暂用规则。学院核定记录需在“课程核对”另行登记。</label>':''}`
}
function reviewBadge(r) {
  if(r.decision)return '已有核定'
  return r.review?.group|| (r.pending?'报告待核':'可出报告')
}
function templateBtn(r){
  return btn('下载报告样张','reportTemplates','','',`data-id="${e(r.code)}" aria-label="下载${e(r.short)}报告样张"`)
}
function itemCard(r){
  const v=r.review
  const note=r.decision?r.notice:v?(['已核清','支撑强度'].includes(v.group)?v.change:v.issue):r.audit.issue
  return `<article class="regItem" data-filter="${e(r.title+r.short+r.code)}" data-group="${reviewBadge(r)}">
      <div><h3>${e(r.short)}</h3><small>${e(r.code)} · 第 ${r.page} 页</small></div>
      <div><span class="regStatus ${r.pending||v&&!r.decision&&v.group!=='已核清'?'hold':''}">${reviewBadge(r)}</span>
      <small>${v?(!r.decision&&v.group==='考核口径'?'按现行规则试算':'可出报告')+' · '+v.core:(r.no_total?'不折算总评':'可出总评')+' · '+ruleState(r)}</small></div>
      <p>${e(note)}</p><div class="templateActions">${templateBtn(r)}${btn(v?.group==='已核清'?'查看修正':'查看与核定','courseReview','ChevronRight','',`data-id="${e(r.code)}"`)}</div>
    </article>`
}
function coursePanel(){
  const all=info.courses,first=all.filter(r=>r.audit),other=all.filter(r=>!r.audit&&!r.review)
  const focus=all.filter(r=>r.review).sort((a,b)=>a.page-b.page),todo=first.filter(r=>r.pending)
  const groups=['已核清','考核口径','指标归属','支撑强度','已有核定']
  return `<section class="paper section register">
    <div class="between"><div><h2>课程核对</h2><p class="subtext">按 2026 版培养方案和大纲复核。原班可逐班更新，签批记录保持原样。</p></div>
      <div class="row">${btn('下载 28 门会审表','meetingSheet','FileSpreadsheet')}${btn('新增教学班','newclass','Plus','primary')}</div></div>
    <div class="templateShelf">
      <div><h3>课程目标达成度分析报告 <span>学院模板 ${e(info.report_template)}</span></h3>
      <p>${all.length} 门课共用同一版式。样张采用当前大纲，不含成绩或签名。待核课程须先核定规则才能签批。</p>
      ${demo&&all.some(r=>r.code==='27D52580'&&r.decision?.name==='模拟试算')?'<p>本模拟库含《篮球》试算。正式库仍需核定目标四。</p>':''}</div>
      ${btn('下载全部报告样张','reportTemplates','','primary')}
    </div>
    <div class="regDownloads">${link(all.length+' 门成绩录入模板','blankPack','FileDown')}${link('17 门复核明细','reviewForm','FileSpreadsheet')}${link('往期 14 门确认表','auditForm','FileSpreadsheet')}</div>
    <div class="regFigures">${[['成绩与自评',all.length],['可出个人总评',all.filter(r=>!r.no_total).length],['可生成报告',all.length-todo.length],['报告待核',todo.length]].map(([name,n])=>`<div><span>${name}</span><strong>${n}</strong><small> 门</small></div>`).join('')}</div>
    <div class="between regHeader"><h3>原有课程复核<em>${focus.length}</em></h3>
      <input type="search" id="ruleFind" placeholder="搜索全部课程或代码" aria-label="搜索课程名称或代码"></div>
    <p class="subtext">这 17 门均可计算。指标点和支撑强度不参与计分。筛选本轮问题，查看原表依据及修改建议。</p>
    <div class="regFilter" aria-label="按复核事项筛选">
      ${['全部',...groups].map(k=>{
        const n=k==='全部'?focus.length:focus.filter(r=>reviewBadge(r)===k).length
        return n?`<button type="button" data-pick="${k}" aria-pressed="${k==='全部'}">${k} ${n}</button>`:''
      }).join('')}</div>
    <div class="regList" id="currentReview">${focus.map(itemCard).join('')}</div>
    <details class="regOther" id="firstRound"><summary>需核对的 ${first.length} 门课程　<small>${todo.length} 门报告待核</small></summary>

      ${[...todo,...first.filter(r=>!r.pending)].map(itemCard).join('')}</details>
    <details class="regOther"><summary>其他 ${other.length} 门课程</summary>
      ${other.map(r=>`<details data-filter="${e(r.title+r.short+r.code)}"><summary>${e(r.short)}　<small>${e(r.code)} · 第 ${r.page} 页起</small></summary>
        <p>${gradeText(r)}</p>${matrix(r)}${templateBtn(r)}</details>`).join('')}</details>
    <p hidden id="nothingFound">未找到课程，请尝试输入简称或代码。</p></section>`
}
function filterCatalog(group='全部'){
  const str=$('#ruleFind').value.replace(/\s/g,'').toLowerCase()
  $$('[data-pick]').forEach(n=>n.setAttribute('aria-pressed',String(n.dataset.pick===group)))
  $$('[data-filter]').forEach(n=>{
    const hit=n.dataset.filter.toLowerCase().replace(/\s/g,'').includes(str)
    n.hidden=!hit||group!=='全部'&&(!n.closest('#currentReview')||n.dataset.group!==group)
  })
  $$('.register .regOther').forEach(box=>{
    box.hidden=!$('[data-filter]:not([hidden])',box)
    box.open=!!str&&!box.hidden
  })
  $('#nothingFound').hidden=!!$('[data-filter]:not([hidden])')
}
document.addEventListener('click',ev=>{
  const pick=ev.target.closest('[data-pick]')
  if(pick){$('#ruleFind').value='';filterCatalog(pick.dataset.pick)}
})
function reviewBox(r){
  const v=r.review
  return `<p class="muted">${e(r.code)}　·　${e(v.ref)}　·　${e(v.core)}</p>
    <section class="regNote"><b>大纲原文核对</b><p>${e(v.source)}</p><p>${e(v.issue)}</p>
      <details><summary>查看原表分值和权重</summary>
        <p>各格上方为原表分值，下方为该项在本目标中的权重。横线表示大纲未列。</p>
        ${rawMatrix(r)}</details></section>
    <section class="regNote"><b>${r.decision?'本次核定':'网站已处理'}</b><p>${e(r.decision?r.notice:v.change)}</p>
      <p>${e(v.point)}</p>
      <details><summary>当前总评、目标权重与支撑</summary><p>${gradeText(r)}</p>${matrix(r)}
      <div class="regLinks">${r.links.map((groups,i)=>`<p><b>L${i+1}　</b>${groups.map(([ids,levels])=>e(ids.join('、'))+(levels.length?'（'+e(levels.join('/'))+'）':'')).join('　')}</p>`).join('')}</div>
      <small>括号内为大纲或学院核定的强度。合并行按组保留，未给出的强度留空。</small></details></section>
    <section class="regNote ${v.group!=='已核清'&&!r.decision?'focus':''}"><b>${v.group==='已核清'?'大纲修改建议':'给学院的修改建议'}</b><p>${e(v.advice)}</p></section>`
}
function rawMatrix(r){
  const a=r.audit||r.review,keys=a.targets||({gym:['课堂表现','专项技术 10 分','教学技能 60 分','理论考试'],law:['课堂表现','课堂汇报','课程论文 50%']})[a.kind]||r.raw_fields
  const val=(v)=>v==null?'—':a.kind==='health'?v+' 分':percent(v)
  return `<div class="overflow"><table class="slim"><thead><tr><th>目标</th>${keys.map(k=>`<th>${e(k)}</th>`).join('')}<th>行合计</th><th>目标权重</th></tr></thead><tbody>
  ${r.raw_goals.map((v,i)=>{
    const row=r.raw_mat[i],sum=row?.reduce((s,v)=>s+(v||0),0)
    return `<tr><td>L${i+1}</td>${row?row.map((x,j)=>`<td>${r.review?`<b>${/^[\d.]+$/.test(a.amounts[i][j])?e(a.amounts[i][j])+' 分':'—'}</b><br>`:''}${val(x)}</td>`).join('')+`<td class="${sum!==100&&a.kind!=='health'?'badTotal':''}">${val(sum)}</td>`:`<td colspan="${keys.length+1}">缺行</td>`}<td>${percent(v)}</td></tr>`
  }).join('')}</tbody></table></div>`
}
function rowInputs(r,mode){
  const a=r.audit||r.review
  const add=r.indicator_levels?.[mode]
  if(add)return `<p class="muted">新归属的支撑强度可选填。学院依据中未列明时请留空。</p>
    <div class="triple">${add.map(label=>`<label>${e(label)}<select class="strength">${opt('','未列明')}${['H','M','L'].map(v=>opt(v,v)).join('')}</select></label>`).join('')}</div>`
  if(mode==='levels')return `<div class="triple">${a.levels.map(label=>`<label>${e(label)}<select class="strength" required>${opt('','请选择强度')}${['H','M','L'].map(v=>opt(v,v)).join('')}</select></label>`).join('')}</div>`
  if(mode==='reweight')return `<p class="muted">按第七节（一）给出的支持范围，三个不对应的格子锁定为 0。其余每项须大于 0，每行合计 100%。</p>
    ${[0,1,1].map((zero,j)=>`<fieldset class="ruleWeights"><legend>L${j+2}　<output>待填写</output></legend>
    ${r.raw_fields.map((f,i)=>`<label>${e(f)}<input type="number" max="100" step="0.01" inputmode="decimal" placeholder="%" ${i===zero?'min="0" value="0" readonly':'min="0.01" required'}></label>`).join('')}</fieldset>`).join('')}`
  if(a.kind==='practice1'&&mode==='converted')return '<label class="ruleCheck"><input type="checkbox" name="record">另有教务核定的个人百分制总评，随表录入</label>'
  if(!['rows','map'].includes(mode))return ''
  const targets=mode==='map'?a.targets:a.kind==='basket'?['L1','L5']:a.kind==='basket_core'?['L4']:['L5']
  return `<p class="muted">逐行填写百分比。未采用的项目请填 0，每行合计 100%。</p>
    ${targets.map(label=>`<fieldset class="ruleWeights"><legend>${e(label)}　<output>待填写</output></legend>
    ${r.raw_fields.map(f=>`<label>${e(f)}<input type="number" min="0" max="100" step="0.01" inputmode="decimal" placeholder="%" ${a.kind==='basket_core'&&f==='运动技术考核'?'value="0" readonly':'required'}></label>`).join('')}</fieldset>`).join('')}`
}
async function showDecision(code){
  const past=await req('admin/rules/'+code)
  const r=info.courses.find(x=>x.code===code),a=r.audit||r.review
  if((past[0]?.rev||0)!==r.revision){await home();toast('规则已更新，请重新查看');return}
  const classes=list.filter(t=>t.code===code&&['empty','draft'].includes(t.state))
  popup(r.short+' · 课程核对',`<form id="resolution" data-code="${e(code)}" class="stack">
    ${r.review?reviewBox(r):`    <p class="muted">${e(code)}　·　${e(a.ref)}　·　${a.core?'专业核心课中的专项主修':'培养方案未单独列为专业核心课'}</p>
    <div class="regNote"><b>大纲依据</b><p>${e(a.source)}</p>${a.alignment?`<p>${e(a.alignment)}</p>`:''}
      <details><summary>查看原表数值</summary>${rawMatrix(r)}<small>横线为原表空项。总评与目标采用不同表格时，按达成表列出。</small></details></div>
    <div class="regNote focus"><b>需学院确认</b><p>${e(a.issue)}</p><p>${e(a.ask)}</p><small>${e(a.suggest)}</small></div>
    <details class="regNote"><summary>当前使用 · ${ruleState(r)}</summary>
      <p>${gradeText(r)}</p><p>${e(r.notice)}</p>${matrix(r)}</details>
`}
    ${past.length?`<details class="regNote"><summary>核定历史 · ${past.length} 条</summary>${past.map(d=>`<p><b>${e(d.name)}　${e(d.at)}</b>　${e(r.options[d.mode]||'恢复初始复核规则')}${d.record?' · 另录核准总评':''}${d.strengths?.length?' · '+e(d.strengths.map(h=>h||'未列').join('/')):''}<br>${e(d.reference)}${d.rows.map(row=>'<br>'+row.map(percent).join(' / ')).join('')}</p>`).join('')}</details>`:''}
    ${classes.length?`<details class="regNote" ${r.revision?'open':''}><summary>未签批教学班 · ${classes.length} 个</summary>${classes.map(t=>link(e(t.term+' · '+t.class_name),'ruleTask','ArrowRight',`data-id="${t.id}"`)).join('')}</details>`:''}
    ${Object.keys(r.options).length?`<label>学院核定办法<select name="mode" required>${opt('','请根据学院书面依据选择')}${Object.entries(r.options).map(([k,v])=>opt(k,v)).join('')}${r.decision?opt('base','恢复初始复核规则'):''}</select></label>
    <div id="ruleRows" hidden></div>
    <label>核定依据<textarea rows="2" name="reference" required minlength="4" maxlength="180" placeholder="请记录学院文件或会议名称、日期、条款及适用范围"></textarea></label>
    <label class="ruleCheck"><input name="approved" type="checkbox" required>我已核对学院依据。保存后仅对新建班生效，原班需进入教学班单独更新。</label>
    ${saveBtn('保存核定记录')}`:`<div class="end">${btn('关闭','close')}</div>`}</form>`,'wide')
  if(!Object.keys(r.options).length)return
  $('#resolution select').addEventListener('change',ev=>{
    const box=$('#ruleRows')
    box.innerHTML=rowInputs(r,ev.target.value)
    box.hidden=!box.innerHTML
  })
}
document.addEventListener('input',ev=>{
  if(ev.target.id==='ruleFind')filterCatalog()
  const row=ev.target.closest('.ruleWeights')
  if(!row)return
  const inputs=$$('input',row),sum=inputs.reduce((s,x)=>s+Math.round(100*Number(x.value)),0)
  const ok=sum===10000&&inputs.every(x=>x.value!=='')
  const state=$('output',row)
  state.textContent='合计 '+sum/100+'%'
  state.classList.toggle('badTotal',!ok)
  inputs.filter(x=>!x.readOnly).at(-1).setCustomValidity(sum===10000?'':'每行权重之和应为 100%')
})
async function saveDecision(form,data){
  const r=info.courses.find(x=>x.code===form.dataset.code)
  const rows=$$('.ruleWeights',form).map(row=>$$('input',row).map(x=>Number(x.value)))
  await req('admin/rules/'+r.code,{mode:data.mode,reference:data.reference.trim().replace(/\s+/g,' '),rows,strengths:$$('.strength',form).map(el=>el.value),record:!!data.record,approved:!!data.approved,revision:r.revision})
  modal.close();view='registry';await home()
  await showDecision(r.code)
  toast('核定已保存。原有教学班仍保留原规则。')
}
function updatePanel(t){
  const n=t.next_rule
  if(!n)return ''
  const changed=t.rule.fields.join('|')!==n.fields.join('|')
  const blocked=n.pending&&(t.data||t.carried)
  return `<div class="hint"><strong>可用的新规则</strong><p>${e(n.notice)}</p><p>${blocked?'已有成绩的班级保留原规则。':changed?'录入项目有变化。原有同名成绩将预填到新模板，教师须补齐后重新上传。':'更新后会按新规则自动复算现有成绩。'}原始记录保留，已发布的自评沿用。</p>
    ${blocked?'':btn('更新本班规则','applyRule','RefreshCw','primary')}</div>`
}
async function applyRule(){
  const t=task
  if(!confirm('确认更新“'+t.class_name+'”的课程规则并生成新版本？'))return
  const x=await req('admin/tasks/'+t.id+'/apply-rule',{revision:t.next_rule.revision,version:t.version,old_rule:t.rule.version})
  await openTask(t.id,x);toast(x.carried?'请通知教师下载新模板补录':'本班规则已更新')
}
function progressNote(t){
  const p=t.report?.publication,r=t.rule
  return `<section class="paper section"><h2>报告待学院核定</h2><p class="subtext">${e(r.audit.ask)}</p>
    ${p?`<p class="subtext">管理员已发布自评 S${p.sid}，共 ${p.received} 份有效问卷。当前试算比例为考核 ${p.assessment_percent}% 和自评 ${p.student_percent}%。</p>
      <div class="overflow"><table class="slim"><thead><tr><th>目标</th><th>考核值</th><th>自评值</th><th>单目标综合试算</th></tr></thead><tbody>
      ${(p.values||p.means.map(x=>x/100)).map((v,i)=>`<tr><td>L${i+1}</td><td>${g(t.data.avg.goals[i])}</td><td>${g(v)}</td><td class="green">${g(t.report.partial?.goals[i])}</td></tr>`).join('')}</tbody></table></div>
      <small>待核项目留空。所有目标可算后，系统才会给出课程综合值和最低值。</small>`:'<p class="subtext">管理员可先发起并发布本班学生自评。</p>'}
  </section>`
}

