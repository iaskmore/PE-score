'use strict'

function semesterBar(){
  return `<section class="paper termImport">
    <div class="termBlurb"><div class="termIcon">${icon('FileSpreadsheet',25)}</div><div>
      <h2>整学期开课</h2><p>每班一行。任课教师填在第 5 列，同一教师的多个班自动合并评价。</p>
    </div></div>
    <div class="termBtns">${btn('下载开课表','termTemplate','FileDown') }${btn('导入 Excel','termPick','CloudUpload','primary')}</div>
    <div class="termHelp"><span>学期只填一次。同一门课从第二个班起，可留空负责人和两级主任。</span>
    <span>${link('一班一码','manageSurvey','QrCode')}${demo?link('乒乓球五班示例','fiveExample','FileSpreadsheet')+link('两课四班示例','termSample','FileSpreadsheet'):''}${link('填写说明','termGuide','CircleHelp')}</span></div>
  </section>`
}
function semesterGuide(){
  popup('一张表配置一个学期',`<div class="guide">
   ${[
    ['下载开课表','从第 5 行开始，每班一行。第一行填学期，以下空白沿用上一行。课程可用名称或课程代码，年级、班名和任课教师逐行填写。应交人数可以留空。'],
    ['关联已有账号','从下拉菜单选人，或直接粘贴登录账号、唯一姓名。重名时填“姓名（账号）”或“@登录账号”。'],
    ['指定负责人和审批人','同一学期同一门课只需填写一组负责人和两级主任。负责人查看全课汇总。任课教师各自填报和签名，可兼任主任。已建班的课程允许沿用已有签批人。'],
    ['首次开课的同事',wifi?'同网试用仅使用预设账号，账号与身份不可新增。':'写“姓名（工号）”，例如“李明（T006）”。工号将作为登录账号。开课表内不要写密码。新增账号和兼任身份须在预览中确认。'],
    ['核对并确认','上传时先检查，不写入数据。错误会显示行号，改好后整表重传。相同记录会跳过。提交后的课程不能追加教学班。'],
    ['复用上学期配置','选择上学期，点“导出配置”。把表中 A5 的学期改成新学期，再调整有变化的班级或人员。']
   ].map(([h,b],i)=>`<div><span>${i+1}</span><div><b>${h}</b><p>${b}</p></div></div>`).join('')}
   ${btn('知道了','close','','primary long')}</div>`)
}
function importStats(s){
  return `<div class="termStats">${[[s.courses,'门课程'],[s.new_classes,'新增班级'],[s.skipped,'跳过重复'],[s.accounts,'关联人员'],[s.new_accounts,'新增账号']].map(([n,l])=>`<div><strong>${n}</strong><span>${l}</span></div>`).join('')}</div>`
}
function previewRows(data){
  const persons=new Map(data.people.map(p=>[p.username,p]))
  const cell=uid=>`<td>${e(persons.get(uid).name)}<small>${e(uid)}</small></td>`
  const action={new:'新增',exists:'已有',duplicate:'表内重复'}
  const changes=data.people.filter(p=>p.added.length)
  return `${importStats(data.summary)}
    ${data.warnings.length?`<div class="warning">${data.warnings.map(v=>`<p>${e(v)}</p>`).join('')}</div>`:''}
    <small class="termSwipe">左右滑动表格，核对负责人、两级主任和导入结果。</small>
    <div class="overflow termGrid" role="region" aria-label="开课表预览" tabindex="0"><table><thead><tr>${['行','课程与学期','年级与班级','任课教师','课程负责人','教研室主任','系主任','结果'].map(v=>`<th>${v}</th>`).join('')}</tr></thead>
    <tbody>${data.rows.map(x=>`<tr><td>${x.line}</td>
     <td><b>${e(x.title)}</b> <small>${e(x.code)}</small><small>${e(x.term)}</small></td>
     <td>${e(x.class_name)}<small>${e(x.grade)}${x.expected?' · '+x.expected+' 人':''}</small></td>
     ${cell(x.teacher)}${cell(x.leader)}${cell(x.office)}${cell(x.dept)}
     <td><span class="badge ${x.result==='new'?'filed':'empty'}">${action[x.result]}</span></td></tr>`).join('')}</tbody></table></div>
    ${changes.length?`<div class="grantPanel"><h3>账号与权限变更</h3>
      <div class="grantList">${changes.map(p=>`<p><b>${e(p.name)}（${e(p.username)}）</b> ${p.id?'增加兼任':'新建账号'} · ${p.added.map(k=>roles[k]).join('、')}</p>`).join('')}</div>
      <label><input type="checkbox" id="termAuthorize">我已核对以上工号和新增身份</label></div>`:''}
    ${data.checks.length?`<div class="grantPanel"><h3>请核对本批课程规则</h3>
      <div class="grantList">${data.checks.map(r=>`<p><b>${e(r.title)}${r.pending?' · 部分目标待核':''}</b>　${e(r.text)}</p>`).join('')}</div>
      <label><input type="checkbox" id="termReviewed">我已阅读适用规则。待核课程仍需学院核定后才能签批。</label></div>`:''}
    ${!data.summary.new_classes?'<p class="noticeBox">配置与系统一致，无需写入。已有成绩、问卷和归档均保留。</p>':''}`
}
function activationList(rows){
  return `<div class="grantPanel"><h3>管理与审批初始口令</h3><p>初始口令仅在此显示，7 天内有效。请私下逐人交付。首次登录须修改密码，过期后可在“账号管理”重新签发。</p>
   <div class="grantList">${rows.map(r=>`<div class="keyLine"><b>${e(r.name)}</b><span>账号　${e(r.username)}</span><code>${e(r.code)}</code>
    <button class="btn" type="button" data-copy-account>复制这位</button></div>`).join('')}</div></div>`
}
function copyHandlers(rows){
  $$('[data-copy-account]',modal).forEach((button,i)=>button.onclick=async()=>{
    const item=rows[i]
    try{
      await navigator.clipboard.writeText(`${item.name}，您的课程评价系统账号为 ${item.username}，初始口令为 ${item.code}。请在 7 天内登录并修改密码。`)
      button.textContent='已复制'
    }catch{button.textContent='请手动复制'}
  })
}
function semesterPicker(){
  if(user.role!=='admin')return
  popup('导入学期开课表',`<div class="termBox">
    <input id="termFile" hidden type="file" accept=".xlsx">
    <div id="termBrief" role="status">选择一份 .xlsx 开课表，先检查再确认。单次最多 1,500 行、5 MB。</div>
    <div id="termBody"></div>${err()}<div class="end termFoot"><button type="button" class="btn" id="termChoose">选择开课表</button>
    <button id="termCommit" type="button" class="btn primary" hidden>确认导入</button></div>
  </div>`,'semesterModal')
  const box=$('.termBox'),field=$('#termFile'),choose=$('#termChoose'),commit=$('#termCommit')
  const brief=$('#termBrief'),body=$('#termBody')
  let input,plan,saving=false
  const ready=()=>commit.disabled=saving||$$('.grantPanel input',box).some(x=>!x.checked)
  const block=ev=>{if(saving)ev.preventDefault()}
  modal.addEventListener('cancel',block)
  modal.addEventListener('close',()=>modal.removeEventListener('cancel',block),{once:true})
  const close=$('[data-do=close]',modal)
  const run=async save=>{
    if(!input||saving)return
    hideErr(box)
    saving=save
    choose.disabled=commit.disabled=true
    if(save)close.disabled=true
    brief.textContent=save?'正在保存整批配置…':'正在核对课程、班级及账号…'
    const file=new FormData()
    file.append('file',input)
    if(save){
      file.append('stamp',plan.stamp)
      file.append('authorize',String(!!$('#termAuthorize',box)?.checked))
      file.append('reviewed',String(!!$('#termReviewed',box)?.checked))
    }
    try{
      const result=await req('admin/semester/'+(save?'apply':'preview'),file)
      if(!modal.open||!box.isConnected)return
      if(!save){
        choose.textContent='重新选表'
        if(result.errors.length){
          brief.textContent='发现 '+result.error_count+' 处问题，本次未写入。请修改后重新选择文件。'
          body.innerHTML=`<div class="termErrors">${result.errors.map(x=>`<p>${e(x)}</p>`).join('')}</div>`
        }else{
          plan=result
          brief.textContent='预检通过 · '+input.name+'　请核对人员分工和新增班级。'
          body.innerHTML=previewRows(plan)
          commit.hidden=!plan.summary.new_classes
          commit.textContent='确认导入 '+plan.summary.new_classes+' 个班'
          $$('.grantPanel input',box).forEach(x=>x.onchange=ready)
        }
        modal.scrollTop=0
      }else{
        const s=result.summary
        const message='新增 '+s.new_courses+' 门课程、'+s.new_classes+' 个班，跳过 '+s.skipped+' 行重复配置。'
        view='runs';term=s.terms.length===1?s.terms[0]:'';search=status=''
        if(result.initial.length){
          $('#modalTitle').textContent='导入完成'
          brief.textContent=message+' 任课教师请在“教师授权”签发年度码。'
          body.innerHTML=activationList(result.initial)
          copyHandlers(result.initial)
          $('.termFoot',box).innerHTML=btn('完成','close','','primary')
          modal.scrollTop=0
        }else{modal.close();toast(message)}
        try{await home()}catch{toast('导入已完成，请刷新列表。',true)}
      }
    }catch(ex){
      brief.textContent='请核对开课表或刷新当前配置后重试。'
      commit.hidden=true
      setErr(ex,box)
    }finally{
      saving=false
      close.disabled=false
      choose.disabled=false
      ready()
    }
  }
  commit.onclick=()=>{if(plan?.stamp&&!commit.disabled&&!commit.hidden)run(true)}
  choose.onclick=()=>field.click()
  field.onchange=()=>{
    const f=field.files[0]
    if(!f)return
    field.value='';body.innerHTML='';plan=null;commit.hidden=true
    if(!f.name.toLowerCase().endsWith('.xlsx')||f.size>5*1024*1024)return setErr('请选择 5 MB 以内的 .xlsx 开课表',box)
    input=f
    run(false)
  }
  field.click()
}
async function renewInitial(id){
  const person=info.users.find(p=>p.id===id)
  if(!person?.pending_setup||!confirm('重新签发 '+person.name+' 的初始口令？原口令将立即失效。'))return
  const result=await req('admin/users/'+id+'/issue-setup',{})
  popup('初始口令已更新',activationList([result])+btn('完成','close','','primary long'),'wide')
  copyHandlers([result])
}
function setupPrompt(form){
  popup('首次登录，请设置个人密码',`<form class="stack" id="firstSetup">
   <p class="muted">账号 ${e(form.elements.username.value)}，请设置至少 10 位的新密码。</p>
   ${field('personal','新密码','','password',128)}${field('repeat','再次输入','','password',128)}
   ${saveBtn('设置密码并登录')}</form>`)
  $$('#firstSetup input').forEach(el=>el.autocomplete='new-password')
}
