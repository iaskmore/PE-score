'use strict'
const $=(s,p=document)=>p.querySelector(s), $$=(s,p=document)=>Array.from(p.querySelectorAll(s))
const root=$('#root'),modal=$('#modal')
const roles={teacher:'教师',office:'教研室主任',dept:'系主任',admin:'管理员'}
const states={included:'报告签批中',filed:'已归档',survey:'仅自评',empty:'未上传',draft:'草稿',office:'待教研室审批',dept:'待系主任确认',returned:'已退回',archived:'已归档'}
const roleIcons={teacher:'BookOpen',office:'ClipboardCheck',dept:'BadgeCheck',admin:'FolderArchive'}
const descriptions={teacher:'下载模板、上传成绩',office:'审批 · 兼任教师',dept:'确认 · 兼任教师',admin:'发起评价与管理归档'}
const actions={submit:'签名提交',approve:'审批通过',confirm:'确认归档',return:'退回修改'}
const escapeText=s=>String(s??'').replace(/[<>&"']/g,c=>({'<':'&lt;','>':'&gt;','&':'&amp;','"':'&quot;',"'":'&#39;'}[c]))
const e=escapeText
const num=(v,n=2)=>v==null?'—':Number(v).toLocaleString('en-US',{useGrouping:false,minimumFractionDigits:n,maximumFractionDigits:n})
const g=v=>num(v,4)
const percent=v=>v==null?'待核':Number(Number(v).toFixed(4))+'%'
const icon=(name,size=18)=>`<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${(ICONS[name]||[]).map(([tag,attrs])=>'<'+tag+' '+Object.entries(attrs).map(([k,v])=>k+'="'+v+'"').join(' ')+'/>').join('')}</svg>`
const btn=(text,action,ic='',cls='',rest='')=>`<button type="button" class="btn ${cls}" data-do="${action}" ${rest}>${ic?icon(ic):''}${text}</button>`
const link=(text,action,ic='',rest='')=>btn(text,action,ic,'link',rest)
const opt=(k,v,choice)=>`<option value="${e(k)}" ${k==choice?'selected':''}>${e(v)}</option>`
const badge=s=>`<span class="badge ${s}">${states[s]}</span>`
const err=()=>'<div class="error" role="alert" hidden></div>'
const setErr=(ex,p=root)=>{const box=$('.error',p);if(!box)return toast(ex.message||ex,true);box.textContent=ex.message||ex;box.hidden=false;box.scrollIntoView({block:'nearest'})}
const hideErr=(p=root)=>{if($('.error',p))$('.error',p).hidden=true}
let timer
function toast(txt,bad=false){
  const v=$('#toast')
  v.innerHTML=icon(bad?'AlertCircle':'CircleCheck')+e(txt)
  v.className='on'+(bad?' bad':'')
  clearTimeout(timer);timer=setTimeout(()=>v.className='',3500)
}
let registryRequested=location.hash==='#registry'
let user=null,session='',demo=false,wifi=false,entryUrl='',list=[],info={},task=null,decision='',choice=registryRequested?'admin':'teacher',view='tasks',term='',search='',status='',mark=new Set(),ticket=0,signData=[],page=0,studentSearch=''
function saveFile(blob,name){
  const a=document.createElement('a')
  a.href=URL.createObjectURL(blob);a.download=name;document.body.append(a);a.click();a.remove()
  setTimeout(()=>URL.revokeObjectURL(a.href),30000)
}
async function req(url,body,file=false){
  const headers={'X-Course-App':'1','X-Session':session}
  let data=body
  if(body&&!(body instanceof FormData)){headers['Content-Type']='application/json';data=JSON.stringify(body)}
  const r=await fetch('/api/'+url,{headers,method:body?'POST':'GET',body:data,cache:'no-store'})
  if(!r.ok){
    const msg=(await r.json().catch(()=>({}))).detail||'请求失败，请刷新后重试'
    if(r.status===401&&user){reset();loginPage()}
    throw Error(msg)
  }
  if(file==='blob')return r.blob()
  if(file){
    const name=decodeURIComponent((r.headers.get('Content-Disposition')||'').split("''").pop()||'下载')
    const blob=await r.blob()
    if(file==='attachment')return {blob,name}
    saveFile(blob,name)
    toast('已开始下载，请查看浏览器的下载列表')
    return
  }
  return r.json()
}
function reset(){
  if(modal.open)modal.close()
  authList=pollList=null;decisionQueue=[];user=task=null;info={};courseList=[];session=term=search=status='';view='tasks';mark.clear();list=[];ticket++;signData=[]
  history.replaceState(null,'',location.pathname)
}
function brand(){
  return '<div class="brand"><img src="/brand.svg" alt="" width="46" height="43"><div><strong>体育科学学院</strong><small>体育教育（师范）专业</small></div></div>'
}
function foot(){
  return '<footer><span>体育科学学院 · 课程评价系统</span><span>2026 版教学大纲</span></footer>'
}
const qrLink=()=>entryUrl?link('手机扫码','qr','QrCode'):''
const env=()=>wifi?'<span class="env">同网试用</span>':demo?'<span class="env">模拟体验</span>':''
function loginPage(password=registryRequested){
  document.title='课程评价系统 · 体育教育（师范）专业认证'
  document.body.className='front'
  root.innerHTML=`<div class="welcome">
    <header>${brand()}<nav class="accessBar" aria-label="入口帮助">${env()}${qrLink()}${link('<span>使用帮助</span>','help','CircleHelp','aria-label="使用帮助"')}</nav></header>
    <main class="loginGrid">
      <section class="intro" aria-labelledby="portalTitle">
        <div class="scene">
          <picture>
            <source media="(max-width: 660px)" srcset="/group-lesson-mobile.webp">
            <img src="/group-lesson.webp" fetchpriority="high" width="1774" height="887" alt="书页化作运动场，一位教师在左侧抬膝展臂，右侧七位学生分两排跟练。">
          </picture>
          <svg class="gesture" viewBox="0 0 1774 887" aria-hidden="true" focusable="false">
            <path pathLength="100" d="M641 155 Q793 74 910 83 C1035 83 1148 148 1252 151 S1495 151 1588 209 Q1741 294 1718 358 Q1708 385 1689 400"/>
          </svg>
        </div>
        <div class="headline">
          <div class="kicker"><i aria-hidden="true"></i>师范类专业认证</div>
          <h1 id="portalTitle">课程评价系统</h1>
          <p>成绩管理<span></span>目标达成分析<span></span>签批归档</p>
        </div>
      </section>
      ${loginCard(password)}
    </main>
    <footer><span>${icon('BookOpen',16)}2026 版教学大纲</span><span>体育科学学院 <i></i> 体育教育（师范）专业</span></footer>
  </div>`

}
function selectRole(role){
  choice=role
  $$('.roleCard').forEach(n=>n.setAttribute('aria-pressed',n.dataset.id===role))
  $('#try').innerHTML='以'+roles[role]+'身份进入 '+icon('ArrowRight')
}
function popup(title,html,cls=''){
  if(modal.open)modal.close()
  modal.className=cls; modal.innerHTML=`<div class="between"><h2 id="modalTitle">${e(title)}</h2>${link('','close','X','aria-label="关闭"')}</div>${html}`
  modal.showModal()
}
function help(){
  popup('使用帮助',`<div class="stack portalHelp">
    <p><b>教师</b>　用个人四位年度码登录。首次登录请登记签名。换浏览器后仍可登录，签批时请重新手写或上传签名。</p>
    <p><b>成绩与报告</b>　选择课程，按班填入学号、姓名和百分制成绩。自评发布后核对前四部分、填写第五部分，确认签名并提交。归档前可自行解锁三次，此后或归档后请申请修改。</p>
    <p><b>管理员</b>　先配课、分班、核对工号和两级主任，再授权教师。学生点击“学生匿名调查”，选课并提交，回收后由管理员统一发布。</p>
    <p><b>兼任主任</b>　请退出教师端，再从管理与审批入口使用账号密码登录。审批时须单独手写或上传本人签名。</p>
    ${demo?'<p class="hint">试用环境只使用虚构数据和练习签名。</p>':''}${btn('知道了','close','','primary long')}</div>`)
}
let switching=false
function identityBar(){
  if(user.roles.length<2)return ''
  return `<nav id="identities" class="wrap" aria-label="切换本账号的身份">
    <span>切换身份</span><div>${user.roles.map(r=>`<button type="button" data-do="identity" data-id="${r}" aria-pressed="${r===user.role}" ${r===user.role?'disabled':''}>
      ${icon(roleIcons[r],18)}${roles[r]}<span class="toDo" data-role="${r}" hidden></span></button>`).join('')}</div>
    <small>数字为各身份的待办班级数</small></nav>`
}
function showCounts(counts){
  $$('.toDo').forEach(el=>{
    const count=counts[el.dataset.role]||0
    el.textContent=count;el.hidden=count===0
    el.setAttribute('aria-label',count+' 个待办班级')
  })
}
async function updateCounts(checkRoles=false){
  if(!user||switching||user.role==='admin'||(!checkRoles&&user.roles.length<2))return
  const active=session,seq=ticket
  const a=await req('me')
  if(session===active&&seq===ticket){
    if(a.user.roles.join()!==user.roles.join()){
      user.roles=a.user.roles
      $('#identities')?.remove()
      $('#main').insertAdjacentHTML('beforebegin',identityBar())
    }
    showCounts(a.pending)
  }
}
async function changeIdentity(role,wanted){
  if(switching||role===user.role)return
  if(uploading)throw Error('正在上传，请保存后再切换身份')
  if(!user.roles.includes(role))throw Error('该账号未获此身份授权，请刷新页面')
  switching=true
  try{
    await req('role',{role})
    reset()
    await start(wanted)
    toast('已切换到'+roles[role])
  }finally{switching=false}
}
function shell(){
  document.body.className=''
  root.innerHTML=`<div class="topbar"><header><button type="button" class="brandBtn" data-do="home" aria-label="回到首页">${brand()}</button>
    <div class="topActions">${env()}${qrLink()}${link('<span>帮助</span>','help','CircleHelp','aria-label="使用帮助"')}<i></i>
    <div class="account"><button type="button" data-do="menu" aria-expanded="false" class="userBtn"><span class="avatar">${icon(roleIcons[user.role],19)}</span><span>${e(user.name)}<small>${user.superadmin?'超级管理员':roles[user.role]}</small></span>${icon('ChevronDown',15)}</button>
    <div id="menu" class="paper" hidden>${demo&&!wifi&&!user.by_code?`<div class="muted">更换模拟账号</div>${['office','dept','admin'].map(k=>btn(roles[k],'switch',roleIcons[k],k===user.username?'chosen':'',`data-id="${k}"`)).join('')}<hr>`:''}
    ${!wifi&&!user.by_code?btn('修改密码','pw','KeyRound'):''}${btn('退出登录','logout','LogOut')}</div></div></div></header></div>
    ${identityBar()}<main id="main" class="wrap"></main>${foot()}`
}
async function start(wanted=0){
  const a=await req('me');user=a.user;session=a.session;demo=a.demo
  view=user.role==='admin'?(registryRequested?'registry':user.superadmin?'appointments':'runs'):'tasks'
  registryRequested=false
  shell();showCounts(a.pending)
  if(user.by_code&&!user.signed)return enrollInk()
  const run=wanted?.report||location.hash.match(/^#course-(t?\d+)$/)?.[1]
  if(run){try{await openCourse(run);return}catch{history.replaceState(null,'',location.pathname);wanted=0}}
  const id=wanted||location.hash.match(/^#class-(\d+)$/)?.[1]
  if(id){try{await openTask(+id);return}catch{history.replaceState(null,'',location.pathname)}}
  await home()
}
const filtered=()=>list.filter(x=>(!term||x.term===term)&&(!search||[x.title,x.class_name,x.code,x.teacher_name,x.term].join(' ').toLowerCase().includes(search.toLowerCase()))&&(!status||x.state===status))
function terms(all=false){
  const names=Array.from(new Set(list.concat(courseList).map(t=>t.term))).sort().reverse()
  if(!all&&!term)term=names.find(v=>courseList.some(t=>t.term===v&&['draft','returned'].includes(t.state)))||''
  if(!all&&names.length&&!names.includes(term))term=names[0]
  return names.length?`<select id="term" aria-label="学期">${all?opt('','全部学期',term):''}${names.map(v=>opt(v,v,term)).join('')}</select>`:''
}
function empty(title,msg,ic='BookOpenCheck'){return `<div class="empty">${icon(ic,31)}<h3>${e(title)}</h3><p>${e(msg)}</p></div>`}
async function home(){
  if(user.by_code&&!user.signed)return enrollInk()
  task=null;mark.clear()
  if(location.hash)history.replaceState(null,'',location.pathname)
  const current=++ticket, role=user.role
  const [tasks,runs,more]=await Promise.all([req('tasks'),req('course-runs'),role==='admin'?req('admin'):Promise.resolve({})])
  if(ticket!==current)return
  list=tasks;info=more;courseList=runs
  document.title=({teacher:'我的课程',office:'教研室审批',dept:'系主任确认',admin:'管理中心'})[role]+' · 课程评价系统'
  const title={teacher:'我的课程',office:'教研室审批',dept:'系主任确认',admin:'管理中心'}[role]
  const desc={teacher:'从教务系统导出名单，在表头下方按班粘贴学号、姓名和各项百分制成绩。',office:'逐份核对任课教师的报告、所教班级和本人签名。',dept:'核对成绩与审批意见。签名确认后，系统会自动生成归档 PDF。',admin:'批量配置教学班，管理教职工账号、学生评价与课程归档。'}[role]
  $('#main').innerHTML=`<section class="pageHead"><div><h1>${title}</h1><p>${desc}</p></div><div class="row">${role!=='admin'?terms(role!=='teacher'):''}${btn('','refresh','RefreshCw','square','title="刷新列表" aria-label="刷新列表"')}</div></section>
  ${err()}<div id="panel"></div>`
  panel();window.scrollTo(0,0);updateCounts(true).catch(()=>{})
}
function panel(){
  const p=$('#panel')
  if(user.role==='teacher')p.innerHTML=teacherCourses()
  else if(user.role==='admin')adminPanel()
  else {
    p.innerHTML=(user.role==='office'?'<div id="decisionQueue"></div>':'')+directorList()
    if(user.role==='office')officeChanges().catch(ex=>setErr(ex))
  }
}
function tableTasks(rows,batch=false){
  return `<div class="overflow worklist ${batch?'selectable':''}"><table><thead><tr>${batch?'<th><input id="checkAll" type="checkbox" aria-label="选择本页全部归档"></th>':''}<th>课程 / 学期</th><th>教学班</th><th>任课教师</th><th>人数</th><th>总评均分</th><th>认证综合值</th><th>进度</th><th>操作</th></tr></thead><tbody>
    ${rows.map(t=>`<tr>${batch?`<td class="cCheck"><input class="tick" type="checkbox" value="${t.id}" aria-label="选择 ${e(t.title+t.class_name)}"></td>`:''}
      <td class="cTitle"><b>${e(t.title)}</b><small>${e(t.term)}</small></td><td class="cClass">${e(t.class_name)}</td><td class="cTeacher">${e(t.teacher_name)}</td><td class="cN">${t.count||'—'}</td><td class="cAvg">${num(t.total)}</td><td class="green cGoal">${g(t.certification)}</td><td class="cState">${badge(t.state)}${t.pending_rule?'<small>报告待核</small>':''}</td>
      <td class="cAction">${link((t.state===user.role?user.role==='dept'?'去确认':'去审批':'查看')+icon('ChevronRight',14),'open','',`data-id="${t.id}"`)}</td></tr>`).join('')}
    </tbody></table></div>`
}
function adminPanel(){
  const tabs={...(user.superadmin?{appointments:'管理员任命'}:{}),runs:'课程汇总',classes:'教学班管理',faculty:'教师授权',polls:'匿名问卷',archive:'归档下载',registry:'课程核对',users:'账号管理'}
  if(list.some(x=>!pilotSix(x.code)))tabs.surveys='其他课程评价'
  if(['faculty','polls','appointments'].includes(view)){
    $('#panel').innerHTML=`<nav class="tabs">${Object.entries(tabs).map(([k,v])=>btn(v,'tab','',k===view?'active':'',`data-id="${k}"`)).join('')}</nav><div id="adminTools" aria-live="polite">加载中…</div>`
    portalTools(view).catch(ex=>setErr(ex))
    return
  }
  $('#panel').innerHTML=`<nav class="tabs">${Object.entries(tabs).map(([k,v])=>btn(v,'tab','',k===view?'active':'',`data-id="${k}"`)).join('')}</nav>
    ${view==='runs'?adminRuns():view==='registry'?coursePanel():view==='surveys'?'<div id="surveyPanel"></div>':`<div class="paper section">${view==='users'?`<div class="between"><h2>人员账号<em>${info.users.length}</em></h2>${wifi?'<span class="muted">同网试用使用模拟人员</span>':btn('新增账号','newuser','Plus','primary')}</div>
      <div class="overflow"><table class="accounts"><thead><tr><th>姓名</th><th>工号 / 管理账号</th><th>身份</th><th>状态</th><th>操作</th></tr></thead><tbody>
      ${info.users.map(u=>`<tr><td>${e(u.name)}</td><td>${e(u.username)}</td><td>${roles[u.role]}${u.roles[1]?`<span class="secondRole">兼任${roles[u.roles[1]]}</span>`:''}</td><td>${u.vacancy?'空缺岗位':u.active?(u.roles.length===1&&u.role==='teacher'?'见教师授权':u.pending_setup?'待首次登录':'启用'):'停用'}</td>
        <td>${u.pending_setup&&u.active&&!wifi&&u.roles.some(r=>r!=='teacher')?link('重发初始口令','issueSetup','',`data-id="${u.id}"`):''}${u.vacancy?'请在课程配置指定人选':u.id===user.id?'当前账号':wifi?'预设账号':(u.role==='admin'?'':link('设置身份','editRoles','',`data-id="${u.id}"`))+link(u.active?'停用':'启用','active','',`data-id="${u.id}"`)}</td></tr>`).join('')}</tbody></table></div>`:
      `<div class="between toolbar"><div class="row">${terms(true)}
        <input id="search" type="search" placeholder="搜索课程、班级或教师" aria-label="搜索教学班" value="${e(search)}">
        ${view==='classes'?`<select id="state" aria-label="进度">${opt('','全部进度',status)}${Object.entries(states).map(([k,v])=>opt(k,v,status)).join('')}</select>`:''}</div>
        ${view==='archive'?btn('批量下载 PDF','batch','Download','primary','id="batch" disabled'):btn('导入 Excel','termPick','CloudUpload')+btn('新增教学班','newclass','Plus','primary')}</div>
        ${view==='archive'?'<div class="archiveOptions"><span>仅导出课程汇总及教师报告，学生明细由任课教师保管。</span></div>':''}
        <div id="rows"></div>`}</div>`}`
  if(view==='runs'||view==='registry')return
  if(view==='archive'){
    const legacy=$('#rows').parentElement
    legacy.insertAdjacentHTML('beforebegin',archiveRuns())
    $('select',legacy)?.remove()
    legacy.insertAdjacentHTML('afterbegin','<h2>历史班级归档</h2>')
    if(!list.some(t=>t.state==='archived'))legacy.hidden=true
  }
  if(view==='surveys'){surveyPanel().catch(ex=>setErr(ex));return}
  if(view!=='users')adminRows()
}
function adminRows(){
  const archive=view==='archive',rows=filtered().filter(x=>!archive||x.state==='archived')
  mark.clear()
  $('#rows').innerHTML=rows.length?tableTasks(rows,archive):empty(archive?'暂无匹配的归档':'暂无匹配的教学班',archive?'完成三个环节的签名的归档 PDF 会出现在这里。':'请检查筛选条件，或添加教学班。','FolderOpen')
  if(archive)selected()
}
function selected(){
  const a=$$('.tick')
  mark=new Set(a.filter(x=>x.checked).map(x=>Number(x.value)))
  $('#batch').disabled=!mark.size
  $('#batch').innerHTML=icon('Download')+'批量下载 PDF'+(mark.size?' · '+mark.size:'')
  if($('#checkAll')){$('#checkAll').checked=mark.size===a.length;$('#checkAll').indeterminate=mark.size>0&&mark.size<a.length}
}
function saveBtn(t){return `${err()}<div class="end">${btn('取消','close')}<button class="btn primary">${t}</button></div>`}
function field(name,label,placeholder='',type='text',len=40){
  return `<label>${label}<input name="${name}" type="${type}" placeholder="${placeholder}" autocomplete="${type==='password'?'new-password':'off'}" maxlength="${len}" ${type==='password'?'minlength="10"':''} required></label>`
}
function editUser(u){
  const names=Object.entries(roles).filter(([r])=>r!=='admin')
  popup(u?'设置身份':'新增账号',`<form id="newuser" class="stack" data-uid="${u?.id||''}">
    ${u?`<p><b>${e(u.name)}</b>　${e(u.username)}</p>`:''}
    <div class="pair"><label>默认身份<select name="role">${names.map(([r,v])=>opt(r,v,u?.role)).join('')}</select></label>
    <label id="secondaryLabel">兼任身份（选填）<select name="secondary"></select></label></div>
    <p class="roleHint" id="roleHint"></p>
    ${u?'':field('name','姓名','签批记录会显示此姓名','text',24)+field('username','工号 / 管理账号','3 至 40 位英文或数字，可用 . _ -')+field('password','初始密码','至少 10 位，请单独交给本人','password',128)}
    ${saveBtn(u?'保存身份':'保存账号')}</form>`)
  listSecondary(u?.roles[1])
}
function listSecondary(value){
  const form=$('#newuser'),primary=form.elements.role.value,second=form.elements.secondary
  const admin=primary==='admin'
  const other=value||second.value
  const selected=primary===other?second.dataset.primary:other
  second.dataset.primary=primary
  second.disabled=admin
  $('#secondaryLabel').hidden=admin
  second.innerHTML=opt('','不兼任')+Object.entries(roles).filter(([r])=>r!==primary&&r!=='admin').map(([r,name])=>opt(r,name,selected)).join('')
  const pw=form.elements.password
  const only=primary==='teacher'&&!second.value
  if(pw){pw.disabled=only;pw.parentNode.hidden=only}
  $('#roleHint').textContent=only?'姓名、工号长期保留。分配教学班后，在“教师授权”签发年度码。':admin?'管理员独立发起学生评价，不能使用此账号授课或签批。':'主任以账号密码审批，兼任教师时单独用年度码登录。请在教学班中分配具体职责。'
}
function assignmentHint(){
  const staff=$$('#newclass select').filter(s=>['teacher','office','dept'].includes(s.name)),same=staff.filter(s=>s.value&&staff.some(n=>s!==n&&s.value===n.value))
  const el=$('#assignmentHint')
  el.classList.toggle('shared',same.length>1)
  el.textContent=same.length?`${same.map(x=>x.name==='teacher'?'任课教师':roles[x.name]).join('和')}由同一人担任。本人须切换身份，依次单独签名。`:'兼任者可在两个岗位选择同一账号。每个环节均须本人签名。'
}
function newClass(){
  const courses=info.courses
  popup('新增教学班',`<form id="newclass" class="stack"><div class="pair">${field('term','学期','例如 2026–2027 学年第一学期')}${field('class_name','班级','例如 体育教育 1 班','text',42)}</div>
    <div class="pair">${field('grade','年级','例如 2026级','text',20)}${routeInputs('teacher','任课教师')}</div>
    <label>应交人数 <small>选填，用于检查整行漏贴或多贴</small><input type="number" name="expected" min="1" max="1500" placeholder="以教师实际上传人数为准"></label>
    <label>课程<select name="code" id="courseSelect">${[true,false].map(grade=>`<optgroup label="${grade?'可生成分析报告':'已开放成绩 · 部分目标待核'}">${courses.filter(c=>(!c.pending)===grade).map(c=>opt(c.code,c.title+' · '+c.code)).join('')}</optgroup>`).join('')}</select></label>
    <div id="weights"></div><div class="triple">${routeInputs('leader','课程负责人')}${routeInputs('office',roles.office)}${routeInputs('dept',roles.dept)}</div>
    <p id="assignmentHint" class="roleHint" aria-live="polite"></p>
    <p class="muted">学号和姓名由任课教师一次粘贴。每位任课教师只汇总并签批本人所教班级。</p>
    ${saveBtn('创建教学班')}</form>`,'wide')
  updateWeights();syncRoute()
}
function updateWeights(){
  const r=info.courses.find(x=>x.code===$('#courseSelect').value)
  for(const key of ['leader','office','dept']){
    const sel=$('#newclass [name='+key+']')
    sel.disabled=sel.closest('label').hidden=!r.available
  }
  $('#assignmentHint').hidden=!r.available
  if(r.audit||r.review){$('#weights').innerHTML=newRuleInfo(r);return}
  if(!r.available){
    $('#weights').innerHTML=`<input type="hidden" name="survey_only" value="true"><div class="hint">仅开放 ${r.goals.length} 道目标自评题。考核权重待核，暂不上传成绩或签批报告。</div>`
    return
  }
  $('#weights').innerHTML=`<div class="hint">${r.fields.map((f,j)=>e(f)+' '+percent(r.grade[j])).join(' · ')}<details><summary>核对课程目标权重 · 大纲第 ${r.page} 页起</summary>${matrix(r)}</details></div>
    ${r.notice?`<label class="warning"><input type="checkbox" name="reviewed" required> ${e(r.notice)} 我已核对本课的适用规则。</label>`:''}`
}
function actionBtn(k){
  const t={submit:'签名并提交',approve:'签名并通过',confirm:'签名并归档',return:'退回修改'}
  return btn(t[k],'action',k==='return'?'RotateCcw':'PenLine',k==='return'?'danger':'primary',`data-id="${k}"`)
}
const fileBtn=(text,kind,ic='Download',cls='')=>btn(text,'file',ic,cls,`data-id="${kind}"`)
function matrix(r){
  return `<div class="overflow"><table class="matrix"><thead><tr><th>目标</th>${r.fields.map(x=>`<th>${e(x)}</th>`).join('')}<th>目标权重</th></tr></thead><tbody>
    ${r.mat.map((row,i)=>`<tr><td>L${i+1}</td>${row?row.map(v=>`<td>${v==null?'—':percent(v)}</td>`).join(''):`<td colspan="${r.fields.length}">待核定</td>`}<td class="green">${percent(r.goals[i])}</td></tr>`).join('')}</tbody></table></div>`
}
function rules(r){
  return `<details class="paper section rules"><summary>${icon('BookOpen')} 计算方法与大纲依据 ${icon('ChevronDown')}</summary>
    <p><b>总评</b>　${gradeText(r)}</p>
    <p>${e(r.detail)}</p>${r.audit?.alignment?`<p>${e(r.audit.alignment)}</p>`:''}
    <p><b>课程目标</b>　先将每个环节的班级均分除以 100，再按下表中对应行的权重加总。各目标达成度乘以各自的目标权重，相加即为本课大纲加权值。新发布的自评按管理员确认的比例与各目标考核值合成，再按目标权重汇总认证综合值，并列出最低综合值。</p>
    ${r.review?reviewEvidence(r):''}${matrix(r)}
    ${r.review?'<p class="muted">下列文字保留大纲第三节的原始编号。报告采用本班核对后的指标点。</p>':''}${r.texts.map((v,j)=>`<p><b>L${j+1}</b>　${e(v)}</p>`).join('')}
    <p class="muted">《体育科学学院体育教育（师范）专业教学大纲》 第 ${e(r.page)} 页起 · 规则 ${e(r.version)}</p></details>`
}
function stepper(t){
  const idx=({empty:0,returned:0,draft:1,office:2,dept:3,archived:4})[t.state]
  return `<ol class="steps">${['上传成绩','报告与签名','教研室审批','系主任确认','归档'].map((v,j)=>`<li class="${idx>j||idx===4?'done':idx===j?'now':''}"><span>${idx>j||idx===4?icon('Check',14):j+1}</span>${v}</li>`).join('')}</ol>`
}
function nextBlock(t){
  let a='',title='',body='',role=user.role, r=t.rule
  if(t.state==='archived'){
    title='已完成签批并归档';body='本版成绩已锁定。归档 PDF 包含三个环节的签名、班级达成度和学生成绩明细。'
    if(t.report){
      body='分析报告与成绩明细已分别保存，均含三个环节的本人签名。'
      a=fileBtn('分析报告 PDF','pdf','FileDown','primary')+fileBtn('成绩明细 PDF','grades','FileDown')
    }else{title='历史归档 · 原签批表';a=fileBtn('下载原签批表','pdf','FileDown','primary')}
  }else if(role!==t.state&&t.my_roles.includes(t.state)){
    title='本班还需您以'+roles[t.state]+'身份'+(t.state==='office'?'审批':'确认')
    body='切换后请重新核对本版成绩，另行签名。'
    a=btn('切换到'+roles[t.state],'identity','ArrowRight','primary',`data-id="${t.state}" data-task="${t.id}"`)
  }else if(t.state==='draft'&&role==='teacher'){
    title='成绩已自动保存，请核对后签名';body=t.my_roles.includes('office')?'提交后，请切换到教研室主任身份，重新核对并签名。':'如有错误，可重新上传。签名提交后将交给'+e(t.office_name)+'审批。';a=actionBtn('submit')
    if(!t.report.publication){
      title='成绩已保存，等待管理员发布自评汇总'
      body='您可以先写第五部分。管理员发布本班课程目标自评后，系统会自动生成前四部分。'
      a=btn('填写第五部分','writing','PenLine','primary')
    }else if(!t.report.ready){
      title='前四部分已生成，请填写第五部分'
      body='请核对目标达成度和学生自评，填写并保存三项分析后签名。'
      a=btn('填写第五部分','writing','PenLine','primary')
    }else{title='报告已保存，请核对后签名';a=btn('查看第五部分','writing')+a}
  }else if(role===t.state){
    title=role==='office'?'请核对五部分报告并签署审批意见':'请核对报告、成绩与前两次签名'
    body=role==='office'?'通过后将交给'+e(t.dept_name)+'确认。':'确认后成绩锁定，系统自动保存签名 PDF。'
    a=actionBtn('return')+(t.report?actionBtn(role==='office'?'approve':'confirm'):'')
    if(!t.report){title='旧版待签记录需要补充报告';body='请签名退回，由任课教师完善报告后重新提交。'}
  }else if(t.state==='returned'){
    const back=t.events.at(-1);title='已退回修改';body=e(back.name)+' · '+e(back.note)
    if(role==='teacher')a=btn('沿用成绩修订报告','revise','PenLine','primary')
    if(role!=='teacher'&&t.my_roles.includes('teacher'))a=btn('切换到教师','identity','ArrowRight','primary',`data-id="teacher" data-task="${t.id}"`)
  }else if(t.state==='empty'){title='等待教师上传';body='本班尚未录入成绩。'}
  else if(t.state==='draft'){title='等待教师签名';body='教师提交后将进入审批环节。'}
  else{title=states[t.state];body='下一位处理人　'+e(t[t.state+'_name'])}
  if(role==='teacher'&&t.state==='office'&&t.my_roles.includes('dept'))body='请等'+e(t.office_name)+'审批通过，再切换到系主任身份确认。可点“刷新”查看进度。'
  if(role==='admin'&&['empty','draft','returned'].includes(t.state)){
    if(!t.report?.publication){title='等待发布课程目标自评';body='进入学生评价，选择本班已结束的自评，核对后发布。'}
    else body+=' 本班已发布自评 S'+t.report.publication.sid+'。'
    a=btn('管理学生评价','manageSurvey','ClipboardList','primary')
  }
  if(r.pending){
    title=t.data?'成绩已保存，报告待核定':'可先上传成绩和发布自评'
    body=ruleState(r)+'。'+(t.report?.publication?'已发布自评汇总。':'')+'学院核定后，由管理员更新本班规则。'
    a=role==='admin'?a+btn('课程核对','manageRules','BookOpen'):''
  }
  return `<div class="next between ${user.role===t.state?'review':''} ${t.state==='returned'?'warn':''}"><div><h3>${title}</h3><p>${body}</p></div><div class="row">${a}</div></div>`
}
function uploadBlock(t){
  const r=t.rule, isNew=t.state!=='draft'
  const hint=t.carried?'同名成绩已预填，请补齐新增项目并重新上传。':t.roster.length?'已预填 '+t.roster.length+' 名学生，请完整录入。':'每行一名学生，填写学号、姓名和各项成绩。'
  const editor=`<input type="file" id="upload" accept=".xlsx" hidden>
  <div class="between"><span class="muted">本班可用下方原模板。按课程上传请使用一课多班入口。</span>${link('一课多班 Excel','courseBook','FileSpreadsheet',`data-id="${t.id}"`)}</div>
  <div class="uploadGrid">
    <div><h3><span>1</span>下载 Excel 模板</h3><p>${hint}</p>${fileBtn(t.carried?'下载补录模板':t.roster.length?'下载名单模板':'下载空白模板','template','FileSpreadsheet')}
      ${r.breakdown?fileBtn('下载分项模板','items','FileDown','link'):''}
      ${t.sample?fileBtn('下载已填示例','sample','Download','link'):''}</div>
    <div><h3><span>2</span>填写原始成绩</h3><p>每项满分 100。90 分填 90，无需乘权重。${r.breakdown?'汇总和分项模板任选其一。':''}</p>
      <div class="weights">${r.fields.map((x,i)=>`<span>${e(x)} <b>${r.grade[i]?percent(r.grade[i]):'仅目标'}</b></span>`).join('')}</div>
    </div>
    <button class="drop" type="button" data-do="choose" id="drop">${icon('CloudUpload',30)}<b>${isNew?'3　上传成绩表':'重新上传成绩表'}</b>
    <span>点击选择或拖入 .xlsx 文件，最大 5 MB</span></button>
  </div>
  <details class="feedbackTip"><summary>课堂评分与教学记录</summary>
    <p>${e(t.peerGuide||'')}</p>
    <p>Excel 中的教学记录仅供备忘。报告第五部分在网站填写，学生自评和评教由管理员组织。</p></details>
  ${t.sample?`<aside class="hint between"><div>${icon('Info')}<span>${t.state==='empty'?'试算会自动填入 6 名模拟学生的成绩并保存草稿。':'需要练习时，可以下载已填示例，再选择文件上传。'}</span></div>${t.state==='empty'?btn('用示例试算','practice','FileSpreadsheet'):''}</aside>`:''}`
  return isNew?`<section class="paper section"><h2>录入成绩</h2>
    <p class="subtext">${r.pending?'上传后自动保存，待核项目留空。已明确的成绩和目标可以先导出。':t.report?.publication?'管理员已发布本班自评汇总，上传成绩后将自动生成报告前四部分。':'上传后自动保存成绩。管理员发布本班自评汇总后，系统将生成报告前四部分。'}</p>${editor}<p class="subtext">${e(r.detail)}</p></section>`:
  `<details class="paper section rules"><summary>${icon('RefreshCw')} 重新上传或下载模板 ${icon('ChevronDown')}</summary><p>新表校验通过后会生成新版本，请根据新成绩重新填写第五部分。</p>${editor}</details>`
}
function report(t){
  const d=t.data,r=t.rule,a=d.avg
  const summary=`<section class="paper section results">
    <div class="between"><h2>班级成绩与目标达成度</h2>${t.aggregate_only?'仅显示汇总':fileBtn('导出 Excel','excel','FileSpreadsheet')}</div>
    <div class="metrics">${[['有效学生',d.count+' 人'],['总评均分',r.no_total?'不折算':num(a.total)],['大纲加权值',r.pending?'待核':g(a.overall)],['分目标最低值',r.pending?'待核':g(Math.min(...a.goals))]].map(([label,v])=>`<div><small>${label}</small><strong>${v}</strong></div>`).join('')}</div>
    <div class="statGrid">
      <div><h3>考核环节</h3><div class="overflow"><table class="slim"><thead><tr><th>名称</th><th>总评占比</th><th>均分</th><th>折算分</th></tr></thead><tbody>
        ${r.fields.map((x,j)=>`<tr><td>${e(x)}</td><td>${r.grade[j]?percent(r.grade[j]):'仅目标'}</td><td>${num(a.values[j])}</td><td class="green">${num(a.parts[j])}</td></tr>`).join('')}</tbody></table></div></div>
      <div><h3>各课程目标</h3><div class="overflow"><table class="slim"><thead><tr><th>目标</th><th>权重</th><th>达成度</th><th>贡献</th></tr></thead><tbody>
        ${a.goals.map((v,i)=>`<tr><td>L${i+1}</td><td>${percent(r.goals[i])}</td><td class="green">${v==null?'待核':`<span class="meter"><i style="width:${v*100}%"></i></span>${g(v)}`}</td><td>${g(a.contributions[i])}</td></tr>`).join('')}</tbody></table></div></div>
    </div>
    <p class="subtext">${e(r.thresholdText)} ${r.pending?'横线表示暂无数据，未按零分计入。':`分目标最低值取自 ${lowest(a.goals)}。总评和目标达成度分别计算。`}</p></section>
    `
  if(t.aggregate_only)return summary
  return `${t.course?summary+(t.report?.automatic?.fusion?`<section class="paper section analysis"><h2>本班考核与${t.report.publication?.scope==='course'?'全课':''}学生自评</h2>${blendRows(t.report.automatic,t.report.publication,a)}</section>`:r.pending?progressNote(t):''):t.report?.automatic?documentView(t):summary+(r.pending?progressNote(t):t.report?`<section class="paper section analysis pendingReport"><h2>课程目标达成度分析报告</h2><p class="subtext">等待管理员发布本班课程目标自评汇总。</p>${writing(t)}</section>`:'')}
    ${feedback(t)}
    <section class="paper section student"><div class="between"><h2>学生得分明细<em>${d.count}</em></h2><input type="search" id="studentSearch" aria-label="搜索学生" placeholder="查找学号或姓名"></div>
    <p class="subtext">每项上方为原始分，下方为折算分。个人目标值用于诊断。${d.rows[0]?.subscores?'本班使用分项模板，Excel“分项原始分”保留录入明细。':''}</p><div id="people"></div></section>`
}
function people(){
  const r=task.rule,found=task.data.rows.filter(x=>(x.sid+' '+x.name).includes(studentSearch)),n=25
  $('#people').innerHTML=found.length?`<div class="overflow"><table><thead><tr><th>学号</th><th>姓名</th>${r.fields.map(h=>`<th>${e(h)}</th>`).join('')}<th>总评</th>${r.goals.map((_,j)=>`<th>L${j+1}</th>`).join('')}</tr></thead>
    <tbody>${found.slice(n*page,n*(page+1)).map(p=>`<tr><td>${e(p.sid)}</td><td>${e(p.name)}</td>${p.values.map((v,j)=>`<td>${num(v)}<small>${num(p.parts[j])}</small></td>`).join('')}<td class="green"><b>${num(p.total)}</b></td>${p.goals.map(v=>`<td>${g(v)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>
    ${found.length>n?`<div class="end">${btn('上一页','prev','','',page===0?'disabled':'')} ${page+1} / ${Math.ceil(found.length/n)} ${btn('下一页','next','','',(page+1)*n>=found.length?'disabled':'')}</div>`:''}`:empty('未找到学生','请检查当前搜索条件。','Search')
}
function inkSvg(paths){
  return `<svg class="ink" viewBox="0 0 600 200" aria-label="手写签名" role="img">${paths.map(path=>`<polyline points="${path.map(([x,y])=>x*600+','+y*200).join(' ')}" fill="none" stroke="currentColor" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>`).join('')}</svg>`
}
function logBlock(t){
  if(!t.events.length)return ''
  return `<section class="paper section"><h2>提交与签批记录</h2><div class="logs">
    ${t.events.slice().reverse().map(x=>`<div><div><b>${t.is_course&&x.role==='teacher'?t.is_teaching?'任课教师':'课程负责人':roles[x.role]}${t.shared_roles.includes(x.role)?'（兼任）':''} · ${e(x.name)}　${x.label}</b><small>V${x.version}　${e(x.time)}</small>${x.note?`<p>${e(x.note)}</p>`:''}</div>${x.signature?inkSvg(x.signature):x.signed?'<small>已签名</small>':''}</div>`).join('')}</div></section>`
}
async function openTask(id,data){
  const seq=++ticket,t=data||await req('tasks/'+id)
  if(seq!==ticket)return
  task=t;page=0;studentSearch=''
  if(location.hash!=='#class-'+id)history.pushState(null,'','#class-'+id)
  document.title=t.title+' · '+t.class_name
  if(t.state==='survey')return surveyOnlyTask(t)
  const editable=user.role==='teacher'&&['empty','draft','returned'].includes(t.state)
  $('#main').innerHTML=`<div class="crumb">${link('返回列表','home','ArrowLeft')} <span>${e(t.term)}</span></div>
    <div class="titleRow between"><div><div class="row"><h1>${e(t.title)}</h1>${badge(t.state)}</div>
    <p>${e(t.class_name)}　·　${e(t.code)}　·　任课教师 ${e(t.teacher_name)} ${t.version?'　·　V'+t.version:''}</p>
    ${!t.course&&t.shared_roles.length?`<p class="sharedLine">${t.my_roles.length>1?'您在本班兼任':'本班由同一人担任'}${t.shared_roles.map(r=>roles[r]).join('和')}，须分别签名。</p>`:''}</div>${btn('刷新','reload','RefreshCw')}</div>
    ${t.course?'':stepper(t)}${err()}${t.rule.notice?`<div class="${t.rule.decision||t.rule.audit&&!t.rule.pending?'hint':'warning'}">${t.rule.decision?'采用规则':t.rule.audit&&!t.rule.pending?'说明':'请核对'}　${e(t.rule.notice)}</div>`:''}
    ${t.rule.eligibility?`<div class="warning"><b>田径成绩资格</b>　${e(t.rule.eligibility)} 这里显示加权分，请按原始考核记录复核资格。</div>`:''}
    ${updatePanel(t)}${t.course?classIntro(t,editable):t.state==='empty'&&editable?'':nextBlock(t)}
    ${!t.course&&editable&&t.state!=='draft'?uploadBlock(t):''}${t.data?report(t):''}${!t.course&&editable&&t.state==='draft'?uploadBlock(t):''}
    ${rules(t.rule)}${logBlock(t)}${user.role===t.state?`<div class="phoneActions">${actionBtn('return')}${t.report?actionBtn(user.role==='office'?'approve':'confirm'):''}</div>`:''}`
  if(t.data&&!t.aggregate_only)people()
  const drop=$('#drop')
  if(drop){
    drop.ondragover=ev=>{ev.preventDefault();drop.classList.add('over')}
    drop.ondragleave=()=>drop.classList.remove('over')
    drop.ondrop=ev=>{ev.preventDefault();drop.classList.remove('over');uploadFile(ev.dataTransfer.files)}
  }
  window.scrollTo(0,0)
  updateCounts().catch(()=>{})
}
let uploading=false
async function uploadFile(files){
  if(!files?.length||uploading||switching||savingNotes)return
  const t=task,node=$('#drop')
  uploading=true;hideErr()
  try{
    if(files.length!==1||!files[0].name.toLowerCase().endsWith('.xlsx'))throw Error('请一次选择一份 .xlsx 模板。')
    if(files[0].size>5*1024*1024)throw Error('文件超出 5 MB，请按班级上传。')
    if(t.version&& !confirm('上传成功后会生成新版本，需重新填写第五部分并签名。确认上传？'))return
    const data=new FormData()
    data.append('file',files[0]);data.append('version',t.version)
    node.disabled=true
    const result=await req('tasks/'+t.id+'/upload',data)
    if(task===t)await openTask(t.id,result)
    toast('已保存 '+result.count+' 名学生的成绩，草稿 V'+result.version)
  }catch(ex){setErr(ex)}
  finally{uploading=false;node.disabled=false;if($('#upload'))$('#upload').value=''}
}
function signatureModal(k){
  if(k==='submit'&&changedWriting())throw Error('请先保存第五部分再签名')
  if(user.by_code&&task.is_teaching&&k==='submit')return savedSign()
  decision=k;signData=[]
  popup(actions[k],`<div class="signMeta"><strong>${e(task.title)} · ${task.is_teaching?e(task.leader_name)+' · ':''}${e(task.class_name)}</strong>
      <p><span>V${task.version}</span><span>${task.count} 人</span><span>总评均分 ${num(task.total)}</span>${confirmValues(task)}</p></div>
    <form id="sign" class="stack">
      <label>${k==='return'?'退回原因（必填）':'意见（选填）'}<input name="note" maxlength="180" placeholder="${k==='return'?'请说明需要修改的内容':'可填写本次处理意见'}" ${k==='return'?'required':''}></label>
      <div><div class="between"><b>${task.is_course&&user.role==='teacher'?task.is_teaching?'任课教师':'课程负责人':roles[user.role]}签名 · ${e(user.name)}</b>${link('重签','clear','RotateCcw')}</div>
      <div class="pad"><canvas id="ink" width="1500" height="500" aria-label="手写签名区"></canvas><span id="inktip">用鼠标或手指在此${demo?'练习签名':'手写签名'}</span></div>
      <small>${demo?'仅限练习，请勿使用真实签名。':'本次签名会与当前成绩版本一起保存。'}${k==='confirm'?'确认后将同时归档分析报告和成绩明细。':'未签名无法提交。'}</small></div>
      ${err()}<div class="end">${btn('取消','close')}<button class="btn primary" id="signOK" disabled>${icon('Signature')}${actions[k]}</button></div></form>`,'signDialog')
  bindInk()
}
async function doIt(node){
  const k=node.dataset.do,id=node.dataset.id
  if(['home','refresh','open','run','reload','switch','identity','logout','pw'].includes(k)&&(savingNotes||!allowLeave()))return
  const menu=$('#menu')
  if(menu&&k!=='menu'){menu.hidden=true;$('.userBtn').setAttribute('aria-expanded','false')}
  if(k.startsWith('portal'))return portalClick(k,node,id)
  switch(k){
  case 'menu':menu.hidden=!menu.hidden;node.setAttribute('aria-expanded',String(!menu.hidden));break
  case 'help':help();break
  case 'qr':showQR();break
  case 'close':modal.close();break
  case 'role':selectRole(id);break
  case 'passwordLogin':loginPage(true);break
  case 'roles':loginPage(false);break
  case 'peek':{const field=$('.password input');field.type=field.type==='password'?'text':'password';node.innerHTML=icon(field.type==='password'?'Eye':'EyeOff');node.setAttribute('aria-label',field.type==='password'?'显示密码':'隐藏密码');break}
  case 'identity':{
    const visible=id==='teacher'||id===task?.state||['returned','archived','dept'].includes(task?.state)
    const target=+node.dataset.task||(visible&&task?.my_roles.includes(id)?task.id:0)
    await changeIdentity(id,task?.is_course&&visible?{report:task.id}:target);break
  }
  case 'switch':case 'try':{
    choice=k==='switch'?id:choice
    const wanted=k==='try'?location.hash.match(/^#course-(t?\d+)$/)?.[1]:0
    await req('try',{role:choice});reset();await start(wanted?{report:wanted}:0);break
  }
  case 'logout':await req('logout',{});reset();loginPage();break
  case 'pw':popup('修改密码',`<form id="pw" class="stack">${field('old','当前密码','','password',128)}${field('password','新密码','至少 10 位','password',128)}${field('again','确认新密码','','password',128)}${saveBtn('保存并重新登录')}</form>`);break
  case 'home':case 'refresh':await home();break
  case 'run':if(modal.open)modal.close();await openCourse(id);break
  case 'routeRun':await routeRun(+id);break
  case 'batchPlan':await showBatchPlan(node._group);break
  case 'batchQuestions':await batchQuestions(node);break
  case 'classForm':await openClassForm(+id);break
  case 'batchStop':await finishClassForm(false);break
  case 'batchPublish':await finishClassForm(true);break
  case 'batchTickets':await batchTickets();break
  case 'courseSurvey':await openSurveyCourse(+(id||$('#anonPick').value));break
  case 'anonPack':await req('admin/course-surveys/'+id+'/pack',null,true);break
  case 'anonCopy':await copyClassURL(node);break
  case 'anonQR':await classQR(node);break
  case 'anonReport':modal.close();await openCourse(+id);break
  case 'reportJump':{
    const part=document.getElementById(id)
    if(part){part.tabIndex=-1;part.focus({preventScroll:true});part.scrollIntoView({block:'start'})}
    break
  }
  case 'toWriting':$('#reflection')?.scrollIntoView({block:'center'});break
  case 'runPDF':await req('course-runs/'+id+'/pdf',null,true);break
  case 'runBatch':{
    const ids=$$('.runTick:checked').map(x=>x.value.startsWith('t')?x.value:+x.value)
    if(ids.length>100)throw Error('请分批选择，每批最多 100 份报告。')
    await req('admin/course-archives',{ids,include_grades:$('#runGrade').checked},true);break
  }
  case 'simpleDown':await downloadSimple(node);break
  case 'courseBook':await courseBook(+id,node.dataset.single==='yes');break
  case 'bookOpen':modal.close();await openTask(+id);break
  case 'reportTemplates':{
    const label=node.textContent
    node.disabled=true
    try{
      node.textContent=id?'正在生成样张…':'正在生成全院样张…'
      await req('admin/report-templates'+(id?'?code='+encodeURIComponent(id):''),null,true)
    }finally{node.textContent=label;node.disabled=false}
    break
  }
  case 'meetingSheet':await req('admin/meeting',null,true);break
  case 'blankPack':await req('admin/course-templates',null,true);break
  case 'open':await openTask(+id);break
  case 'reload':await (task.is_course?openCourse(task.id):openTask(task.id));break
  case 'file':await req('tasks/'+task.id+'/file/'+id,null,true);break
  case 'choose':$('#upload').click();break
  case 'practice':{
    const t=task
    const raw=await req('tasks/'+t.id+'/file/sample',null,'blob')
    if(task===t&&task.state==='empty')await uploadFile([new File([raw],'练习.xlsx')])
    break
  }
  case 'action':signatureModal(id);break
  case 'writing':$('#reflection').scrollIntoView({block:'start'});break
  case 'saveAnalysis':await saveWriting();break
  case 'revise':{
    const t=task
    if(!confirm('沿用原成绩和第五部分生成新版草稿，三方须重新签名。继续修订？'))break
    const data=await req('tasks/'+t.id+'/revise',{version:t.version})
    if(task===t){await openTask(t.id,data);$('#reflection')?.scrollIntoView({block:'start'})}
    break
  }
  case 'manageSurvey':view='surveys';await home();break
  case 'publish':await publishSummary(node,id);break
  case 'prev':case 'next':page+=k==='next'?1:-1;people();$('.student').scrollIntoView();break
  case 'tab':term=status=search='';view=id;adminPanel();$('#panel .tabs .active')?.scrollIntoView({block:'nearest',inline:'nearest'});break
  case 'batch':if(mark.size>100)throw Error('一次最多下载 100 份 PDF，请缩小筛选范围。');await req('admin/batch',{ids:[...mark],include_grades:!!$('#includeGrades')?.checked},true);break
  case 'newSurvey':if(!list.length)list=await req('tasks');newSurvey(id);break
  case 'surveyList':await surveyPanel();break
  case 'viewSurvey':await surveyDetails(+id);break
  case 'codes':case 'surveyPDF':case 'surveyXLSX':
    await req('admin/surveys/'+id+'/file/'+({codes:'codes',surveyPDF:'pdf',surveyXLSX:'excel'})[k],null,true);break
  case 'endSurvey':
    if(confirm('结束后本轮入口和评价码将失效，不能再填写或重开。确认结束本轮评价？')){
      await req('admin/surveys/'+id+'/close',{})
      await surveyPanel();await surveyDetails(+id);toast('评价已结束，汇总已生成')
    }
    break
  case 'copySurvey':{
    const el=$('#surveyURL')
    el.select();el.setSelectionRange(0,el.value.length)
    try{if(navigator.clipboard)await navigator.clipboard.writeText(el.value);else if(!document.execCommand('copy'))throw Error()
        node.textContent='已复制'}catch{node.textContent='请手动复制'}
    break
  }
  case 'newuser':editUser();break
  case 'editRoles':editUser(info.users.find(u=>u.id===+id));break
  case 'active':{
    const u=info.users.find(x=>x.id===+id)
    if(confirm('确认'+(u.active?'停用':'启用')+'账号 '+u.username+'？')){await req('admin/users/'+id,{active:!u.active});await home()}
    break
  }
  case 'newclass':newClass();break
  case 'termTemplate':await req('admin/semester/template',null,true);break
  case 'termSample':await req('admin/semester/template?sample=true',null,true);break
  case 'fiveExample':await req('admin/semester/template?five=true',null,true);break
  case 'termExport':await req('admin/semester/template?term='+encodeURIComponent(term),null,true);break
  case 'termPick':semesterPicker();break
  case 'termGuide':semesterGuide();break
  case 'issueSetup':await renewInitial(+id);break
  case 'reviewForm':await req('admin/review-sheet',null,true);break
  case 'auditForm':await req('admin/confirmation-sheet',null,true);break
  case 'courseReview':await showDecision(id);break
  case 'applyRule':await applyRule();break
  case 'manageRules':view='registry';await home();break
  case 'ruleTask':modal.close();await openTask(+id);break
  }
}
document.addEventListener('click',async ev=>{
  const el=ev.target.closest('[data-do]')
  if($('#menu')&&!ev.target.closest('.account')){$('#menu').hidden=true;$('.userBtn').setAttribute('aria-expanded','false')}
  if(!el||el.dataset.busy||switching)return
  el.dataset.busy='1'
  try{await doIt(el)}catch(ex){setErr(ex,modal.open?modal:root)}
  finally{delete el.dataset.busy}
})
document.addEventListener('change',ev=>{
  const el=ev.target
  if(el.id==='term'){term=el.value;panel()}
  if(el.id==='state'){status=el.value;adminRows()}
  if(el.id==='checkAll'){$$('.tick').forEach(x=>x.checked=el.checked);selected()}
  if(el.classList.contains('tick'))selected()
  if(el.id==='upload')uploadFile(el.files)
  if(['role','secondary'].includes(el.name)&&el.closest('#newuser'))listSecondary()
  if(el.id==='courseSelect')updateWeights()
  if(el.closest('#newclass')&&el.matches('select,[name=term]'))syncRoute()
  if(el.id==='surveyClass'||el.name==='kind')surveyFields(el.id==='surveyClass')
})
document.addEventListener('input',ev=>{
  if(ev.target.id==='search'){search=ev.target.value.trim();adminRows()}
  if(ev.target.id==='studentSearch'){studentSearch=ev.target.value.trim();page=0;people()}
})
document.addEventListener('submit',async ev=>{
  ev.preventDefault()
  const form=ev.target,data=Object.fromEntries(new FormData(form)),submit=ev.submitter
  const dialog=modal.open
  hideErr(dialog?modal:root)
  if(submit)submit.disabled=true
  try{
    if(form.id.startsWith('portal'))return await portalSubmit(form,data)
    switch(form.id){
    case 'login':{
      const label=$('button.primary span',form)
      label.textContent='正在登录'
      const wanted=location.hash.match(/^#course-(t?\d+)$/)?.[1]
      try{
        const login=await req('login',data)
        if(login.activate){setupPrompt(form);break}
        reset();await start(wanted?{report:wanted}:0)
      }
      finally{label.textContent='登录系统'}
      break
    }
    case 'firstSetup':{
      if(data.personal!==data.repeat)throw Error('两次输入的新密码不一致')
      const credentials=Object.fromEntries(new FormData($('#login')))
      await req('login',{...credentials,new_password:data.personal})
      reset();await start();break
    }
    case 'pw':
      if(data.password!==data.again)throw Error('两次输入的新密码不一致')
      await req('password',data);reset();loginPage(true);toast('密码已修改，请重新登录');break
    case 'createSurvey':{
      const payload={kind:data.kind,task_id:Number(data.task_id),count:Number(data.count),
        questions:data.kind==='teaching'?data.questions.split(/\r?\n/).map(s=>s.trim()).filter(Boolean):[]}
      const resp=await req('admin/surveys',payload)
      modal.close()
      await surveyPanel();await surveyDetails(resp.id)
      break
    }
    case 'createClassForm':await createClassForm(form);break
    case 'courseSurveyForm':await saveSurveyCourse(form);break
    case 'newuser':{
      const uid=form.dataset.uid,assigned=[data.role,data.secondary].filter(Boolean)
      delete data.secondary
      if(uid)await req('admin/users/'+uid+'/roles',{roles:assigned})
      else await req('admin/users',{...data,roles:assigned})
      modal.close();await home();toast(uid?'身份已保存':'账号已保存');break
    }
    case 'resolution':await saveDecision(form,data);break
    case 'routeRun':{
      const grades=Object.fromEntries(Object.entries(data).filter(([k])=>k.startsWith('grade-')).map(([k,v])=>[k.slice(6),v]))
      const expected=Object.fromEntries(Object.entries(data).filter(([k])=>k.startsWith('expected-')).map(([k,v])=>[k.slice(9),v?+v:null]))
      await req('course-runs/'+form.dataset.id+'/staff',{expected,teachers:Object.fromEntries(Object.entries(data).filter(([k])=>k.startsWith('owner-')).map(([k,v])=>[k.slice(6),+v])),leader:+form.elements.leader.value,office:+form.elements.office.value,dept:+form.elements.dept.value,rev:+form.dataset.rev,grades})
      modal.close();view='runs';await home();toast('课程配置已保存');break
    }
    case 'newclass':
      if(!data.expected)delete data.expected
      await req('admin/tasks',data)
      modal.close();term=status=search='';await home();toast('已保存');break
    case 'sign':{
      const action=decision,t=task
      if(t.is_course){await signRun(t,action,data.note);break}
      await req('tasks/'+t.id+'/action',{action,version:t.version,report_token:t.report?.token||'',signature:signData,note:data.note})
      modal.close();signData=[]
      const role={submit:'office',approve:'dept',return:'teacher',confirm:'admin'}[action]
      const same=t.my_roles.includes(role)
      const waitForOffice=action==='submit'&&t.my_roles.includes('dept')
      if(action==='confirm'||same||waitForOffice)await openTask(t.id)
      else await home()
      if(demo&&!wifi&&user&&!same&&!(action==='return'&&t.shared_roles.includes('teacher'))){
        const target=$('.pageHead')||$('.titleRow')
        if(target)target.insertAdjacentHTML('afterend',`<aside class="hint between"><span>${actions[action]}已完成。可更换模拟账号继续体验</span>${btn('切换到'+roles[role],'switch','ArrowRight','',`data-id="${role}"`)}</aside>`)
      }
      toast(({confirm:'已确认，签名 PDF 已归档',approve:'已通过，等待系主任确认',submit:'已提交至教研室主任',return:'已退回任课教师'})[action])
      break
    }
    }
  }catch(ex){setErr(ex,modal.open?modal:root)}
  finally{if(submit)submit.disabled=false}
})
document.addEventListener('keydown',ev=>{if(ev.key==='Escape'&&$('#menu'))$('#menu').hidden=true})
window.addEventListener('popstate',()=>{if(user){if(savingNotes||!allowLeave()){history.pushState(null,'',(task.is_course?'#course-':'#class-')+task.id);return}const h=location.hash.match(/^#(course|class)-(t?\d+)$/);(!h?home():h[1]==='course'?openCourse(h[2]):openTask(+h[2])).catch(ex=>toast(ex.message,true))}})
window.addEventListener('pageshow',ev=>{if(ev.persisted)location.reload()})
modal.addEventListener('close',()=>{if(!modal.open){signData=[];modal.innerHTML=''}})
;(async()=>{
  try{
    const ctx=await req('status');demo=ctx.demo;wifi=ctx.wifi;entryUrl=ctx.entry||''
    if(!ctx.session)loginPage();else await start()
  }catch(ex){root.innerHTML=`<main class="wrap">${empty('暂时无法连接',ex.message)}${btn('重新加载','refreshSite','RefreshCw')}</main>`;$('[data-do="refreshSite"]').onclick=()=>location.reload()}
})()


function showQR(){
  popup('手机扫码登录',`<div class="qrCard">
    <img alt="网站登录二维码" src="/api/qr.png" width="230" height="230">
    <div><b>${wifi?'连接同一个 Wi-Fi':'使用手机浏览器打开'}</b>
    <p>${wifi?'请保持本机试用服务运行，只使用模拟账号、虚构成绩和练习签名。':'请使用学院分配的账号。登录后会自动显示本人有权处理的任务。'}</p></div>
    <a href="${e(entryUrl)}">${e(entryUrl)}</a>
    <small>二维码仅包含登录网址，不含密码或学生信息。</small></div>${btn('完成','close','','primary long')}`)
}
function lowest(goals){return goals.map((x,i)=>x===Math.min(...goals)?'L'+(i+1):'').filter(Boolean).join('、')}
function feedback(t){
  const notes=Object.entries(t.data.teaching||{})
  if(!notes.length&&!t.legacy)return ''
  return `<section class="paper section feedback"><h2>教学记录</h2>
  ${t.legacy?'<p class="subtext">这份记录来自旧模板。已签名的历史 PDF 保持原样，原有数据不会转为管理员发起的学生评价。</p>':''}
  ${notes.length?`<dl>${notes.map(([k,v])=>`<div><dt>${e(k)}</dt><dd>${e(v)}</dd></div>`).join('')}</dl>`:''}</section>`
}
async function refreshReview(){
  if(!user||switching||modal.open||document.hidden)return
  updateCounts().catch(()=>{})
  if(task){updatePublication().catch(()=>{});return}
  if(!['office','dept'].includes(user.role)||!$('#panel'))return
  const id=user.id,seq=ticket
  try{
    const [data,runs]=await Promise.all([req('tasks'),req('course-runs')])
    if(seq!==ticket||user?.id!==id||task||!$('#panel')||modal.open||JSON.stringify(data)===JSON.stringify(list)&&JSON.stringify(runs)===JSON.stringify(courseList))return
    list=data;courseList=runs
    if($('#term'))$('#term').outerHTML=terms(true)
    panel()
    toast('审批列表已更新')
  }catch{}
}
document.addEventListener('visibilitychange',refreshReview)
window.addEventListener('focus',refreshReview)
setInterval(refreshReview,20000)

function surveyItem(s){
  const id=`data-id="${s.id}"`
  const pct=Math.round(100*s.received/s.capacity)
  return `<article class="surveyRow">
    <div class="surveyName"><div class="row"><strong>${e(s.title)} · ${e(s.class_name)}</strong>
    <span class="surveyType">${e(s.kind_name)}${isFive(s)?s.batch?' · 学期自评':s.sharing==='class'?' · 班级链接':' · 一次性链接':''}</span>${s.published?'<span class="surveyType">已发布</span>':''}</div>
    <p>${e(s.term)}　·　${e(s.teacher_name)}　·　S${s.id}</p>
    <small>${e(s.owner)} 发起　${e(s.opened)}</small></div>
    <div class="surveyProgress"><div class="between"><span>${s.received} / ${s.capacity} 份</span><small>${pct}%</small></div><progress value="${s.received}" max="${s.capacity}"></progress></div>
    <div>${btn(s.closed?'查看汇总':'分发与管理','viewSurvey',s.closed?'FileText':'ClipboardList',s.closed?'':'primary',id)}</div>
  </article>`
}
async function surveyPanel(){
  const el=$('#surveyPanel')
  if(!el)return
  const [data,termForms]=await Promise.all([req('admin/surveys'),req('admin/class-forms')])
  if(el!==$('#surveyPanel'))return
  const opened=data.filter(s=>!s.closed&&!s.batch),closed=data.filter(s=>s.closed)
  el.innerHTML=`${classPanel(termForms)}${surveyLaunchCard()}<section class="paper section">
    <div class="between"><div><h2>单独发起的问卷</h2><p class="muted">收集中只显示份数。学生评教单独汇总，不计入课程达成度。</p></div>
      <div class="row">${btn('刷新','surveyList','RefreshCw')}${btn('单班发起','newSurvey','Plus','',list.length?'':'disabled')}</div>
    </div>
        <h3>收集中<em>${opened.length}</em></h3>
    ${opened.length?opened.map(surveyItem).join(''):empty('暂无单独收集的问卷',list.length?'学期自评由上方「一班一码」统一管理。':'请先到教学班管理添加课程与班级。','ClipboardList')}
    </section>
    ${closed.length?`<section class="paper section"><h2>已结束<em>${closed.length}</em></h2>${closed.map(surveyItem).join('')}</section>`:''}`
  bindClassPanel(el,termForms)
}
function newSurvey(id){
  if(!list.length)throw Error('请先创建教学班')
  popup('单班发起学生评价',`<form id="createSurvey" class="stack">
    <label>教学班<select name="task_id" id="surveyClass" required>${list.filter(t=>!pilotSix(t.code)).map(t=>opt(t.id,t.title+' · '+t.class_name+' · '+t.teacher_name+' · '+t.term,id)).join('')}</select></label>
    <fieldset class="kindGroup"><legend>评价类型</legend>
      <label><input name="kind" type="radio" value="goals" checked><span>课程目标自评<small>每个目标一题，五级单选</small></span></label>
      <label><input name="kind" type="radio" value="teaching"><span>学生评教<small>学生评价任课教师的教学</small></span></label>
    </fieldset>
    <div id="goalHint" class="muted"></div>
    <label id="teacherItems" hidden>评教题目 <small>可修改，每行一题，最多 8 题，单题最多 100 字</small>
    <textarea rows="4" name="questions" maxlength="808">教师讲解是否清晰，示范是否有助于理解？&#10;教师是否给予了及时、具体的学习反馈？&#10;你对本课程教学的总体评价如何？</textarea></label>
    <label>发放评价码数量 <small>每位学生一个码</small><input type="number" min="1" max="1500" step="1" name="count" inputmode="numeric" required></label>
    <p class="muted" id="surveyHint"></p>
    <div class="noticeBox">目标自评按 A 至 E 五级填写，评教按百分制填写。发起后题目固定。系统不向任课教师分发问卷，请管理员直接将评价码交给学生。</div>
    ${saveBtn('确认发起')}</form>`,'wide')
  surveyFields(true)
}
function surveyFields(changed){
  const f=$('#createSurvey'),t=list.find(k=>k.id===Number(f.elements.task_id.value))
  const locked=['included','filed'].includes(t.state)
  const byGoal=f.elements.kind.value==='goals'
  $('button.primary',f).disabled=byGoal&&locked
  $('#teacherItems').hidden=byGoal
  f.elements.questions.disabled=byGoal
  $('#goalHint').hidden=!byGoal
  if(byGoal)previewQuestions(t)
  const input=f.elements.count
  if(changed)input.value=t.roster_count||t.count||t.course?.expected||(demo?6:'')
  input.max=t.roster_count||1500
  $('#surveyHint').textContent=t.roster_count?'已预置 '+t.roster_count+' 名学生，最多发 '+t.roster_count+' 个码。':'请按本班实际参与人数确认发码数。'
}
async function surveyDetails(id){
  const s=await req('admin/surveys/'+id)
  if(!user||user.role!=='admin')return
  if(s.batch&&!s.closed)return openClassForm(s.batch)
  const group=list.find(r=>r.id===s.task)?.course
  const attr=`data-id="${s.id}"`
  const extra=`<div class="signMeta"><strong>${e(s.title)} · ${e(s.class_name)}</strong><p>${e(s.term)}　·　${e(s.teacher_name)}　·　S${s.id}</p>
    <p>发起人 ${e(s.owner)}　${e(s.opened)}${s.closed?`<br>结束人 ${e(s.closer)}　${e(s.closed)}`:''}</p></div>
    <div class="between"><b>已收回 ${s.received} / ${s.capacity} 份</b><span class="feedbackLabel">${s.closed?'已结束':'收集中'}</span></div>`
  if(!s.closed){
    const shared=s.sharing==='class'
    popup(s.kind_name+' · 分发与管理',`${extra}<div class="qrSplit">
      <div class="qrBox"><img src="/api/admin/surveys/${id}/file/qr" alt="本轮评价的公共填写入口"><a href="/api/admin/surveys/${id}/file/qr" download="学生评价入口_S${id}.png">保存二维码</a></div>
      <div>${shared?'<h3>发送本班匿名自评</h3><p>将二维码或链接发给本班学生。扫码后即可填写，系统仅限制同一浏览器重复提交。请勿公开转发。</p>':`<h3>每人发一条链接</h3>
        <p>下载个人链接表，每人只发一行。也可扫左侧二维码，再输入各自的评价码。</p>
        ${btn('下载评价码表','codes','FileSpreadsheet','primary',attr)}`}
        <div class="copyBox"><input id="surveyURL" value="${e(s.url)}" readonly aria-label="学生公共填写入口">${btn('复制入口','copySurvey')}</div></div>
    </div>
    <div class="noticeBox">${entryUrl?shared?'仅在本班分发。':'请勿转发整份码表。':'当前入口仅在此电脑可用，手机填写请使用校园 HTTPS 站点。'} 请学生用未登录教职工账号的浏览器填写。</div>
    <details><summary>查看本轮题目</summary>${s.questions.map(q=>`<p class="subtext">${e(q.label)}　${e(q.title)}</p>`).join('')}</details>
    ${err()}<div class="end">${isFive(s)&&group?surveyCourseButton(group):''}${btn('刷新进度','viewSurvey','RefreshCw','',attr)}${btn('结束评价','endSurvey','CheckCheck','danger',attr)}</div>`,'wide')
  }else{
    const t=list.find(t=>t.id===s.task)
    popup(s.kind_name+(isFive(s)?' · 五级分布':' · 百分制汇总'),`${extra}
      ${isFive(s)?scaleSummary(s):`<div class="surveySummary">${s.questions.map((q,j)=>`<div><strong>${e(q.label)}</strong><span>${e(q.title)}</span><b>${s.means[j]===null?'无数据':num(s.means[j])}</b></div>`).join('')}</div>
      <p class="subtext">各题均分按 100 分制显示。${s.received?'':'本轮未收到答卷。'}</p>`}
      ${isFive(s)&&group?surveyCourseButton(group):''}${publicationBox(s)}
      ${t?.state==='archived'?`<div class="noticeBox">课程签批结果　${t.certification==null?"考核加权 "+g(t.overall):"认证综合 "+g(t.certification)}　·　总评均分 ${num(t.total)}　·　原归档未改变</div>`:''}
      ${err()}<div class="end">${btn('导出汇总 Excel','surveyXLSX','FileSpreadsheet','',attr)}${btn('下载汇总 PDF','surveyPDF','FileDown','',attr)}</div>`,'wide')
  }
}
