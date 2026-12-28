'use strict'
const publishedText=a=>a.common?'全课自评 '+a.received+' 份':pilotSix(a.code)&&!a.published?'全课自评待发布':'自评 '+a.published+'/'+a.class_count+' 班'
const pilotSix=code=>!demo||['27D52941','27D5874a','27D5484a','27D52580','27D81040','27D51340'].includes(code)
let authList=null,pollList=null,decisionQueue=[]
const codeInput=()=>`<label class="keyField">四位年度码<input type="password" inputmode="numeric" autocomplete="off" name="pin" pattern="[0-9]{4}" minlength="4" maxlength="4" required placeholder="· · · ·" aria-label="四位年度码"></label>`
function loginCard(manager){
  return `<section class="entry staffEntry" aria-labelledby="entryTitle">
    <div class="between"><h2 id="entryTitle">${manager?'管理与审批':'教师登录'}</h2>
      ${manager?link('教师登录','roles','ArrowLeft'):link('管理与审批','passwordLogin','KeyRound')}</div>
    <p id="notice">${manager?'供超级管理员、管理员和两级主任使用。':'一人一码，可进入本学年所授的全部课程。'}</p>
    ${manager?`<form id="login" class="stack">
      <div><label for="accountID">账号</label><div class="field">${icon('UserRound',19)}<input id="accountID" name="username" autocomplete="username" placeholder="请输入账号" maxlength="40" autocapitalize="none" spellcheck="false" required></div></div>
      <div><label for="staffPassword">密码</label><div class="field password">${icon('LockKeyhole',19)}<input id="staffPassword" name="password" autocomplete="current-password" type="password" placeholder="请输入密码" maxlength="128" required>${link('','peek','Eye','aria-label="显示密码" aria-controls="staffPassword"')}</div></div>
      ${err()}<button class="btn primary long"><span>登录系统</span>${icon('ArrowRight',20)}</button></form>
      ${demo&&!wifi?`<div class="tryStaff"><small>模拟体验</small>${['admin','office','dept'].map(k=>link(roles[k],'switch','',`data-id="${k}"`)).join('')}</div>`:''}`:
      `<form id="portalEntry" class="stack">${codeInput()}
      ${err()}<button class="btn primary long">进入我的课程 ${icon('ArrowRight',20)}</button></form>`}
    <a class="studentLink" href="/self.html"><span class="capMark">${icon('GraduationCap',23)}</span><span><strong>学生匿名调查</strong><small>无需登录，选择所学课程直接填写</small></span>${icon('ChevronRight',18)}</a>
  </section>`
}
function inkBox(){
  return `<div><div class="between"><b>${e(user.name)} · ${roles[user.role]}签名</b>${link('重签','clear','RotateCcw')}</div>
    <div class="pad"><canvas id="ink" width="1500" height="500" aria-label="手写签名区"></canvas><span id="inktip">可在此手写，也可上传签名图片</span></div>
    <small>${demo?'仅限练习，请勿使用真实签名。':'请手写或上传本人签名，核对后提交。'}</small></div>`
}
function enrollInk(){
  signData=[]
  $('#main').innerHTML=`<section class="paper section firstSign">
    <div class="between"><h2>首次登录 · 登记签名</h2>${link('退出','logout','LogOut')}</div>
    <p class="subtext">请核对姓名和工号 ${e(user.name)} · ${e(user.username)}。若信息有误，请退出并联系管理员。</p>
    <form id="portalEnroll" class="stack">${inkBox()}
      <label class="accept"><input type="checkbox" required>我同意保存此签名。以后提交本人任教的各门课程报告时，需逐份确认使用。</label>
      ${err()}<button class="btn primary long" id="signOK" disabled>保存签名，进入我的课程</button></form></section>`
  bindInk()
}
function savedSign(){
  signData=[]
  popup('核对并签名',`<form id="portalSign" class="stack" data-id="${task.id}" data-rev="${e(task.report.token)}">
    <div class="signMeta"><strong>${e(task.title)} · ${e(user.name)} · V${task.version}</strong>
      <p>${e(task.term)} · ${task.classes.length} 个班 · ${task.count} 人 · 综合达成度 ${g(task.overall)}</p></div>
    <label>本次签名方式<select name="method"><option value="saved">使用已登记的常用签名</option><option value="fresh">重新手写或上传签名图片</option></select></label>
    <div class="freshInk" hidden>${inkBox()}<small>本次签名不会替换常用签名。</small></div>
    <label>提交说明（选填）<input name="note" maxlength="180"></label>${codeInput()}
    <label class="accept"><input required type="checkbox">确认使用本人所选签名，仅签署当前版本的报告。</label>
    <p class="subtext">提交后成绩和分析将锁定，修改需要解锁并重新签批。</p>${saveBtn('签名提交')}</form>`,'signDialog')
  if(!user.can_reuse){
    const form=$('#portalSign')
    form.elements.method.querySelector('[value="saved"]').remove()
    form.querySelector('.freshInk').hidden=false
  }
  bindInk()
}
function changeBlock(t){
  const m=t.changes, past=t.past||[]
  if(!m&&!past.length)return ''
  const self=user.by_code&&t.is_teaching&&user.id===t.leader
  const title=m?.waiting?'修改申请待教研室主任审批':t.state==='archived'?'已归档 · 修改须审批':m?.can_unlock||m?.can_request?'已提交 · 仅可查看':'修改记录'
  const status={self:'自主解锁',pending:'等待审批',denied:'已驳回',approved:'已同意修改'}
  return `<section class="paper section lockCard">
    ${m?`<div class="between"><div><h3>${title}</h3><p class="subtext">${m.after_archive?'归档后的修改均须审批，保留原版并重新签批。':`归档前可自主解锁 ${m.left} / 3 次。草稿保存不扣次数。`}</p></div>
      ${self&&(m.can_unlock||m.can_request)?btn(m.can_unlock?'解锁修改':'申请修改','portalChange','PenLine','',`data-id="${m.can_unlock?'self':'request'}"`):''}</div>
      ${m.history.length?`<details><summary>修改记录 · ${status[m.history[0].status]}</summary>${m.history.map(r=>`<p>V${r.version} · ${status[r.status]} · ${e(r.created)}　${e(r.reason)} ${r.note?' / '+e(r.note):''}</p>`).join('')}</details>`:''}`:''}
    ${past.length?`<div class="row"><b>历史归档</b>${past.map(r=>btn('V'+r.version+' · '+e(r.archived),'portalPast','Download','link',`data-id="${r.version}"`)).join('')}</div>`:''}</section>`
}
async function officeChanges(){
  const box=$('#decisionQueue')
  const rows=await req('office/changes')
  if(!box?.isConnected)return
  decisionQueue=rows
  box.innerHTML=rows.length?`<section class="paper section"><h2>修改申请<em>${rows.length}</em></h2>${rows.map(r=>`<article class="between portalRow">
    <div><b>${e(r.title)} · ${e(r.name)} · V${r.version} · ${states[r.state]}</b><small>${e(r.term)}　${e(r.created)}</small><p>${e(r.reason)}</p></div>
    <div class="row">${link('查看报告','run','','data-id="t'+r.report+'"')}${btn('审批申请','portalOffice','PenLine','primary',courseKey(r))}</div></article>`).join('')}</section>`:''
}
function showOffice(r){
  signData=[]
  popup('审批修改申请',`<form id="portalOffice" class="stack" data-id="${r.id}" data-version="${r.version}">
    <p>${e(r.name)} · ${e(r.title)} · V${r.version}　${e(r.reason)}</p>
    <label>审批结果<select name="result" required><option value="">请选择</option><option value="allow">同意本次修改，重新签批</option><option value="deny">驳回申请，维持原状态</option></select></label>
    <label>审批意见（驳回时必填）<input name="note" maxlength="180"></label>
    ${inkBox()}${err()}<div class="end">${btn('取消','close')}<button id="signOK" disabled class="btn primary">签名确认</button></div></form>`,'signDialog')
  bindInk()
}
async function portalTools(tab){
  const box=$('#adminTools')
  if(tab==='appointments')return appointmentPanel(box)
  if(tab==='faculty'){
    const previous=$('#facultyPeriod')?.value
    const [data,annual]=await Promise.all([req('admin/faculty'),req('admin/teacher-exports')])
    if(!box.isConnected)return
    data.groups=annual.groups
    data.card_url=annual.card_url
    authList=data
    const rows=data.items.slice().sort((a,b)=>Number(b.loads.some(q=>pilotSix(q.code)))-Number(a.loads.some(q=>pilotSix(q.code))))
    box.innerHTML=`<section class="paper section">
      <div class="between"><h2>教师授权 · ${data.year}–${data.year+1} 学年</h2>${wifi?'':btn('新增教师','newuser','Plus')}</div>
      ${annual.groups.length?`<section class="annualTools" aria-label="教师模板与批量授权">
        <div class="annualHead"><label>学年或学期<select id="facultyPeriod">${annual.groups.map(g=>opt(g.key,g.label,previous)).join('')}</select></label><p id="facultyStats" aria-live="polite"></p></div>
        <div class="annualChoice"><div><b>教师成绩模板</b><p>可逐人分发。每位教师每门课一份空表，教师也能自行下载。</p></div>
          ${btn('导出教师模板包','portalTemplates','FileDown')}</div>
        <div class="annualChoice"><div><b>年度码 · 管理员专用</b><p id="facultyKeyHint"></p></div>
          ${btn('批量签发与导出','portalKeys','KeyRound')}</div>
        <div class="annualChoice cardDownload">
          <div><b>教师登录卡</b><p id="cardHint"></p><div id="cardWait"></div>
            <p>压缩包内含个人年度码，请解压后逐人私发。</p></div>
          ${btn('下载全部登录卡','portalCards','FileDown','primary','id="downloadAllCards"')}
        </div>
      </section>`:''}
      <p class="subtext">工号跟随本人。每年 9 月 1 日旧码到期，需重新签发。请将四位年度码单独交给本人。教师只能管理本人所授班级。</p>
      <div class="overflow"><table class="staffGrid"><thead><tr><th>姓名 / 工号</th><th>授课与班数</th><th>授权情况</th><th>签名</th><th>操作</th></tr></thead>
      <tbody>${rows.map(personRow).join('')}</tbody></table></div></section>`
    if(annual.groups.length){
      $('#facultyPeriod').onchange=showFacultyScope
      showFacultyScope()
    }
  }else{
    const data=await req('admin/whole-polls')
    if(!box.isConnected)return
    pollList=data
    box.innerHTML=`<section class="paper section">
      <div class="between"><h2>全课匿名问卷</h2>${data.available.length?btn('开通问卷','portalNewPoll','Plus','primary'):''}</div>
      <p class="subtext">学生从同一入口选择课程，无需登录。每门课单独回收、发布，汇总结果同步到本课所有教师的报告。</p>
      ${data.groups.map(pollRow).join('')||empty('暂无问卷',data.available.length?'勾选课程即可开放学生入口。':'请先在教学班管理配置本学期的课程。')}</section>`
  }
}
function facultyScope(){
  return authList.groups.find(g=>g.key===$('#facultyPeriod').value)
}
function showFacultyScope(){
  const g=facultyScope()
  const count=mode=>g.people.filter(p=>p.mode===mode).length
  $('#facultyStats').textContent=g.people.length+' 位教师 · '+g.courses+' 门课 · '+g.files+' 份 Excel'
  cardScope(g)
  $('[data-do="portalKeys"]').innerHTML=icon('KeyRound',18)+(count('issue')?'批量签发与导出':'换发年度码')
  $('#facultyKeyHint').textContent=g.allow_issue?
      count('issue')+' 人可签发，'+count('resend')+' 人已签发。下载模板或登录卡均不会换码。':'请在本学年开放的课程中签发。'
  $('[data-do="portalKeys"]').disabled=!g.allow_issue||!count('issue')&&!count('resend')
}
function facultyBatchForm(g){
  const modes=[['issue','签发新码'],['resend','换发年度码（旧码作废）']].filter(([mode])=>g.people.some(p=>p.mode===mode))
  if(!g.allow_issue||!modes.length)throw Error('本期暂无可批量签发的教师。')
  popup('批量签发教师年度码',`<form id="portalBatch" class="stack">
    <div class="between"><b>${e(g.label)}</b><select aria-label="签发方式" name="mode">${modes.map(([m,text])=>opt(m,text,modes[0][0])).join('')}</select></div>
    <div id="keyPeople"></div>
    <label class="accept"><input type="checkbox" name="confirmed" required>我已核对所选教师、工号及授课班级。凭证表仅供管理员保管，每次只发本人信息。</label>
    <div aria-live="polite" id="keyProgress"></div>${saveBtn('签发并下载 Excel')}</form>`,'wide')
  const form=$('#portalBatch'),box=$('#keyPeople'),submit=$('.btn.primary',form)
  form.group=g
  function draw(){
    const mode=form.elements.mode.value,rows=g.people.filter(p=>p.mode===mode)
    const note=mode==='resend'?'换发后，所选教师原有的年度码立即失效，需重新登录。':'跳过已签发、冻结和撤销的当年账号，续发保留已登记签名。'
    form.elements.confirmed.checked=false
    box.innerHTML=`<p class="subtext">${note} 本学年 8 月 31 日结束后失效。</p>
      ${rows.some(p=>p.temporary)?'<p class="tempNumbers">pe26t 开头为临时工号，更正工号后须重新授权。</p>':''}
      <div class="keyList"><label class="accept"><input type="checkbox" id="allFaculty" checked>全选　本次可选 ${rows.length} 人</label>
      ${rows.map(p=>`<label class="personSelect"><input type="checkbox" name="people" value="${p.id}" ${mode==='issue'?'checked':''}>
        <span><b>${e(p.name)}</b><small>${e(p.number)}</small></span>
        <span>${p.courses.map(c=>`<b>${e(c.title)}</b><small>${g.terms>1?e(c.term)+' · ':''}${e(c.classes.join('、'))}</small>`).join('')}</span>
        <small>${e(p.state)}</small></label>`).join('')}</div>`
    const all=$('#allFaculty'),choices=$$('input[name="people"]',box)
    function update(){
      const n=choices.filter(x=>x.checked).length
      all.checked=n===choices.length;all.indeterminate=n>0&&!all.checked
      submit.disabled=!n
      submit.textContent=(mode==='resend'?'换发':'签发')+' '+n+' 人并下载 Excel'
    }
    all.onchange=()=>{for(const el of choices)el.checked=all.checked;update()}
    for(const el of choices)el.onchange=update
    update()
  }
  form.elements.mode.onchange=draw
  draw()
}
async function submitFacultyBatch(form){
  if(form.dataset.busy)return
  const g=form.group,ids=new FormData(form).getAll('people').map(Number)
  if(!ids.length)throw Error('请先勾选要签发的教师。')
  const mode=form.elements.mode.value,year=authList.year
  const scope={key:g.key,revision:g.revision,year,mode,ids,confirmed:form.elements.confirmed.checked}
  const activeSession=session
  form.dataset.busy='1'
  const cancel=ev=>ev.preventDefault()
  modal.addEventListener('cancel',cancel)
  const controls=$$('input,button,select',modal).filter(el=>!el.disabled)
  controls.forEach(el=>el.disabled=true)
  $('#keyProgress').textContent='正在签发，请保持窗口开启…'
  let blob
  try{blob=await req('admin/teacher-exports/keys',scope,'blob')}
  finally{
    modal.removeEventListener('cancel',cancel)
    controls.forEach(el=>el.disabled=false)
    delete form.dataset.busy
    if(form.isConnected)$('#keyProgress').textContent=''
  }
  if(!form.isConnected||!modal.open||session!==activeSession||user?.role!=='admin')return
  popup('已签发 '+ids.length+' 位教师的年度码',`<div class="stack">
    <p>已请求下载管理员专用 Excel。请先确认文件已保存，再关闭此窗口。关闭后可在“教师授权”下载登录卡，无需重新签发。</p>
    <p class="tempNumbers">请将四位年度码私下交给本人，勿转发整表。</p>
    <div class="end"><button class="btn" id="keyRetry">再次下载本批 Excel</button>${btn('已保存','close','','primary')}</div></div>`)
  const save=()=>{
    if(!modal.open||activeSession!==session||user?.role!=='admin')return
    const link=document.createElement('a')
    link.download='管理员专用_教师授权_'+year+'学年_'+ids.length+'人.xlsx'
    link.href=URL.createObjectURL(blob)
    document.body.append(link);link.click();link.remove()
    setTimeout(()=>URL.revokeObjectURL(link.href),30000)
  }
  $('#keyRetry').onclick=save
  save()
  await portalTools('faculty')
}
function personRow(p){
  const loads=p.loads.filter(x=>pilotSix(x.code))
  const before=p.year&&p.year!==authList.year
  const state=!p.active?'已停用':!p.enabled?'待授权':before?'学年到期':p.failures>=5?'已冻结':'已签发'
  const doKey=(t,mode)=>btn(t,'portalGrant','','link',`data-id="${p.id}" data-mode="${mode}"`)
  return `<tr><td><b>${e(p.name)}</b><small>${e(p.username)}</small>${/^pe26t\d+$/i.test(p.username)?doKey('核对正式工号','number'):''}</td>
    <td>${(loads.length?loads:p.loads).map(x=>`<span title="${e(x.term)}">${e(x.title)} · ${x.n} 个班 <small>${e(x.term)}</small></span>`).join('')||'暂无授课'}<div data-teacher="${p.id}"></div></td>
    <td>${state}</td><td>${p.registered?'已登记':'未登记'}</td>
    <td>${p.active?doKey(p.enabled?'换发年度码':'签发年度码','issue')+(p.registered?doKey('重置签名','replace'):'')+(p.enabled?doKey('撤销','revoke'):''):'—'}</td></tr>`
}
function grantForm(p,mode){
  const number=mode==='number'
  const msg={number:'请与人事名单核对。临时编号只能更正一次，保留课程与报告关联，并撤销原授权。',issue:'请核对身份。原码立即失效，保留已登记签名。若仅需再次下载登录卡，请取消。',replace:'清除常用签名并换发年度码。本人下次登录须重新登记签名。',revoke:'立即退出教师端、作废年度码并清除可复用签名。已签批材料将保留。'}
  popup({number:'核对正式工号',issue:'签发年度码',replace:'重置常用签名',revoke:'撤销教师授权'}[mode],`<form id="portalGrant" data-id="${p.id}" data-mode="${mode}" class="stack">
   <b>${e(p.name)} · ${e(p.username)} · ${authList.year}–${authList.year+1} 学年</b><p>${msg[mode]}</p>
   ${number?field('staff_number','正式工号','请保留前导零')+field('repeat','再次输入工号'):''}${saveBtn('确认')}</form>`)
}
function granted(p,res){
  popup('授权成功 · 请妥善保管',`<div class="stack"><b>${e(p.name)} · ${e(p.username)} · ${res.year}–${res.year+1} 学年</b>
    <div class="keyResult"><small>四位年度码</small><strong>${e(res.pin)}</strong></div>
    <p>有效期至 ${res.year+1} 年 8 月 31 日。请私下交给本人，首次登录即可登记签名。</p>
    ${btn('我已妥善记录','close','','primary long')}</div>`)
}
function pollRow(r){
  const command=(label,mode,style='')=>btn(label,'portalPoll','',style,courseKey(r)+' data-mode="'+mode+'"')
  const active=r.status==='open'
  return `<article class="portalRow" data-poll="${r.id}"><div class="between"><div><small>${e(r.term)} · ${e(r.grade)}</small>
    <h3>${r.courses.map(a=>e(a.title)).join('、')}</h3><p>${({open:'回收中',closed:'已收卷，待发布',published:'已发布给任课教师'})[r.status]}　${r.received} / ${r.capacity} 份 · 自评占 ${r.courses[0].ratio}%${active?' · 收卷后查看分布':''}</p></div>
    <div class="row">${active?command('展示二维码','qr')+(r.received?command('结束回收','close','primary'):(r.direct?'':command('重发匿名码','reissue','link'))+command('撤销问卷','cancel','link')):r.status==='closed'?command('发布汇总','publish','primary'):''}</div></div>
    ${r.received&&!active?`<details><summary>查看各课程五档分布</summary>${r.courses.map(a=>`<h3>${e(a.title)}</h3>
    <div class="overflow"><table><thead><tr><th>目标</th>${['完全实现','较好实现','基本实现','较差实现','完全没实现','自评值'].map(n=>'<th>'+n+'</th>').join('')}</tr></thead>
    <tbody>${a.summary.counts.map((values,i)=>`<tr><td>${e(a.questions[i].label)} · ${e(a.questions[i].topic)}</td>${values.map(v=>`<td>${v}</td>`).join('')}<td>${g(a.summary.values[i])}</td></tr>`).join('')}</tbody></table></div>`).join('')}</details>`:''}</article>`
}
function newPoll(pick){
  const data=pollList.available
  const first=data.find(x=>x.id==pick)||data[0]
  if(!first)throw Error('暂无可开通的课程。')
  const terms=Array.from(new Set(data.map(x=>x.term)))
  popup('开通全课匿名问卷',`<form class="stack" id="portalNewPoll">
    <label>学期<select name="semester">${terms.map(t=>opt(t,t,first.term)).join('')}</select></label>
    <div id="available"></div>
    <div>
      <label>学生自评占比（%）<input type="number" name="ratio" value="20" min="0.01" max="99.99" step="0.01" required></label></div>
    <label class="accept"><input type="checkbox" required>我已核对各门课的年级和人数，确认开放。</label>
    ${saveBtn('开放所选课程')}</form>`,'wide')
  const form=$('#portalNewPoll')
  const draw=()=>{
    const chosen=data.filter(x=>x.term===form.elements.semester.value)
    const a=chosen.find(x=>x.id==pick)||chosen[0]
    $('#available').innerHTML=`<p class="subtext">可多选，每门课按各自修读人数收卷。展开题目可预览问卷。</p>${chosen.map(x=>`<div class="pollChoice">
       <label class="accept"><input type="checkbox" name="courses" ${x.grade?"":"disabled"} value="${x.id}" ${x.id===a.id?'checked':''}>${e(x.title)} · ${e(x.grade||'待配置年级')} · ${x.capacity||'待核'} 人</label>
       ${x.capacity?'':`<label>修读人数<input type="number" name="size-${x.id}" min="1" max="3000"></label>`}
       <details><summary>${x.questions.length} 题</summary>${x.questions.map((q,i)=>`<p>L${i+1}　${e(q)}</p>`).join('')}</details></div>`).join('')}`

  }
  form.elements.semester.onchange=draw
  draw()
}
async function showTickets(r){
  const local=/^https?:\/\/(127\.0\.0\.1|localhost)[:/]/.test(r.url)
  popup('学生匿名调查入口',`<div class="stack">
    <p>${e(r.grade)} · ${r.courses.map(x=>e(x.title)).join('、')}</p>
    ${local?'<p class="warning">当前链接仅本机可用。手机扫码请使用校园 HTTPS 站点。</p>':''}
    <img id="wholeQR" width="180" height="180" alt="共用问卷入口"><input aria-label="问卷链接" value="${e(r.url)}" readonly>
    <p>${r.direct?'学生扫码后选择所学课程，逐门提交。仅限同一浏览器每门课一次，请将入口发给修读学生。':'请向每人随机发放一个匿名码。'}</p>
    ${r.tickets?`<p class="hint">本次生成 ${r.tickets.length} 个匿名码。明文只提供一次，请立即下载。</p><a class="btn primary long" id="saveTickets" download="匿名码-${r.id}.txt">下载匿名码清单</a>`:''}
    ${btn('完成','close')}</div>`)
  const qr=$('#wholeQR')
  if(r.tickets){
    const data='\uFEFF'+r.term+'　'+r.grade+'　'+r.courses.map(q=>q.title).join('、')+'\r\n'+r.url+'\r\n每人随机领取一个，不记名。请勿公开本清单。\r\n\r\n'+r.tickets.join('\r\n')
    const a=$('#saveTickets')
    a.href='#'
    a.addEventListener('click',()=>{
      const link=URL.createObjectURL(new Blob([data],{type:'text/plain;charset=utf-8'}))
      a.href=link
      setTimeout(()=>URL.revokeObjectURL(link),30000)
    })
  }
  const b=await req('admin/whole-polls/'+r.id+'/qr',null,'blob')
  if(!qr.isConnected)return
  qr.src=URL.createObjectURL(b)
  qr.onload=()=>URL.revokeObjectURL(qr.src)
}
function pollAction(r,mode){
  if(mode==='qr')return showTickets(r)
  const labels={close:'结束回收',cancel:'撤销问卷',publish:'发布汇总',reissue:'重发匿名码'}
  const desc={close:'本轮停止接收答卷。请核对分布后再发布给教师。',cancel:'撤销后该问卷立即关闭。',publish:'将按课程发布给全部对应教师，自动参与各目标的合成。发布后本轮数据锁定。',reissue:'全部旧码失效，请重新下载并分发。'}
  popup(labels[mode],`<form id="portalPoll" class="stack" data-mode="${mode}" data-id="${r.id}">
    <b>${r.courses.map(c=>e(c.title)).join('、')}</b><p>有效问卷 ${r.received} / ${r.capacity} 份。${desc[mode]}</p>
    ${mode==='close'&&r.received<r.capacity?'<label class="accept"><input type="checkbox" name="partial" required>已核对未收齐的情况，仅按实际回收数计算。</label>':''}
    ${saveBtn(labels[mode])}</form>`)
}
async function portalClick(k,node,id){
  const mode=node.dataset.mode
  switch(k){
    case 'portalAppoint':return appointDialog(node)
    case 'portalCards':return downloadCards(node,id)
    case 'portalTemplates':{
      const {key,revision}=facultyScope()
      node.disabled=true
      try{await req('admin/teacher-exports/templates',{key,revision,teacher:id?Number(id):null},true)}
      finally{node.disabled=false}
      return
    }
    case 'portalKeys':return facultyBatchForm(facultyScope())
    case 'portalGrant':return grantForm(authList.items.find(x=>x.id==id),mode)
    case 'portalNewPoll':return newPoll()
    case 'portalPolls':
      if(task){view='polls';await home()}
      else{view='polls';adminPanel()}
      const options=await req('admin/whole-polls')
      if(!user||view!=='polls')return
      pollList=options
      if(options.available.some(x=>x.id==id))newPoll(id)
      else{
        const r=options.groups.find(row=>row.courses.some(x=>x.id==id))
        if(r)$('[data-poll="'+r.id+'"]')?.scrollIntoView({block:'center'})
        else toast('该课程已进入历史签批流程，请查看原有汇总。')
      }
      return
    case 'portalPoll':return pollAction(pollList.groups.find(x=>x.id==id),mode)
    case 'portalPast':return req('past/'+task.id+'/'+id,null,true)
    case 'portalOffice':return showOffice(decisionQueue.find(x=>x.id==id))
    case 'portalChange':
      return popup(id==='self'?'解锁修改':'申请修改',`<form id="portalChange" class="stack" data-mode="${id}" data-id="${task.id}" data-rev="${e(task.report.token)}">
      <p>${e(task.title)} · ${e(user.name)} · V${task.version}</p>
      <p>${id==='self'?'解锁本人的全部授课班成绩和第五部分，本次扣 1 次，剩余 '+(task.changes.left-1)+' 次。需要重新签批。':'申请送交本课教研室主任。批准后可修改一次，原归档会保留，修订后需重新签批。'}</p>
      ${field('reason','修改原因','请说明需要修正的地方','text',180)}${saveBtn(id==='self'?'确认解锁':'提交申请')}</form>`)
  }
}
async function portalSubmit(form,data){
  const {id,mode,rev}=form.dataset
  switch(form.id){
    case 'portalAppoint':return saveAppointment(form,data)
    case 'portalBatch':return submitFacultyBatch(form)
    case 'portalEntry':
      await req('teacher/enter',{pin:data.pin})
      reset();return start()
    case 'portalEnroll':
      await req('teacher/autograph',{ink:signData,consent:true});signData=[];return start()
    case 'portalSign':{
      const {proof}=await req('teacher/confirm-sign/'+id.slice(1),{pin:data.pin,revision:rev})
      await req('course-runs/'+id+'/action',{action:'submit',token:rev,consent:true,proof,note:data.note,signature:data.method==='fresh'?signData:null})
      modal.close();await openCourse(id);toast('已签名提交，等待教研室主任审批');return
    }
    case 'portalChange':
      await req('course-runs/'+id+'/change',{token:rev,mode,reason:data.reason})
      modal.close();await openCourse(id);toast(mode==='self'?'已解锁，可修改成绩和第五部分':'已送交教研室主任');return
    case 'portalOffice':
      await req('office/changes/'+id,{approve:data.result==='allow',note:data.note,signature:signData})
      modal.close();await home();toast('已处理修改申请');return
    case 'portalGrant':{
      const p=authList.items.find(x=>x.id==id)
      if(mode==='number'){
        if(data.staff_number!==data.repeat)throw Error('两次工号不一致。')
        await req('admin/faculty/'+id+'/number',{current:p.username,name:p.name,number:data.staff_number})
        modal.close();await home();toast('正式工号已关联');return
      }
      const res=await req('admin/faculty/'+id,{mode,year:authList.year})
      if(res.pin)granted(p,res)
      else{modal.close();toast('已撤销教师授权')}
      return portalTools('faculty')
    }
    case 'portalNewPoll':{
      const ids=new FormData(form).getAll('courses').map(Number)
      const first=pollList.available.find(x=>x.id===ids[0])
      if(!first)throw Error('请选择至少一门课程。')
      const selected=pollList.available.filter(x=>ids.includes(x.id))
      const courses=selected.map(q=>({id:q.id,grade:q.grade,capacity:q.capacity||Number(data['size-'+q.id])}))
      if(courses.some(q=>!q.capacity))throw Error('请补充所选课程的修读人数。')
      const r=await req('admin/whole-polls/direct',{term:first.term,ratio:+data.ratio,courses})
      await showTickets({...r.first,courses:selected,grade:[...new Set(selected.map(q=>q.grade))].join('、')})
      return portalTools('polls')
    }
    case 'portalPoll':{
      const v=pollList.groups.find(x=>x.id==id)
      const r=await req('admin/whole-polls/'+id,{action:mode,revision:v.revision,received:v.received,partial:!!data.partial})
      if(r.tickets)await showTickets(r)
      else{modal.close();toast('问卷状态已更新')}
      return portalTools('polls')
    }
  }
}
