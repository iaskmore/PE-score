'use strict'
// 图片只在本机读取。保留深色笔画，细化为与手写板一致的矢量折线。
const courseInk=(()=>{
  function enough(ink){
    const pts=ink.flat()
    if(pts.length<8||pts.length>7500||ink.length>90)return false
    const xs=pts.map(p=>p[0]),ys=pts.map(p=>p[1])
    let length=0
    for(const line of ink)for(let i=1;i<line.length;i++)length+=Math.hypot(line[i][0]-line[i-1][0],(line[i][1]-line[i-1][1])/3)
    return Math.max(...xs)-Math.min(...xs)>.05&&Math.max(...ys)-Math.min(...ys)>.06&&length>.16
  }
  function trace(ctx){
    const w=512,h=192,pixels=ctx.getImageData(0,0,w,h).data
    const v=new Uint8Array(w*h),D=[-w,1-w,1,1+w,w,w-1,-1,-1-w]
    let n=0
    for(let i=0;i<v.length;i++){
      const q=i*4
      if(pixels[q]*.299+pixels[q+1]*.587+pixels[q+2]*.114<159){v[i]=1;n++}
    }
    const err=()=>{throw Error('未能提取清晰签名。请裁去杂物，使用白底或透明底、深色字迹的签名图。')}
    if(n<50||n>v.length*.36)err()
    for(let pass=0;pass<60;pass++){
      let changed=false
      for(let phase=0;phase<2;phase++){
        const erase=[]
        for(let p=w+1;p<v.length-w-1;p++)if(v[p]){
          let cnt=0,rise=0,prev=v[p+D[7]]
          for(const d of D){const val=v[p+d];cnt+=val;if(val&&!prev)rise++;prev=val}
          if(cnt<2||cnt>6||rise!==1)continue
          const a=v[p-w],b=v[p+1],c=v[p+w],e=v[p-1]
          if(phase?(a*b*e||a*c*e):(a*b*c||b*c*e))continue
          erase.push(p)
        }
        if(erase.length)changed=true
        for(const p of erase)v[p]=0
      }
      if(!changed)break
    }
    const edge=new Map()
    for(let p=w+1;p<v.length-w-1;p++)if(v[p]){
      const next=new Set()
      for(let j=0;j<8;j++){
        if(!v[p+D[j]])continue
        if(j%2&&(v[p+D[j-1]]||v[p+D[(j+1)%8]]))continue
        next.add(p+D[j])
      }
      edge.set(p,next)
    }
    const segments=[]
    function walk(first){
      let p=first,dir=null,line=[]
      for(;;){
        const next=edge.get(p)
        let best=null,m=-2
        for(let a of next){
          const dx=(a%w)-(p%w),dy=Math.floor(a/w)-Math.floor(p/w)
          const score=dir?(dir[0]*dx+dir[1]*dy)/Math.hypot(dx,dy):0
          if(score>m){best=a;m=score}
        }
        if(best===null)break
        next.delete(best);edge.get(best).delete(p)
        const d=[best%w-p%w,Math.floor(best/w)-Math.floor(p/w)]
        if(!dir||dir[0]!==d[0]||dir[1]!==d[1]||line.length<4)line.push([p%w,Math.floor(p/w)])
        dir=d;p=best
      }
      line.push([p%w,Math.floor(p/w)])
      if(line.length>=4)segments.push(line)
    }
    for(const [p,adj] of edge)if(adj.size===1)walk(p)
    for(const [p,adj] of edge)while(adj.size)walk(p)
    const pts=segments.flat()
    if(pts.length<18||pts.length>7500||segments.length>90||segments.some(z=>z.length>3000))err()
    const x=pts.map(a=>a[0]),y=pts.map(a=>a[1]),left=Math.min(...x),top=Math.min(...y)
    const dx=Math.max(...x)-left,dy=Math.max(...y)-top
    if(dx<18||dy<9)err()
    const scale=Math.min(.91/dx,.84/dy/3)
    const ink=segments.map(line=>line.map(([i,j])=>[.5+(i-left-dx/2)*scale,.5+(j-top-dy/2)*scale*3]))
    if(!enough(ink))err()
    return ink
  }
  async function fromImage(file){
    if(file.size>5*1024*1024||!['image/png','image/jpeg'].includes(file.type))throw Error('请选用不超过 5 MB 的 PNG 或 JPG 图片。')
    const blob=URL.createObjectURL(file),img=new Image()
    try{
      img.src=blob
      await new Promise((ok,no)=>{img.onload=ok;img.onerror=()=>no(Error('图片无法读取，请重新选择。'))})
      const w=img.naturalWidth,h=img.naturalHeight
      if(!w||!h||w*h>20000000)throw Error('请裁剪为仅含签名的小图再上传。')
      const cv=document.createElement('canvas')
      cv.width=512;cv.height=192
      const c=cv.getContext('2d',{willReadFrequently:true}),s=Math.min(502/w,182/h)
      c.fillStyle='white';c.fillRect(0,0,512,192)
      c.drawImage(img,(512-s*w)/2,(192-s*h)/2,w*s,h*s)
      return trace(c)
    }finally{URL.revokeObjectURL(blob)}
  }
  function attach(form,onChange){
    const cv=form.querySelector('#ink'),tip=form.querySelector('#inktip')
    const ctx=cv.getContext('2d'),box=cv.closest('.pad')
    cv.style.touchAction='none'
    const row=document.createElement('div')
    row.className='inkTools'
    row.innerHTML='<button type="button" class="btn" data-pickink>上传签名图片</button><input type="file" accept="image/png,image/jpeg" hidden><small>PNG / JPG，最大 5 MB</small><span role="status" aria-live="polite"></span>'
    box.after(row)
    const input=row.querySelector('input'),status=row.querySelector('span')
    let ink=[],pointer=null,rev=0,photo=false
    function send(){onChange(ink,enough(ink))}
    function clear(){
      rev++;pointer=null;ink=[];photo=false;tip.hidden=false;status.textContent=''
      ctx.clearRect(0,0,cv.width,cv.height);send()
    }
    function draw(line){
      ctx.beginPath();ctx.strokeStyle='#15364a';ctx.lineCap=ctx.lineJoin='round';ctx.lineWidth=7
      line.forEach(([x,y],j)=>j?ctx.lineTo(x*cv.width,y*cv.height):ctx.moveTo(x*cv.width,y*cv.height))
      ctx.stroke()
    }
    form.querySelector('[data-do="clear"],[data-reset-ink]').onclick=ev=>{
      ev.preventDefault();ev.stopPropagation();clear()
    }
    row.querySelector('button').onclick=()=>input.click()
    input.onchange=async()=>{
      const f=input.files[0];input.value=''
      if(!f)return
      clear()
      const job=rev
      status.textContent='正在提取笔迹…'
      try{
        const lines=await fromImage(f)
        if(job!==rev||!form.isConnected)return
        ink=lines;photo=true;tip.hidden=true;ink.forEach(draw)
        status.textContent='请核对上方笔迹。若有缺失，请重签或重新上传。';send()
      }catch(e){if(rev===job)status.textContent=e.message}
    }
    function point(ev){
      const b=cv.getBoundingClientRect()
      return [(ev.clientX-b.left)/b.width,(ev.clientY-b.top)/b.height].map(a=>Math.max(0,Math.min(1,a)))
    }
    cv.onpointerdown=ev=>{
      if(pointer!==null||ev.button!==0)return
      if(photo)clear()
      if(ink.length>=90)return
      ev.preventDefault();rev++;pointer=ev.pointerId;cv.setPointerCapture(pointer)
      status.textContent='';tip.hidden=true
      ink.push([point(ev)])
    }
    cv.onpointermove=ev=>{
      if(ev.pointerId!==pointer)return
      const p=point(ev),line=ink.at(-1)
      if(line.length>=3000)return
      draw([line.at(-1),p]);line.push(p)
    }
    cv.onlostpointercapture=cv.onpointerup=cv.onpointercancel=ev=>{
      if(ev.pointerId===pointer){pointer=null;send()}
    }
    clear()
    return {clear,valid:()=>enough(ink)}
  }
  return {attach,enough}
})()
