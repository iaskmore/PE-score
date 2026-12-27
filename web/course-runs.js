'use strict'
let courseList=[]
const courseKey=o=>'data-id="'+o.id+'"'
const phase=a=>a.is_summary?(a.state==='archived'?'已归档':'分教师签批'):a.state==='draft'?(a.graded===a.class_count&&a.published===a.class_count?(a.is_teaching?'待本人核对':'待负责人核对'):'资料收集中'):states[a.state]
const matchingRuns=()=>courseList.filter(a=>(!term||a.term===term)&&(!search||[a.term,a.title,a.code,a.leader_name,...(a.faculty||[]).map(r=>r.leader_name)].join(' ').toLowerCase().includes(search.toLowerCase())))
const runPDF=a=>btn(a.is_teaching?'下载教师报告':a.is_summary?'下载全课汇总':'下载总报告','runPDF','Download','primary',courseKey(a))
const courseLink=a=>btn(a.is_summary?'全课汇总':a.is_leader&&['draft','returned'].includes(a.state)?'汇总与填写':a.is_teaching?'查看教师报告':'查看总报告','run','ChevronRight','link',courseKey(a))
function miniRun(a){
  if(!a)return ''
  const name=a.is_teaching?'我的授课报告':a.is_summary?'全课汇总':a.is_leader?'我负责的课程':'课程整体'
  return `<div class="miniRun"><div><b>${name} · ${a.overall!=null?g(a.overall):phase(a)}</b>
  <small>成绩 ${a.graded}/${a.class_count} 班　${publishedText(a)}${a.is_teaching?' · '+a.count+' 人':''}</small></div>
  ${courseLink(a)}</div>${a.summary_id?`<div class="leadOverview"><small>您兼任课程负责人</small>${link('全课汇总','run','ChevronRight',courseKey({id:a.summary_id}))}</div>`:''}`
}
function teacherCourses(){
  const rows=filtered(),runs=matchingRuns()
  const courses=runs.map(a=>({a,rows:rows.filter(t=>a.is_teaching?t.course?.teaching_id===a.id:t.course?.id===a.id),code:a.code,title:a.title}))
  const archive=rows.filter(t=>!t.course)
  return `<div class="courses">${courses.map(({a,rows,code,title},idx)=>{
    const art=code==='27D53141'?'table-tennis':code==='27EX2120'?'athletics-small':''
    const blue=art==='table-tennis'||(!art&&idx%2===1)
    const grades=[...new Set(rows.map(t=>t.course.grade).filter(Boolean))]
    const caption=rows.length?[grades.join('、'),rows.length+' 个授课班'].filter(Boolean).join('   ·   '):'课程负责人'
    return `<section class="course paper" data-code="${e(code)}"><div class="cover ${blue?'blue':''} ${art?'lessonArt':''}"><div><span>${e(code)}</span><h2>${e(title)}</h2><p>${e(caption)}</p></div><img src="/${art?art+'.webp':'track.svg'}" alt=""></div>
      ${rows.some(x=>['empty','draft','returned'].includes(x.state))&&pilotSix(code)?'<div class="staffTip">模板只含您任教的班级，每班一张工作表。</div>':rows.length>1&&rows.some(x=>['empty','draft','returned'].includes(x.state))?'<div class="staffTip">每班一张工作表，可一起上传或分班补交。</div>':''}
      ${courseBookButton(rows)}
      <div class="classRows">${rows.map(x=>`<button class="class" data-do="open" data-id="${x.id}">${icon('UsersRound',19)}<strong>${e(x.class_name)}</strong>${x.pending_rule?'<small>部分目标待核</small>':''}${x.state==='draft'?'<span class="badge filed">'+x.count+' 人已保存</span>':badge(x.state)}${icon('ChevronRight',17)}</button>`).join('')}</div>
      ${miniRun(a)}</section>`
  }).join('')}</div>${!courses.length&&!archive.length?empty('尚未分配课程','请联系管理员分配本学期的授课班或负责课程。'):''}
    ${archive.length?`<details class="paper section"><summary>历史班级与独立评价 · ${archive.length}</summary>${tableTasks(archive)}</details>`:''}
    ${demo?`<aside class="hint between"><div>${icon('Info')}<span>仅使用模拟学生和测试签名。每班一张表，管理员独立组织学生自评。</span></div>${link('查看步骤','help','CircleHelp')}</aside>`:''}`
}
function facultyRows(a){
  if(!a.faculty?.length)return ''
  return `<div class="teacherRows">${a.faculty.map(r=>`<div class="teacherLine">
    <div><b>${e(r.leader_name)}</b><small>${r.class_count} 个班 · ${e(r.class_names)}</small></div>
    <div><b>${r.overall!=null?'达成度 '+g(r.overall):r.count+' 人已录入'}</b>
    <small>成绩 ${r.graded}/${r.class_count} 班 · ${publishedText(r)}</small></div>
    <span>${e(phase(r))}</span>${courseLink(r)}</div>`).join('')}</div>`
}
function runCards(rows,admin=false){
  return `<div class="runCards">${rows.map(a=>`<article>
    <div><span class="runLabel">${e(a.term)}　·　${e(a.code)}</span><h3>${e(a.title)}${a.is_teaching?' · '+e(a.leader_name):''} <small>${phase(a)}</small></h3>
    <p>${a.is_teaching?'任课教师 '+e(a.leader_name):'负责人 '+e(a.leader_name)+'　·　'+a.teachers+' 名教师'}　·　${a.class_count} 个班　·　${a.count||0} 人</p>
    <small>${a.overall!=null?(a.is_teaching?'所教班达成度 ':'整体达成度 ')+g(a.overall):'已交成绩 '+a.graded+'/'+a.class_count+' 班　'+publishedText(a)}${a.is_teaching?'　'+e(a.class_names):''}</small></div>
    <div class="row">${admin?surveyCourseButton(a):''}${admin&&['draft','returned'].includes(a.state)?btn('课程配置','routeRun','Settings','',courseKey(a)):''}
    ${a.state===user.role?btn(a.state==='office'?'去审批':'去确认','run','PenLine','primary',courseKey(a)):courseLink(a)}</div>
    ${admin&&a.vacant?'<small class="muted">签批人待指定，请在课程配置中选择两级主任。</small>':''}
    ${admin?facultyRows(a):''}</article>`).join('')}</div>`
}
function directorList(){
  const r=user.role,rows=matchingRuns(),todo=rows.filter(a=>a.state===r),done=rows.filter(a=>a.state!==r)
  return `<section class="paper section"><h2>${r==='office'?'待审批':'待确认'}<em>${todo.length}</em></h2>${todo.length?runCards(todo):empty('暂无待办','提交后，按任课教师分别显示待签批的报告。','CheckCheck')}</section>
    ${done.length?`<section class="paper section"><h2>其他课程</h2>${runCards(done)}</section>`:''}
    ${filtered().length?`<section class="paper section"><h2>历史班级</h2>${tableTasks(filtered())}</section>`:''}`
}
function adminRuns(){
  const rows=matchingRuns()
  return `${semesterBar()}<section class="paper section"><div class="between"><h2>课程汇总<em>${rows.length}</em></h2><div class="row">${terms(true)}${term?btn('导出配置','termExport','FileDown'):''}${btn('新增教学班','newclass','Plus')}</div></div>
    <p class="subtext">在「课程配置」中分配各班任课教师。每位教师汇总本人所教班级，分别签批。全部归档后自动生成全课汇总。</p>
    ${rows.length?runCards(rows,true):empty('暂无课程','下载开课表批量导入，或点击新增教学班单独配置。')}</section>`
}
function archiveRuns(){
  const rows=matchingRuns().flatMap(a=>[a,...(a.faculty||[])]).filter(a=>a.state==='archived')
  return `<section class="paper section"><div class="between"><h2>报告归档<em>${rows.length}</em></h2><div class="row">${terms(true)}${btn('批量下载 PDF','runBatch','Download','primary','id="runBatch" disabled')}</div></div>
    <div class="archiveOptions"><span>任课教师报告可分批下载。全部教师签批后，另生成全课汇总。</span><label><input type="checkbox" id="runGrade"> 附旧课成绩明细（六课仅汇总）</label></div>
    ${rows.length?`<div class="overflow"><table class="slim"><thead><tr><th><input id="allRuns" type="checkbox" aria-label="全选课程"></th><th>课程</th><th>报告范围</th><th>班级 / 人数</th><th>达成度</th><th>报告</th></tr></thead>
    <tbody>${rows.map(a=>`<tr><td><input type="checkbox" class="runTick" aria-label="${e(a.title)}" value="${a.id}"></td><td>${e(a.title)}<small>${e(a.term)}</small></td><td>${a.is_summary?'全课汇总':a.is_teaching?e(a.leader_name)+' · 任课教师':e(a.leader_name)+' · 课程负责人'}</td>
    <td>${a.class_count} 班 / ${a.count} 人</td><td class="green">${g(a.overall)}</td><td>${courseLink(a)}</td></tr>`).join('')}</tbody></table></div>`:empty('暂无归档报告','系主任确认后，对应教师报告将自动归档。','FolderOpen')}</section>`
}
function routeInputs(k,label,selected){
  const role=k==='leader'?'teacher':k
  return `<label>${label}<select name="${k}" required><option value="">请选择</option>${info.users.filter(u=>u.roles.includes(role)&&u.active).map(u=>opt(u.id,u.vacancy?u.name:u.name+' · '+u.username,selected)).join('')}</select></label>`
}
async function routeRun(id){
  const a=await req('course-runs/'+id)
  if(!info.users)info=await req('admin')
  const lock=a.faculty?.some(r=>!['draft','returned'].includes(r.state))
  const options=info.users.filter(u=>u.roles.includes('teacher')&&u.active)
  popup('课程配置',`<form class="stack" id="routeRun" data-id="${id}" data-rev="${a.rev}"><div class="bookTitle"><strong>${e(a.title)}</strong><small>${e(a.term)}</small></div>
    ${a.is_summary?'<div id="assignmentTotals" class="assignmentTotals"></div>':''}
    <div class="assignList">${a.classes.map(c=>`<div class="assignLine"><div><b>${e(c.name)}</b>
    <small>${c.locked?'已签批锁定':c.fixed_teacher?'已有成绩或问卷':a.is_summary?'可分配':'历史课程'}</small></div>
    ${a.is_summary?`<label>任课教师<select name="owner-${c.id}" ${c.fixed_teacher||c.locked?'disabled':''}>
    ${options.map(u=>opt(u.id,u.name+' · '+u.username,c.teacher_id)).join('')}</select></label>`:`<span>${e(c.teacher)}</span>`}
    <label>年级<input name="grade-${c.id}" value="${e(c.grade)}" placeholder="例如 2026级" required maxlength="20" ${c.locked?'disabled':''}></label>
    <label>应交人数<input name="expected-${c.id}" type="number" min="1" max="1500" placeholder="选填" value="${c.expected??''}" ${c.locked?'disabled':''}></label></div>`).join('')}</div>
    <div class="triple">${routeInputs('leader','课程负责人',a.leader)}${routeInputs('office',roles.office,a.office)}${routeInputs('dept',roles.dept,a.dept)}</div>
    <p class="muted">${a.is_summary?'分班指定任课教师，每人填写并签批自己的报告。课程负责人可查看全课汇总。已有成绩或已发问卷的班级不能直接改派。'+(lock?'已有报告签批，课程负责人和两级主任已锁定。':''):'本课程沿用原签批流程，变更负责人会清空旧版第五部分草稿。'}</p>${saveBtn('保存配置')}</form>`,'anonModal')
  const form=$('#routeRun')
  if(lock)for(const k of ['leader','office','dept'])form.elements[k].disabled=true
  if(a.is_summary){
    const totals=()=>{
      const m=new Map()
      for(const s of $$('select[name^=owner-]',form))m.set(s.value,(m.get(s.value)||0)+1)
      $('#assignmentTotals').innerHTML=`<strong>${a.classes.length} 个教学班</strong>${[...m].map(([id,n])=>`<span>${e(options.find(x=>String(x.id)===id)?.name)} · ${n} 个班</span>`).join('')}`
    }
    form.onchange=totals;totals()
  }
}
function syncRoute(){
  const form=$('#newclass'),els=form.elements
  const a=courseList.find(t=>t.code===els.code.value&&t.term===els.term.value.trim())
  for(const k of ['leader','office','dept']){
    const q=els[k]
    if(a)q.value=a[k]
    else if(q.dataset.fixed)q.value=k==='leader'?els.teacher.value:''
    q.disabled=!!a||q.closest('label').hidden
    q.dataset.fixed=a?'yes':''
  }
  if(!a&&!els.leader.value)els.leader.value=els.teacher.value
  assignmentHint()
  if(a)$('#assignmentHint').textContent=['draft','returned'].includes(a.state)?'本班由选定的任课教师独立填写和提交报告。沿用课程负责人和两级主任。':'该课程已经提交或归档，当前不能追加班级。'
}
function classIntro(t,editable){
  const a=t.course
  return `<section class="paper section classIntro"><div class="between"><div><h2>${e(a.grade)} ${e(t.class_name)}</h2>
    <p>任课教师 ${e(t.teacher_name)}　·　课程负责人 ${e(a.leader_name)}</p></div>
    <div class="row">${editable?courseBookButton([t],true):''}${t.state==='filed'&&!t.aggregate_only?fileBtn('成绩明细 PDF','grades'):''}${courseLink(a.teaching_id?{id:a.teaching_id,is_teaching:true,state:a.teaching_state,is_leader:user.role==='teacher'}:a)}</div></div>
    ${user.role==='admin'&&['draft','returned'].includes(a.state)?`<div class="row">${surveyCourseButton(t)}${btn('课程配置','routeRun','Settings','',courseKey(a))}</div>`:''}
    ${editable&&(t.rule.breakdown||t.data||t.carried)?`<details><summary>补录与修改</summary><div class="row">${t.data||t.carried?btn('下载已有记录','simpleDown','FileDown','',courseKey(t)+' data-ids="'+t.id+'" data-mode="current"'):''}${t.rule.breakdown?btn('下载分项模板','simpleDown','FileDown','',courseKey(t)+' data-ids="'+t.id+'" data-mode="items"'):''}</div><p class="subtext">本班改分请重新上传完整名单，系统保留旧版本。</p></details>`:''}
    ${t.report?.count_issue?'<p class="warning">有效问卷超过成绩人数，暂停合成。请核对名单并联系管理员。</p>':t.report?.publication?`<p class="subtext">管理员已发布自评 · ${t.report.publication.received} 份有效问卷。请在对应的汇总报告中核对结果和第五部分。</p>`:''}</section>`
}
function compareTables(t){
  const m=t.report.automatic,p=t.report.publication,f=m.fusion
  const table=(labels,rows)=>`<div class="overflow"><table class="slim compare"><thead><tr>${labels.map(x=>`<th>${e(x)}</th>`).join('')}</tr></thead><tbody>${rows.map(row=>`<tr>${row.map(v=>`<td>${e(v)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`
  if(standardReport(t)){
    const groups=t.classes, a=t.data.avg
    const spread=m.goals.map((_,i)=>{
      const values=groups.map(c=>c.avg.goals[i])
      return Math.max(...values)-Math.min(...values)
    })
    const summary=t.is_teaching?'所教班合计':'课程整体'
    return `<div class="classCompare pilotDetails">
      <h3>五级匿名自评</h3>
      <p class="pilotSwipe">左右滑动表格查看全部数据</p>
      ${table(['课程目标','A 完全实现','B 较好实现','C 基本实现','D 较差实现','E 完全没有实现','自评值'],p.counts.map((row,i)=>[m.goals[i].label,...row,g(f.student[i])]))}
      <p class="subtext">各档按人数列示。${fiveRule}。${p.scope==='course'?'全课只计算一次。':'合并所属各班实际有效答卷，按各档人数计算。'}</p>
      <h3>教学班考核对照</h3>
      <p class="subtext">按学生原始成绩汇总。各班只比较考核表现，最终评价以全课综合达成度为准。</p>
      ${table(['教学班','任课教师','人数','总评均分',...m.goals.map((_,i)=>'L'+(i+1)),'考核加权值'],
        [...groups.map(c=>[[c.grade,c.name].filter(Boolean).join(' '),c.teacher,c.count,num(c.avg.total),...c.avg.goals.map(g),g(c.avg.overall)]),
        [summary,'',t.count,num(a.total),...a.goals.map(g),g(a.overall)],...(groups.length>1?[['班间极差','','','',...spread.map(g),'']]:[])])}
      ${t.is_summary&&t.faculty.length>1?`<h3>任课教师考核汇总</h3>${table(['任课教师','所教班级','人数','总评均分','考核加权值'],
        t.faculty.map(q=>[q.leader_name,q.class_names,q.count,num(q.average),g(q.direct)]))}`:''}
      <details class="trace"><summary>查看成绩版本与问卷编号</summary>
        ${table(['教学班','成绩版本',p.scope==='course'?'共用问卷':'问卷编号'],groups.map(c=>[c.name,'V'+c.version,c.survey]))}</details>
    </div>`
  }
  return `<div class="classCompare">
    <h3>${p.scope==='course'?'全课统一':t.is_teaching?'所教班级':'全课'}匿名自评 · ${p.received} 份有效问卷</h3>
    ${table(['目标','A 完全实现','B 较好实现','C 基本实现','D 较差实现','E 完全没实现'],p.counts.map((x,i)=>['L'+(i+1),...x]))}
    <h3>教学班对比</h3>
    <p class="subtext">考核汇总 ${t.count} 名学生的原始成绩，自评汇总 ${p.received} 份有效问卷。逐个目标合成后，按大纲权重计算达成度。</p>
    ${table(['教学班','任课教师','人数','问卷','均分','考核','自评','综合'],[...t.classes.map(c=>[[c.grade,c.name].filter(Boolean).join(' '),c.teacher,c.count,c.common?'全课共用':c.received,num(c.avg.total),g(c.avg.overall),g(c.mix.student_overall),g(c.mix.overall)]),[t.is_teaching?'所教班合计':'课程整体','',t.count,p.received,num(t.total),g(t.data.avg.overall),g(f.student_overall),g(f.overall)]])}
    <h3>各班分目标达成度</h3>
    ${table(['教学班','成绩版 / 问卷',...m.goals.map((o,i)=>'L'+(i+1))],[...t.classes.map(c=>[c.name,'V'+c.version+' / '+(c.common?'':'S')+c.survey,...c.mix.goals.map(x=>g(x))]),[t.is_teaching?'所教班合计':'课程整体','',...f.goals.map(x=>g(x))],['班间极差','',...m.goals.map(o=>g(o.spread))]])}
    <p class="subtext">${e(m.comparison)}</p>${t.is_summary?instructorComparison(t):''}</div>`
}
function instructorComparison(t){
  const f=t.report.automatic.fusion
  return `<h3>任课教师对比</h3><div class="overflow"><table class="slim compare">
    <thead><tr><th>任课教师</th><th>班数</th><th>学生</th><th>有效问卷</th><th>均分</th><th>考核</th><th>自评</th><th>综合</th></tr></thead>
    <tbody>${t.faculty.map(r=>`<tr><td>${e(r.leader_name)}</td><td>${r.class_count}</td><td>${r.count}</td><td>${t.common?'全课共用':r.received}</td><td>${num(r.average)}</td><td>${g(r.direct)}</td><td>${g(r.student)}</td><td>${g(r.overall)}</td></tr>`).join('')}
    <tr><td>全课汇总</td><td>${t.classes.length}</td><td>${t.count}</td><td>${t.report.publication.received}</td><td>${num(t.total)}</td><td>${g(t.data.avg.overall)}</td><td>${g(f.student_overall)}</td><td>${g(f.overall)}</td></tr>
    </tbody></table></div><p class="subtext">全课考核按全部学生成绩计算，自评按实际有效答卷计算。</p>`
}
function gradeReadout(t){
  if(!t.assessment)return ''
  const a=t.assessment.avg
  return `<section class="paper section results" id="gradeReadout"><h2>所教班级考核汇总</h2>
    <p class="subtext">${t.classes.length} 个班 · ${t.count} 名学生。匿名自评核对完成后再计算综合达成度。</p>
    <div class="metrics">${[['总评均分',num(a.total)],['考核达成度',g(a.overall)],...a.goals.map((v,i)=>['目标 '+(i+1),g(v)])].map(([name,value])=>`<div><small>${name}</small><strong>${value}</strong></div>`).join('')}</div></section>`
}
function teacherReflections(t){
  return `<section id="reflection" class="reflection">${sectionHead('五','任课教师分析与持续改进','按任课教师分别归档')}
    ${t.faculty.map(q=>`<details class="staffNotes"><summary>${e(q.leader_name)} · ${q.class_count} 个班　${e(phase(q))}</summary>
      <p class="muted">${e(q.class_names)}${q.overall!=null?'　·　所教班级综合值 '+g(q.overall):''}</p>
      ${q.comments?q.comments.map((s,i)=>`<div class="reflectionField"><b>${e(t.report.sections[i])}</b><p>${e(s)}</p></div>`).join('')+`<small>归档 ${e(q.id.toUpperCase())} · V${q.version}　${q.approvals.map(s=>e(s.name)+' '+e(s.time)).join(' · ')}</small>`:'<p class="subtext">该教师报告归档后自动显示分析内容。</p>'}
      ${t.can_open_faculty?courseLink(q):''}</details>`).join('')}</section>`
}
async function openCourse(id,data){
  const seq=++ticket,t=data||await req('course-runs/'+id)
  if(seq!==ticket)return
  task=t
  if(location.hash!=='#course-'+id)history.pushState(null,'','#course-'+id)
  const finalReport=standardReport(t)&&t.state==='archived'&&(t.is_summary||t.is_teaching)
  const reportTitle=t.is_teaching?'任课教师报告':t.is_summary?'全课汇总':'课程总报告'
  document.title=t.title+' · '+reportTitle
  const current=!t.changes?.waiting&&user.role===t.state&&['office','dept'].includes(t.state)
  const sign=current?(t.changes&&!t.changes.left?'':actionBtn('return'))+actionBtn(user.role==='office'?'approve':'confirm'):''
  const next=user.roles.includes(t.state)&&t.my_roles.includes(t.state)&&user.role!==t.state?btn('切换到'+roles[t.state],'identity','ArrowRight','primary','data-id="'+t.state+'"'):''
  const tip=t.issues.length?'等待资料齐全':t.can_write?(t.report.ready?'已保存第五部分，请核对后签名提交':'请填写第五部分，核对后签名提交'):phase(t)
  const review=t.can_write?btn(t.report.ready?'核对并签名':'填写第五部分','toWriting','PenLine','primary'):''
  const last=t.events.at(-1)
  $('#main').innerHTML=`<div class="crumb">${link('返回列表','home','ArrowLeft')} <span>${e(t.term)}</span></div>
    <div class="titleRow between"><div><div class="row"><h1>${e(t.title)} · ${reportTitle}</h1><span class="badge ${t.state}">${phase(t)}</span></div>
    <p>${e(t.code)}　·　${t.classes.length} 个班　·　${t.is_teaching?'任课教师':'课程负责人'} ${e(t.leader_name)}　·　V${t.version}</p>
    <p>教研室主任 ${e(t.office_name)}　·　系主任 ${e(t.dept_name)}${t.shared_roles.length?'　·　兼任者请切换身份分别签名':''}</p></div>
    <div class="row">${t.is_teaching?'':surveyCourseButton(t)}${t.summary_id?link('全课汇总','run','ChevronRight',courseKey({id:t.summary_id})):''}${t.state==='archived'?runPDF(t):''}${btn('刷新','reload','RefreshCw')}</div></div>
    ${t.is_summary&&!finalReport?`<section class="paper section"><div class="between"><h2>教师报告进度</h2><b>已归档 ${t.faculty.filter(q=>q.state==='archived').length} / ${t.faculty.length} 份</b></div>
    <p class="subtext">每位任课教师独立填写第五部分、签名提交。全部教师报告归档后，系统自动生成全课汇总，无需重复签字。</p>
    ${t.can_open_faculty?facultyRows(t):''}</section>`:''}
    ${err()}${changeBlock(t)}${last?.action==='return'?`<div class="warning">退回原因　${e(last.note)}</div>`:''}
    ${t.report.stale?'<div class="warning">成绩、自评或课程配置已更新。请对照新结果修改第五部分，再次保存后签名。</div>':''}
    ${t.issues.length&&t.report.template_version?`<p class="subtext">学院模板 ${e(t.report.template_version)}　·　${t.rule.pending?'本课有待核定的考核依据，暂不计算整体值或归档。':'核齐成绩与问卷后，系统自动生成前四部分。'}</p>`:''}
    ${gradeReadout(t)}
    ${t.issues.length?`<section class="paper section"><h2>各班进度</h2><p class="subtext">${t.is_teaching?'所教各班成绩齐全、管理员发布自评后即可填写第五部分，无需等待其他教师。':t.is_summary?'全部班级的成绩和自评齐全后，系统自动合并原始数据。':'全部授课班级资料齐全后由课程负责人填写第五部分。'}</p>
      <div class="runCards">${t.classes.map(c=>`<article><div><h3>${e(c.grade)} ${e(c.name)} · ${e(c.teacher)}</h3>
        <small>${c.count} 人　·　${c.common?'已发布全课问卷':pilotSix(t.code)&&!c.received?'待发布全课问卷':c.received+' 份有效问卷'}</small></div><span>${e(c.issues.join('，')||'资料已齐')}</span></article>`).join('')}</div></section>`:
    `${finalReport?'':`<div class="next between"><div><h3>${tip}</h3><p>${t.count} 名学生　·　${t.report.publication.received} 份有效问卷　·　${t.is_teaching?'所教班达成度':'整体达成度'} ${g(t.overall)}</p></div><div class="row">${next}${review}</div></div>`}
    ${documentView(t)}`}
    ${finalReport&&t.is_summary&&t.can_open_faculty?`<section class="paper section"><h2>已签批的教师报告</h2>${facultyRows(t)}</section>`:''}
    ${logBlock(t)}
    ${current?`<section class="paper section between"><h2>${t.is_teaching?'教师报告签批':'整门课程签批'}</h2><div class="row">${sign}</div></section><div class="phoneActions">${sign}</div>`:''}`
  window.scrollTo(0,0)
  updateCounts().catch(()=>{})
}
async function signRun(t,action,note){
  await req('course-runs/'+t.id+'/action',{token:t.report.token,action,note,signature:signData})
  modal.close();signData=[]
  await openCourse(t.id)
  toast(({confirm:'已确认归档，可下载报告',approve:'已通过，等待系主任确认',submit:'已提交至教研室主任',return:t.is_teaching?'已退回对应任课教师':'已退回课程负责人'})[action])
}
document.addEventListener('change',ev=>{
  if(ev.target.matches('#allRuns,.runTick')){
    const all=$$('.runTick')
    if(ev.target.id==='allRuns')all.forEach(x=>x.checked=ev.target.checked)
    const checked=all.filter(x=>x.checked).length
    $('#allRuns').checked=checked===all.length
    $('#allRuns').indeterminate=checked>0&&checked<all.length
    $('#runBatch').disabled=!checked
  }
})
