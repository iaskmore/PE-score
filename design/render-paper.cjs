// 仅在更新卡片版式时运行。生成没有任何教师资料或网址的公共底纸，生产服务无需浏览器。
const {chromium}=require('playwright')
const fs=require('node:fs')
const path=require('node:path')
const web=path.join(__dirname,'..','web')
async function render(){
  const browser=await chromium.launch({channel:'chrome',headless:true})
  try{
    const page=await browser.newPage({viewport:{width:400,height:463},deviceScaleFactor:3,offline:true})
    const logo=fs.readFileSync(path.join(web,'brand.svg')).toString('base64')
    const html=fs.readFileSync(path.join(__dirname,'card-paper.html'),'utf8')
    await page.setContent(html.replace('id="logo"','id="logo" src="data:image/svg+xml;base64,'+logo+'"'))
    await page.evaluate(()=>document.fonts.ready)
    if((await page.locator('main').boundingBox()).height!==463)throw Error('请复核版式尺寸')
    await page.locator('main').screenshot({path:path.join(web,'card-paper.png'),scale:'device'})
  }finally{await browser.close()}
}
render().catch(e=>{console.error(e);process.exitCode=1})
