'use strict'

// 文件只保存在当前对话框的内存中。关闭后重新预览，服务器再次核对版本。
function courseBookButton(rows,single=false){
  const active=rows.filter(t=>['empty','draft','returned'].includes(t.state))
  if(!active.length)return !single&&rows[0]?.course&&pilotSix(rows[0].code)?
    `<div class="simpleBook">${btn('下载我的模板','simpleDown','FileDown','',courseKey(rows[0])+' data-mode="mine"')}</div>`:''
  const mine=!single&&active[0].course&&pilotSix(active[0].code)
  const key=courseKey(active[0])+' data-ids="'+active.map(t=>t.id).join(',')+'" data-single="'+(single?'yes':'no')+'"'
  const download=mine?btn('下载我的模板','simpleDown','FileDown','',courseKey(active[0])+' data-mode="mine"'):btn('下载模板','simpleDown','FileDown','',key)
  const sample=demo&&active[0].term.includes('学年码试用')?link('下载模拟成绩表','simpleDown','FileDown',key+' data-mode="sample"'):''
  return `<div class="simpleBook">${download}${btn('上传成绩','courseBook','CloudUpload','primary',key)}</div>${sample}`
}
async function downloadSimple(node){
  if(node.dataset.mode==='mine')return req('teacher/course-book/'+node.dataset.id+'/mine',{},true)
  const ids=node.dataset.ids.split(',').map(Number)
  if(ids.length>100)throw Error('单份文件最多 100 个班，可点击教学班分别下载。')
  await req('teacher/course-book/'+node.dataset.id+'/template',{ids,simple:!node.dataset.mode,blank:node.dataset.mode!=='current',items:node.dataset.mode==='items',sample:node.dataset.mode==='sample'},true)
}
async function courseBook(id,single=false){
  if(user.role!=='teacher'||uploading||savingNotes)return
  if(changedWriting())throw Error('请先保存第五部分后再上传。')
  const seed=task?.id===id&&!task.is_course?task:list.find(t=>t.id===id)
  if(!seed)throw Error('请刷新当前课程。')
  const url='teacher/course-book/'+id+'/'
  popup('上传成绩',`<div class="bookDialog">
    <div class="bookTitle"><strong>${e(seed.title)}</strong><small>${e(seed.term)}${single?' · '+e(seed.class_name):''}</small></div>
    <div id="bookEditor">
      <p>${pilotSix(seed.code)?'极简表从 A2 开始，带提示栏的模板从 A7 开始。':'从 A7 开始。'}<br>每班一页，依次粘贴学号、姓名和各项百分制成绩。请保留表头和工作表名，整页空白会跳过。</p>
      <input type="file" id="bookFile" accept=".xlsx" hidden>
      <button type="button" id="bookChoose" class="btn primary long">${icon('CloudUpload')} 选择 Excel 文件</button>
      <p class="bookFine">无需填写课程信息或学生自评。支持 .xlsx，最大 5 MB。${demo?'仅用模拟数据。':''}</p>
    </div>
    ${err()}<div id="bookResults" hidden></div>
  </div>`,'wide')
  const box=$('.bookDialog'),editor=$('#bookEditor',box),result=$('#bookResults',box)
  const pick=$('#bookFile',box),choose=$('#bookChoose',box)
  choose.onclick=()=>pick.click()
  const show=async(file,stamp='')=>{
    if(!file)return
    hideErr(box)
    const save=$('#bookSave',box),back=$('#bookBack',box)
    for(const b of [choose,save,back])if(b)b.disabled=true
    try{
      if(file.size>5*1024*1024||!file.name.toLowerCase().endsWith('.xlsx'))throw Error('请选择 5 MB 以内的 .xlsx 文件。')
      const data=new FormData();if(single)data.append('single','1');data.append('file',file);data.append('stamp',stamp)
      const res=await req(url+(stamp?'save':'preview'),data)
      if(!box.isConnected||!modal.open)return
      const changed=res.classes.filter(t=>t.changed),counts=res.classes.reduce((s,t)=>s+t.count,0)
      const updated=changed.filter(t=>t.existing)
      editor.hidden=true;result.hidden=false
      result.innerHTML=`<div class="bookStep"><b>${res.saved?'已分班保存':changed.length?'检查通过 · 请核对试算结果':'与已保存内容一致'}</b><small>${res.classes.length} 个班 · ${counts} 人次</small></div>
        <p class="bookFine">${e(file.name)}　·　${e(res.term)}</p>
        ${res.remaining?.length?`<p class="bookNote">尚未录入的班级　${e(res.remaining.join('、'))}。可稍后单独上传。</p>`:''}
        ${res.classes.map(t=>`<div class="bookScore">
          <div class="between"><b>${e(t.name)}　${t.count} 人</b>${res.saved||!t.changed?btn('查看班级','bookOpen','ChevronRight','link','data-id="'+t.id+'"'):'<small>'+(t.existing?'更新草稿':'新增草稿')+'</small>'}</div>
          <div class="bookStats">${[['总评均分',t.total==null?'不折算':num(t.total)],['目标考核',t.pending?'待核':g(t.overall)],['认证综合',t.count_issue?'核对人数':t.pending?'待核':t.mix==null?'待自评':g(t.mix)],['最低综合',g(t.minimum)]].map(([a,b])=>`<div><small>${a}</small><b>${b}</b></div>`).join('')}</div>
          ${t.count_issue?'<p class="warning">有效问卷多于成绩人数。可以保存真实成绩，系统会暂停合成，请核对名单并联系管理员。</p>':''}
          <p>考核达成度　${t.goals.map((v,i)=>'L'+(i+1)+' '+(v==null?'待核':g(v))).join('　')}</p>
          ${t.lowest==null?'':`<small>最低考核值　${g(t.lowest)}</small>`}
          ${t.notice?`<p class="bookNote">${e(t.notice)}</p>`:''}${t.eligibility?`<p class="bookNote">${e(t.eligibility)}</p>`:''}
          ${!t.changed?'<small>成绩未变化，保留原版本。</small>':''}</div>`).join('')}
        ${!res.saved&&updated.length?`<div class="warning">${updated.length} 个已有成绩的班级将生成新版本。原版本保留，请重新核对本人报告的第五部分。</div>`:''}
        ${res.saved?'<p>成绩已分班保存。管理员发布自评后，系统自动合并本人所教班级的数据。</p>':''}
        <div class="end">${res.saved&&seed.course?.teaching_id?link('查看我的报告','run','ChevronRight',courseKey({id:seed.course.teaching_id})):''}${res.saved?btn('完成','close','','primary'):'<button type="button" class="btn" id="bookBack">重新选表</button>'+(changed.length?' <button type="button" class="btn primary" id="bookSave">确认保存 '+changed.length+' 个班</button>':btn('完成','close','','primary'))}</div>`
      modal.scrollTop=0
      if(res.saved){
        term=seed.term
        try{await home()}catch(ex){toast('成绩已保存，请刷新课程列表。',true)}
      }else{
        $('#bookBack',box).onclick=()=>{result.hidden=true;editor.hidden=false;result.innerHTML='';hideErr(box);modal.scrollTop=0}
        if($('#bookSave',box))$('#bookSave',box).onclick=()=>show(file,res.stamp)
      }
    }catch(ex){setErr(ex,box)}
    finally{for(const b of [choose,save,back])if(b)b.disabled=false}
  }
  pick.onchange=()=>{const file=pick.files[0];pick.value='';show(file)}
  pick.click()
}
