'use strict'
// 所有选择只保留在本页内存。最后核对时只请求一次，失败可在原页重试。
const {enterTerm,termPreview}=(()=>{
  let info,ref,pass='',index=0,choices=[],skip=[],reviewing=false,busy=false
  const className=()=>[info.term,info.grade,info.name].map(e).join(' · ')
  function shell(){
    document.body.classList.add('termStudent')
    document.title='学期匿名自评 · 体育科学学院'
    $('.responseCard>header').hidden=true
    area.removeAttribute('aria-live')
    $('#mode').textContent=trialMode?'模拟试填':'匿名自评'
    area.innerHTML=msg()+'<p>正在核对本班问卷…</p>'
  }
  async function enterTerm(id){
    shell();ref=id
    try{
      info=await post('term/check',{ref})
      if(!info.need_code){start();return}
      area.innerHTML=`<div class="termTop"><small>${className()}</small><h1>学期匿名自评</h1></div>
        <form class="termBody stack" id="termEntry"><div><h2>请输入匿名码</h2>
        <p>本学期所有课程只需输入一次。无需姓名、学号，请使用自己随机领取的码。</p></div>
        <label>匿名码<input id="termPass" autocomplete="off" spellcheck="false" placeholder="10 位字母和数字" type="text" required maxlength="32" autocapitalize="characters"></label>${msg()}
        <button class="btn primary">开始评价 ${nextIcon}</button></form>`
      $('#termEntry').addEventListener('submit',async ev=>{
        ev.preventDefault();ev.stopPropagation()
        if(busy)return
        const b=ev.currentTarget.querySelector('button')
        busy=b.disabled=true
        try{
          pass=$('#termPass').value.trim()
          if(!pass)throw Error('请填写匿名码。')
          info=await post('term/check',{ref,code:pass})
          start()
        }catch(ex){pass='';fail(ex)}finally{b.disabled=busy=false}
      })
    }catch(ex){
      area.innerHTML='<div class="termBody replyDone"><h2>学期匿名自评</h2>'+msg()+'<p>如有疑问，请联系学院管理员。</p></div>'
      fail(ex)
    }
  }
  async function termPreview(){
    shell()
    const data=await Promise.all(['27EX2120','27D53141'].map(async code=>{
      const r=await fetch('/api/student/preview?code='+code,{cache:'no-store'})
      if(!r.ok)throw Error('试填暂不可用。')
      return r.json()
    }))
    info={term:'模拟学期',grade:'2026级',name:'体育教育 1 班',demo:true,preview:true,options:data[0].options,
      courses:data.map((c,i)=>({...c,course:c.code,teacher:'模拟教师',optional:i===1}))}
    start()
  }
  function start(){
    choices=info.courses.map(c=>c.questions.map(()=>''))
    skip=choices.map(()=>false);index=0;reviewing=false
    show()
  }
  window.addEventListener('beforeunload',ev=>{
    if(!info?.preview&&(skip.some(Boolean)||choices.some(row=>row.some(Boolean)))){
      ev.preventDefault();ev.returnValue=true
    }
  })
  function top(title,sub,step){
    const n=choices.length
    return `<div class="termTop"><small>${className()}</small>
      <div class="between"><h1 tabindex="-1">${e(title)}</h1><b>${step?step+' / '+n:'共 '+n+' 门'}</b></div>
      <div class="termSub">${e(sub)}</div>
      <div class="termTrack"><i style="width:${100*(step||n)/n}%"></i></div></div>`
  }
  function focus(){
    area.querySelector('h1')?.focus({preventScroll:true})
    window.scrollTo(0,0)
  }
  function show(){
    const c=info.courses[index],n=choices.length
    area.innerHTML=top(c.title,c.teacher+' · '+c.questions.length+' 个课程目标'+(c.optional?' · 部分同学修读':''),index+1)+
      `<div class="termBody">
      <div class="termHint">${info.preview?'仅供试填，不保存答案。':'匿名填写，不收集姓名、学号。'}全部课程填完后一次提交。</div>
      ${c.optional?`<label class="termSkip"><input type="checkbox" id="termSkip" ${skip[index]?'checked':''}>我本学期未修读这门课</label>`:''}
      <div id="termQuestions" ${skip[index]?'hidden':''}>${c.questions.map((q,j)=>`<fieldset class="termQ" id="termQ${j}">
        <legend><span>${j+1}</span> ${e(q.title)}</legend>
        <div class="termRatings">${info.options.map(o=>`<label><input type="radio" aria-label="${e(o.label)}" name="target${j}" data-q="${j}" value="${e(o.key)}" ${choices[index][j]===o.key?'checked':''}>
          <span><b>${e(o.key)}</b>${o.key==="E"?"完全没":e(o.label.slice(0,2))}<br>实现</span></label>`).join('')}</div></fieldset>`).join('')}</div>
      <p id="termSkipped" ${skip[index]?'':'hidden'}>这门课将跳过，不计入评价人数。</p>
      ${msg()}<div class="termNav">${index>0&&!reviewing?'<button type="button" class="btn" data-term="prev">上一门</button>':''}
      <button type="button" class="btn primary" data-term="next">${reviewing?'返回核对':index===n-1?'核对评价':'下一门'} ${nextIcon}</button></div></div>`
    focus()
  }
  function review(){
    reviewing=true
    const n=choices.length-skip.filter(Boolean).length
    area.innerHTML=top('核对评价','已评价 '+n+' 门'+(skip.includes(true)?' · 未修读 '+(choices.length-n)+' 门':''))+
    `<div class="termBody"><div class="termHint">按课程目标顺序显示选择，点课程可修改。${info.preview?'试填不会保存。':'提交后不能修改。'}</div>
    <div class="termReview">${info.courses.map((c,i)=>`<button type="button" data-term="edit" data-at="${i}">
      <span><strong>${e(c.title)}</strong><small>${skip[i]?'未修读 · 不计入统计':choices[i].map(k=>e(info.options.find(o=>o.key===k).label)).join(' · ')}</small></span>
      <b>修改</b></button>`).join('')}</div>${msg()}<button type="button" class="btn primary long" data-term="send" ${n?'':'disabled'}>
      ${info.preview?'完成试填':'确认提交'} · ${n} 门 ${tickIcon}</button>
      ${n?'':'<p>至少完成一门实际修读的课程。如课程不符，请联系管理员。</p>'}</div>`
    focus()
  }
  area.addEventListener('change',ev=>{
    const input=ev.target
    if(input.matches('.termRatings input'))choices[index][+input.dataset.q]=input.value
    else if(input.id==='termSkip'){
      skip[index]=$('#termQuestions').hidden=input.checked
      $('#termSkipped').hidden=!input.checked
    }else return
    $('#message').hidden=true
  })
  area.addEventListener('click',async ev=>{
    const b=ev.target.closest('button[data-term]')
    if(!b||busy)return
    switch(b.dataset.term){
      case 'edit':index=+b.dataset.at;show();return
      case 'prev':index--;show();return
      case 'next':{
        const first=choices[index].indexOf('')
        if(!skip[index]&&first!==-1){
          fail(Error('请先完成第 '+(first+1)+' 个课程目标的评价。'))
          const field=$('#termQ'+first)
          field.scrollIntoView({block:'center'});field.querySelector('input').focus({preventScroll:true});return
        }
        if(reviewing||index===choices.length-1)review()
        else{index++;show()}
        return
      }
      case 'again':start();return
      case 'send':break
      default:return
    }
    busy=true
    const buttons=area.querySelectorAll('button')
    buttons.forEach(x=>x.disabled=true)
    try{
      const answers=info.courses.map((c,i)=>({course:c.course,choices:skip[i]?null:choices[i]}))
      const n=info.preview?answers.filter(a=>a.choices).length:(await post('term/answer',{ref,code:pass,answers})).courses
      pass='';ref='';choices=[];skip=[]
      if(!info.preview)history.replaceState(null,'',location.pathname)
      area.innerHTML=`<div class="termBody replyDone"><span>✓</span><h2>${info.preview?'已完成试填':'已提交学期评价'}</h2>
       <p>共完成 ${n} 门课程。${info.preview?'本次试填不会进入统计。':'评价已分别计入对应课程，无需再次扫码。'}</p>
       ${info.preview?'<button class="btn primary" data-term="again">重新试填</button>':''}</div>`
      window.scrollTo(0,0)
    }catch(ex){buttons.forEach(x=>x.disabled=false);fail(ex)}finally{busy=false}
  })
  return {enterTerm,termPreview}
})()
