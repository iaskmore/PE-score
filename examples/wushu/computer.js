'use strict'
const key=location.hash.slice(1)||sessionStorage.getItem('thisComputer')
sessionStorage.setItem('thisComputer',key)
history.replaceState(null,'',location.pathname)
const get=id=>document.getElementById(id)
let live=true
const post=async verb=>{
 const r=await fetch('/desk/'+verb,{method:'POST',headers:{'X-Course-App':'1','X-Trial':key},body:'{}'})
 if(!r.ok)throw Error('服务不可用')
 return r.json()
}
async function sync(){
 try{
  const d=await post('info')
  if(!live)return
  get('status').textContent='同网试用　·　'+d.clock+' 自动结束'
  if(!get('qr').src)get('qr').src=d.qr
  document.querySelectorAll('.row').forEach((row,i)=>{
    row.className='row '+(d.active===i?'active':d.active>i?'finished':'')
    row.querySelector('code').textContent=d.pw[i]
    row.querySelector('span').textContent=d.active===i?'待签名':d.active>i?['已提交','已通过',d.pdf?'已归档':'待核验文件'][i]:'待上一步'
    const drawn=row.querySelector('canvas')
    if(d.receipt[i]&&!drawn){
       const c=document.createElement('canvas')
       c.width=600;c.height=200
       row.querySelector('span').before(c)
       const pen=c.getContext('2d')
       pen.lineWidth=4;pen.strokeStyle='#0f3541';pen.lineCap='round'
       for(const path of d.receipt[i].ink){
         pen.beginPath()
         for(const [x,y]of path)pen.lineTo(8+x*584,5+y*190)
         pen.stroke()
       }
    }else if(!d.receipt[i]&&drawn)drawn.remove()
  })
  if(d.pdf){
    get('files').hidden=false
    get('files').querySelectorAll('a').forEach((a,i)=>a.href='/reports/'+d.pdf+'/'+i+'.pdf')
  }
 }catch{if(live)get('status').textContent='服务已断开或试用已结束'}
 if(live)setTimeout(sync,1700)
}
get('stop').onclick=async()=>{
 if(!confirm('确定结束本次手机试用？试用码将失效，已生成的 PDF 会保留在电脑上。'))return
 await post('stop')
 live=false
 document.querySelector('article').textContent='本次试用已结束。'
 get('status').textContent='已结束'
 get('stop').hidden=true
}
sync()
