'use strict'
async function appointmentPanel(box){
  const data=await req('admin/administrators')
  if(!box.isConnected||!user?.superadmin)return
  const row=a=>{
    const action=(label,value)=>link(label,'portalAppoint','',`data-id="${a.id}" data-revision="${a.revision}" data-mode="${value}"`)
    const state=!a.active?'已停用':a.expires?(a.expires<=data.now?'口令已过期':'待首次登录'):'已启用'
    return `<tr><td><b>${e(a.name)}</b></td><td>${e(a.username)}</td>
         <td>${a.superadmin?'超级管理员':'管理员'}</td><td><span class="managerState ${!a.active||a.expires?'waiting':''}">${state}</span></td>
         <td>${a.superadmin?'当前账号':a.active?action(a.expires?'重发初始口令':'重置口令','reset')+action('停用','disable'):action('重新启用','enable')}</td></tr>`
  }
  box.innerHTML=`<section class="paper section" id="appointments">
    <div class="between"><h2>管理员任命</h2>${btn('任命管理员','portalAppoint','Plus','primary')}</div>
    <p class="subtext">管理员可配置课程和人员、签发年度码、下载登录卡、发布问卷及管理归档。仅超级管理员可任命和停用管理员。</p>
    <div class="overflow"><table class="accounts"><thead><tr><th>姓名</th><th>登录账号</th><th>权限</th><th>状态</th><th>操作</th></tr></thead><tbody>
    ${data.items.map(row).join('')}</tbody></table></div>
  </section>
  <section class="paper section adminLog"><h3>任命与登录卡下载记录</h3>
    <p class="subtext">最近 30 条操作，不记录口令或年度码。</p>
    ${data.history.map(r=>`<div class="auditRow"><time>${e(r.at)}</time><b>${e(r.action)}</b><span>${e(r.target)}${r.username?'（'+e(r.username)+'）':''} ${e(r.detail)}</span><small>操作人　${e(r.actor||'服务器运维')}</small></div>`).join('')}
  </section>`
}
function appointDialog(node){
  if(!user?.superadmin)throw Error('仅超级管理员可以操作。')
  const {mode,id,revision}=node.dataset
  if(!id){
    popup('任命管理员',`<form id="portalAppoint" class="stack">
      <p class="subtext">为受任人创建独立的管理账号。若本人兼任授课或审批工作，原身份和登录方式继续保留。</p>
      ${field('name','姓名','填写受任人姓名','text',24)}
      <label>管理账号<input type="text" name="username" autocomplete="off" placeholder="例如 pe.manage01" minlength="3" maxlength="40" required autocapitalize="none" spellcheck="false"></label>
      <small>3 至 40 位英文字母、数字、点、短横线或下划线。</small>
      <label class="accept"><input type="checkbox" required>已核对人选，同意授予管理员权限。</label>
      ${saveBtn('任命并生成初始口令')}</form>`)
    return
  }
  const parts=node.closest('tr').cells
  const title={disable:'停用管理员',enable:'重新启用管理员',reset:'重置管理员口令'}[mode]
  const copy=mode==='disable'?'停用后该管理员会立即退出，无法继续访问管理后台。已完成的工作和操作记录将保留。':
    '将生成新的初始口令，旧口令及登录会话立即失效。请私下交给本人，重新登录时须修改密码。'
  popup(title,`<form id="portalAppoint" data-id="${id}" data-revision="${revision}" data-mode="${mode}" class="stack">
    <strong>${e(parts[0].textContent)}　${e(parts[1].textContent)}</strong><p>${copy}</p>${saveBtn('确认'+title)}</form>`)
}
async function saveAppointment(form,data){
  const {id,mode,revision}=form.dataset
  const before=session
  const result=await req('admin/administrators'+(id?'/'+id:''),id?{action:mode,revision:+revision}:data)
  if(before!==session||!user?.superadmin)return
  modal.close()
  if(result.code){
    popup('请单独交付初始口令',activationList([result]).replace('“账号管理”','“管理员任命”')+
       btn('已妥善保存','close','','primary long'),'wide')
    copyHandlers([result])
    modal.addEventListener('close',()=>{if(!modal.open)modal.replaceChildren()},{once:true})
  }else toast('管理员已停用，原会话已退出')
  if(view==='appointments')await appointmentPanel($('#adminTools'))
}

function cardScope(g){
  const ready=g.people.filter(p=>p.card_ready)
  const byId=new Map(g.people.map(p=>[p.id,p]))
  const canUse=g.year===null||g.year===authList.year
  const isAll=ready.length===g.people.length
  const cardButton=$('#downloadAllCards')
  cardButton.disabled=!authList.card_url||!ready.length
  cardButton.innerHTML=icon('FileDown',18)+(isAll?'下载全部登录卡':ready.length?'下载可用登录卡':'下载登录卡')+(ready.length?'（'+ready.length+' 张）':'')
  const msg=$('#cardHint')
  msg.textContent=!canUse?'仅可下载本学年有效的登录卡。':!authList.card_url?'请先配置正式的校园 HTTPS 网址。':
    '可下载 '+ready.length+' / '+g.people.length+' 人。每位教师一张 PNG，重复下载不会换码。'
  const wait=g.people.filter(p=>!p.card_ready)
  $('#cardWait').innerHTML=canUse&&wait.length?`<details><summary>本次未包含 ${wait.length} 人，查看原因</summary>
    ${wait.map(p=>`<div>${e(p.name)}（${e(p.number)}）　${e(p.state)}</div>`).join('')}</details>`:''
  for(const area of $$('.staffGrid [data-teacher]')){
    const uid=Number(area.dataset.teacher)
    const p=byId.get(uid)
    const attr='data-id="'+uid+'"'
    area.innerHTML=p?link('下载个人模板','portalTemplates','FileDown',attr)+
      (p.card_ready&&authList.card_url?link('下载登录卡','portalCards','Download',attr+' aria-label="下载'+e(p.name)+'的登录卡"'):''):''
  }
}
async function downloadCards(node,id){
  const {key,revision}=facultyScope()
  const before=session
  const original=node.innerHTML
  node.disabled=true
  node.textContent='正在生成…'
  const scope=$('#facultyPeriod')
  if(scope)scope.disabled=true
  try{
    const result=await req('admin/teacher-exports/cards',{key,revision,teacher:id?Number(id):null},'attachment')
    if(session!==before||user?.role!=='admin')return
    saveFile(result.blob,result.name)
    toast(id?'已开始下载该教师的登录卡，请核对姓名后单独发送。':'已开始下载登录卡压缩包，请解压后逐人私发。')
  }finally{
    if(scope)scope.disabled=false
    node.innerHTML=original
    node.disabled=false
  }
}
