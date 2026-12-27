'use strict'

function surveyCourseButton(a){
  if(pilotSix(a.code))return user.role==='admin'&&a.state!=='archived'?btn('全课问卷','portalPolls','ClipboardList','',courseKey(a.course||a)):''
  return user.role==='admin'&&['draft','returned'].includes(a.state)?
    btn('匿名自评','courseSurvey','ClipboardList','',courseKey(a)):''
}
function surveyLaunchCard(){
  const courses=courseList.filter(a=>!pilotSix(a.code)&&['draft','returned'].includes(a.state))
  if(!courses.length)return ''
  return `<section class="paper section anonCard">
    <div><h2>按单门课程发起</h2><p>适用于需单独组织的课程，可一次生成该课各班问卷。</p></div>
    <div class="anonChoose"><select aria-label="选择学期和课程" id="anonPick">
      ${courses.map(a=>opt(a.id,a.title+' · '+a.term+' · '+a.class_count+' 个班',null)).join('')}
    </select>${btn('管理全课问卷','courseSurvey','ClipboardList','primary')}</div>
  </section>`
}
async function openSurveyCourse(key){
  const data=await req('admin/course-surveys/'+key)
  if(user?.role==='admin')showSurveyCourse(data)
}
function showSurveyCourse(p){
  const rows=p.classes,todo=rows.filter(r=>r.status==='new'),open=rows.filter(r=>r.status==='open')
  const missing=rows.filter(r=>!r.received)
  const done=rows.every(r=>r.status==='published')
  const received=rows.reduce((n,r)=>n+r.received,0)
  const allGrades=rows.every(r=>r.graded)
  const optKey=courseKey(p)
  const mode=r=>r.sharing==='semester'?'学期自评':r.sharing==='class'?'班级链接':'一次性链接'
  const rowAction=r=>{
    const attr='data-id="'+r.sid+'"'
    if(r.status==='new')return `<label class="anonCount">参与人数<input data-count="${r.task}" type="number" min="1" max="${r.limit||1500}" value="${r.capacity??''}" step="1" inputmode="numeric" required aria-label="${e(r.name)}参与人数"></label>`
    if(r.batch)return btn('管理学期问卷','classForm','QrCode','','data-id="'+r.batch+'"')
    if(r.status==='open')return `<div class="anonControls">${r.sharing==='class'?
      btn('复制链接','anonCopy','','','data-url="'+e(r.url)+'"')+link('二维码','anonQR','QrCode',attr):
      btn('下载个人链接','codes','FileDown','',attr)}</div>`
    return link('查看汇总','viewSurvey','ChevronRight',attr)
  }
  const tag=r=>({new:'待生成',open:r.received===r.capacity?'已收齐':'收集中',closed:'待发布',published:'已发布'})[r.status]
  const hint=!todo.length&&rows.some(r=>r.batch)?'请先到「一班一码」统一结束本班学期自评。':todo.length?'按大纲生成问卷，发给对应班级。只需确认参与人数，学生姓名、学号由教师在成绩表中填写。':
    done?(allGrades?'成绩和自评已齐，可在课程总报告核对合成结果。':'已发布匿名自评，等教师成绩齐全后自动合成。'):
    missing.length?missing.length+' 个班尚无有效问卷。各班至少收到一份有效问卷才能整课发布。':
    '结束后填写入口将关闭。仅汇总有效答卷，未提交的问卷不计零分。'
  popup('课程目标匿名自评',`<form id="courseSurveyForm">
    <div class="anonHeading"><div><strong>${e(p.title)}</strong>
    <small>${e(p.term)}　·　${e(p.code)}</small></div>
    <div class="anonNums"><b>${rows.length}</b> 个班　<b>${received}</b> 份有效问卷</div></div>
    <p class="anonDesc">${hint}</p>
    <details class="anonPreview"><summary>查看 ${p.questions.length} 道五级自评题</summary>
      ${p.questions.map(q=>`<p><b>${e(q.label)} · ${e(q.topic)}</b><br>${e(q.title)}</p>`).join('')}
      <p>${fiveRule}。按实际答卷份数计算。</p></details>
    <div class="anonRoster">${rows.map(r=>`<div class="anonRow">
      <div><strong>${e(r.name)}</strong><small>${e([r.grade,r.teacher].filter(Boolean).join(' · '))}</small></div>
      <div class="anonState"><b>${tag(r)}</b>${r.sid?'　'+r.received+' / '+r.capacity+' 份':''}
        <small>${r.sid?mode(r)+' · S'+r.sid:r.limit?'按本班人数预填':'请输入预计参与人数'}</small></div>
      ${rowAction(r)}</div>`).join('')}</div>
    ${todo.length?`<fieldset class="kindGroup anonMode"><legend>新问卷的发放方式</legend>
      <label><input type="radio" name="sharing" value="individual" checked><span>一次性链接<small>正式统计建议使用。每人一条，打开即填，每条只能提交一次。</small></span></label>
      <label><input type="radio" name="sharing" value="class"><span>班级链接或二维码<small>可直接发班群。仅限制同一浏览器重复提交，无法识别更换设备的同一人。</small></span></label>
    </fieldset>`:''}
    <div class="anonMix"><div><b>全课统一比例</b><small>仅用于达成度分析，个人成绩不变。</small></div>
      <div class="anonPercent"><span>考核 <b id="ratioExam">${complement(p.student_percent)}%</b></span>
      <label>自评 <input name="ratio" aria-label="全课学生自评占比" type="number" min="0.01" max="99.99" step="0.01" value="${p.student_percent}" required> %</label></div></div>
    ${rows.some(r=>r.received===1)?'<p class="warning">有班级仅收到 1 份答卷，班级均值会直接反映这位学生的选择。建议等更多学生提交再发布。</p>':''}
    ${p.different?'<p class="warning">各班原比例不同，请核对本次统一使用的比例。</p>':''}
    ${p.pending?'<p class="warning">本课程部分目标待学院核定。自评可以先发布，完整报告待核定后生成。</p>':''}
    ${p.issues.map(x=>'<p class="warning">'+e(x)+'</p>').join('')}
    ${!entryUrl?'<small class="anonLocal">本机链接仅限此电脑使用。手机试填请在同一 Wi-Fi 试用版中生成问卷。</small>':''}
    ${err()}
    <div class="anonFoot"><div class="row">${link('刷新','courseSurvey','RefreshCw',optKey)}
      ${open.some(r=>!r.batch)?link('下载分发包','anonPack','Download',optKey):''}</div>
      <div class="row">${done?btn('查看总报告','anonReport','ChevronRight','',optKey):''}
      <button class="btn primary" type="submit" id="anonSave">${todo.length?'生成 '+todo.length+' 个班的问卷':done?'更新比例':open.length?'结束并发布全课自评':'发布全课自评'}</button></div></div>
  </form>`,'anonModal')
  const form=$('#courseSurveyForm')
  form._plan=p
  const input=form.elements.ratio,submit=$('#anonSave',form)
  input.oninput=()=>{
    $('#ratioExam').textContent=input.validity.valid?complement(input.valueAsNumber)+'%':'—'
    submit.disabled=!!((!todo.length&&rows.some(r=>r.batch))||p.issues.length||(!todo.length&&missing.length)||(done&&!p.different&&input.valueAsNumber===p.student_percent))
  }
  input.oninput()
  modal.scrollTop=0
}
async function saveSurveyCourse(form){
  const p=form._plan,rows=p.classes,todo=rows.filter(r=>r.status==='new')
  const student_percent=form.elements.ratio.valueAsNumber
  const payload={stamp:p.stamp,student_percent}
  if(todo.length){
    payload.counts=Object.fromEntries($$('[data-count]',form).map(el=>[el.dataset.count,el.valueAsNumber]))
    payload.sharing=form.elements.sharing.value
  }else{
    const partial=rows.filter(r=>r.status==='open'&&r.received<r.capacity)
    const changes=rows.some(r=>r.replace||r.status==='published'&&r.student_percent!==student_percent)
    const msg=[p.title+' · '+rows.length+' 个班，'+rows.reduce((n,r)=>n+r.received,0)+' 份有效问卷。']
    if(partial.length)msg.push(partial.map(r=>r.name+' '+r.received+'/'+r.capacity+' 份').join('、')+'，尚未收齐。结束后不能再填写。')
    if(changes)msg.push('将更新已发布的问卷汇总或比例。已保存的第五部分需要重新核对。')
    msg.push('确认按考核 '+complement(student_percent)+'% 和自评 '+student_percent+'% 发布至课程报告？')
    if(!confirm(msg.join('\n')))return
    payload.confirm_partial=!!partial.length
    payload.confirm_replace=changes
  }
  const updated=await req('admin/course-surveys/'+p.id+(todo.length?'/start':'/publish'),payload)
  if(user?.role!=='admin')return
  if(form.isConnected&&modal.open)showSurveyCourse(updated)
  try{
    if(task?.is_course&&task.id===p.id)await openCourse(p.id)
    else if(!task)await home()
  }catch{toast('已保存，请刷新列表。',true)}
}
async function copyClassURL(button){
  const url=button.dataset.url
  try{
    if(!navigator.clipboard)throw Error()
    await navigator.clipboard.writeText(url)
    button.textContent='已复制'
  }catch{
    const el=document.createElement('textarea')
    el.value=url;el.style.cssText='position:absolute;left:0;top:0;opacity:0'
    modal.appendChild(el);el.select()
    if(document.execCommand('copy'))button.textContent='已复制'
    else prompt('请复制本班匿名填写链接',url)
    el.remove()
  }
}
async function classQR(node){
  const body=node.closest('.anonRow')
  let panel=$('.anonQR',body)
  if(panel){panel.remove();return}
  const src='/api/admin/surveys/'+node.dataset.id+'/file/qr'
  panel=document.createElement('div');panel.className='anonQR'
  panel.innerHTML=`<img src="${src}" alt="本班匿名自评二维码">
    <div><b>${e($('strong',body).textContent)}</b><small>限本班学生使用，无需登录或输入评价码。</small>
    <a href="${src}" download="班级匿名自评_S${node.dataset.id}.png">保存二维码</a></div>`
  body.appendChild(panel)
  panel.scrollIntoView({block:'nearest'})
}
