'use strict'
// 电脑仅轮询发起人的当前工单。签名和业务操作在手机端一次确认。
function bindInk(){
  const form=$('#ink').closest('form'), saved=form.id==='portalSign'
  const accept=$('#signOK',form)
  const pad=courseInk.attach(form,(lines,valid)=>{
    signData=lines
    if(accept)accept.disabled=!valid
  })
  if(saved){
    const mode=form.elements.method
    mode.onchange=()=>{
      pad.clear()
      form.querySelector('.freshInk').hidden=mode.value!=='fresh'
    }
  }
  const area=document.createElement('section')
  area.className='handoff'
  const trigger=document.createElement('button')
  trigger.className='btn phoneAction';trigger.type='button'
  trigger.innerText='手机扫码签名'
  area.append(trigger)
  const slot=document.createElement('div')
  area.append(slot)
  const before=saved?form.querySelector('.signMeta'):form.querySelector('[name="note"]')?.closest('label')
  if(before)before.after(area);else form.prepend(area)
  let ticket='',timer=0,closed=false,serial=0
  const enroll=form.id==='portalEnroll',change=form.id==='portalOffice'
  const ref=change?Number(form.dataset.id):enroll?0:Number(String(task.id).replace(/^t/,''))
  const kind=enroll?'enroll':change?'change':task.is_teaching?'teaching':task.is_course?'course':'task'
  const id=task?.id
  function revoke(){
    serial++;clearTimeout(timer)
    if(ticket){
      const t=ticket;ticket=''
      req('sign/cancel',{ticket:t}).catch(()=>{})
    }
  }
  function dispose(){
    if(closed)return
    closed=true;revoke()
    observer.disconnect()
    window.removeEventListener('pagehide',dispose)
    modal.removeEventListener('close',dispose)
  }
  const observer=new MutationObserver(()=>{if(!form.isConnected)dispose()})
  observer.observe(enroll?root:modal,{childList:true,subtree:true})
  if(!enroll)modal.addEventListener('close',dispose)
  window.addEventListener('pagehide',dispose)
  function back(msg=''){
    revoke();trigger.hidden=false
    form.classList.remove('scanning')
    slot.textContent=msg
  }
  form.addEventListener('submit',ev=>{
    if(form.classList.contains('scanning')||saved&&form.elements.method.value==='fresh'&&!pad.valid()){
      ev.preventDefault();ev.stopPropagation();setErr(Error('请先完成本次签名。'),form)
    }
  },true)
  trigger.onclick=async()=>{
    if(closed||trigger.disabled)return
    if(!entryUrl){
      slot.textContent='当前仅本机可用。请用「启动同网试用」打开模拟站点，或使用校园 HTTPS 网址。也可在本页直接手写或上传。'
      return
    }
    if(change&&!form.elements.result.value){form.elements.result.reportValidity();return}
    const action=enroll?'enroll':change?form.elements.result.value:saved?'submit':decision
    const label=({allow:'同意修改',deny:'驳回申请',enroll:'登记本人签名'})[action]||actions[action]
    trigger.disabled=true
    const seq=++serial,originalSession=session
    try{
      const body={kind,ref,action,version:enroll?0:change?Number(form.dataset.version):task.version,
        revision:change||enroll?'':task.report?.token||'',note:form.elements.note?.value||''}
      const v=await req('sign/create',body)
      if(seq!==serial||closed){req('sign/cancel',{ticket:v.ticket}).catch(()=>{});return}
      ticket=v.ticket
      trigger.hidden=true
      form.classList.add('scanning')
      slot.innerHTML='<div class="scanBox"><b></b><img alt="本人本次签名二维码"><p role="status"></p><small></small><button type="button" class="btn">取消扫码，返回本页签名</button></div>'
      slot.querySelector('b').textContent=user.name+' · '+roles[user.role]+' · '+label
      const image=slot.querySelector('img')
      image.src=v.qr
      const msg=slot.querySelector('p')
      msg.textContent='请用手机扫码，二维码 5 分钟内有效'
      slot.querySelector('small').textContent=(wifi?'手机与本机连接同一 Wi-Fi。':'')+'请勿转发二维码。核验身份后可在手机上直接确认。请保持本页打开。'
      slot.querySelector('button').onclick=()=>back()
      area.scrollIntoView({block:'nearest'})
      async function poll(){
        if(closed||seq!==serial)return
        try{
          const result=await req('sign/status',{ticket})
          if(closed||seq!==serial)return
          if(result.state==='done'){
            ticket='';dispose()
            if(!enroll)modal.close()
            try{
              if(enroll)await start()
              else if(change)await home()
              else if(kind==='task')await openTask(id)
              else await openCourse(id)
            }catch{toast('签名已完成，请刷新核对进度');return}
            if(session!==originalSession||!user)return
            if(result.receipt&&document.querySelector('#main')){
              const receipt=document.createElement('section')
              receipt.className='mobileReceipt'
              receipt.innerHTML='<div><b></b><p>本人签名已同步</p></div>'+inkSvg(result.receipt)+'<button type="button" class="btn link">收起</button>'
              receipt.querySelector('b').textContent=user.name+' · '+roles[user.role]+' · '+label
              receipt.querySelector('button').onclick=()=>receipt.remove()
              document.querySelector('#main').prepend(receipt)
              setTimeout(()=>receipt.remove(),30000)
            }
            toast('手机已完成'+label)
            return
          }
          image.hidden=result.state==='verified'
          msg.textContent=(image.hidden?'手机已核验，等待本人确认':'等待手机扫码')+' · 剩余 '+result.seconds+' 秒'
        }catch(err){
          if(closed||seq!==serial)return
          if(err.name!=='TypeError'){back(err.message);return}
          msg.textContent='正在重新连接，请保持页面打开。'
        }
        timer=setTimeout(poll,1800)
      }
      timer=setTimeout(poll,1200)
    }catch(ex){if(!closed)back(ex.message)}
    finally{trigger.disabled=false}
  }
}
