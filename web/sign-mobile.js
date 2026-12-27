'use strict'
;(()=>{
  const ticket=location.hash.slice(1),get=id=>document.getElementById(id)
  history.replaceState(null,'',location.pathname)
  const check=get('check'),form=get('decide'),wait=get('progress'),fail=get('error')
  let proof='',ink=[],busy=false
  async function send(path,fields={}){
    fail.hidden=true
    const res=await fetch('/api/sign/'+path,{method:'POST',credentials:'omit',cache:'no-store',
      headers:{'Content-Type':'application/json','X-Course-App':'1'},body:JSON.stringify({...fields,ticket})})
    const data=await res.json()
    if(!res.ok)throw Error(data.detail||'本次操作未完成，请回到电脑核对。')
    return data
  }
  function error(ex){
    fail.hidden=false
    fail.textContent=ex instanceof TypeError?'网络连接中断。请检查电脑上的签批状态，再决定是否重试。':ex.message
    fail.scrollIntoView({block:'nearest'})
  }
  async function init(){
    try{
      if(!/^[\w-]{43}=$/.test(ticket))throw Error('请从电脑上的本次签名二维码进入。')
      const meta=await send('info')
      get('demo').hidden=!meta.demo
      get('who').textContent=meta.role+'  /  '+meta.label
      get('how').textContent=meta.by_code?'请输入本人的学年码。本次核验不会更换已绑定的电脑。':'请使用电脑端发起此次签批的本人账号和密码。'
      get('account').hidden=meta.by_code
      check.elements.username.required=!meta.by_code
      if(meta.by_code){
        get('prompt').textContent='四位学年码'
        Object.assign(check.elements.password,{inputMode:'numeric',pattern:'[0-9]{4}',maxLength:4,autocomplete:'off'})
      }
      check.hidden=false
    }catch(ex){error(ex)}
    finally{wait.hidden=true}
  }
  function review(doc){
    const enroll=doc.action==='enroll'
    proof=doc.proof
    check.reset();check.hidden=true
    get('actor').textContent=doc.name+'  /  '+doc.role+'  /  '+doc.label
    get('subject').textContent=doc.title
    get('meta').textContent=[doc.term,doc.person,doc.scope,doc.version?'第 '+doc.version+' 版':''].filter(Boolean).join(' · ')
    get('brief').textContent=enroll?'签名保存在本人名下。请保持电脑登记页打开，等待签名同步。':
      (doc.reason?'修改申请　'+doc.reason:[doc.count?doc.count+' 人':'',doc.overall!=null?'综合达成度 '+doc.overall.toFixed(4):''].filter(Boolean).join('　'))
    get('read').hidden=!doc.goals?.length&&!doc.answers?.some(Boolean)
    for(const z of doc.goals||[]){
      const p=document.createElement('p')
      p.textContent=z.name+'　'+Number(z.value).toFixed(4);get('content').append(p)
    }
    for(const [i,t] of (doc.answers||[]).entries()){
      const head=document.createElement('b'),detail=document.createElement('p')
      head.textContent=doc.sections[i]||'教师意见'
      detail.textContent=t;get('content').append(head,detail)
    }
    get('opinion').hidden=enroll;form.elements.note.value=doc.note
    if(['return','deny'].includes(doc.action)){
      form.elements.note.required=true;get('opinion').querySelector('span').textContent='原因（必填）'
    }
    get('consent').textContent=enroll?'我确认这是本人签名，同意保存为本人的常用签名。':
      '我已核对材料及本人签名，确认本次操作为“'+doc.label+'”。'
    get('go').textContent=enroll?'保存本人签名':'确认'+doc.label
    if(['deny','return'].includes(doc.action))get('go').classList.add('caution')
    form.hidden=false
    courseInk.attach(form,(a,ok)=>{ink=a;get('go').disabled=busy||!ok})
    window.scrollTo(0,0)
  }
  check.onsubmit=async ev=>{
    ev.preventDefault()
    if(busy)return
    busy=true;check.querySelector("button").disabled=true
    try{review(await send('verify',Object.fromEntries(new FormData(check))))}
    catch(ex){error(ex)}
    finally{busy=false;check.elements.password.value='';check.querySelector("button").disabled=false}
  }
  form.onsubmit=async ev=>{
    ev.preventDefault()
    if(busy||!courseInk.enough(ink))return
    busy=true;get('go').disabled=true
    try{
      const result=await send('submit',{proof,ink,note:form.elements.note.value,consent:form.elements.consent.checked})
      proof='';ink=[];form.reset();form.replaceChildren();form.hidden=true
      wait.textContent=result.state==='transfer'?'签名已发送，请在电脑上查看登记结果。':'已完成“'+result.label+'”。电脑端将同步更新，可以关闭本页。'
      wait.hidden=false;window.scrollTo(0,0)
    }catch(ex){error(ex)}
    finally{busy=false;if(get('go'))get('go').disabled=!courseInk.enough(ink)}
  }
  window.addEventListener('pageshow',e=>{if(e.persisted)location.reload()})
  init()
})()
