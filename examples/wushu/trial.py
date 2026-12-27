"""本次《武术》手机演练。一个带随机入口的二维码，逐步调用实际签批接口。"""
from prepare import *
from datetime import datetime,timedelta
from ipaddress import ip_address,ip_interface
import base64,threading,time,json,webbrowser,urllib.request
from fastapi import FastAPI,HTTPException,Request
from fastapi.responses import Response,JSONResponse,HTMLResponse,FileResponse
import uvicorn,retention,sqlite3

check='--check' in sys.argv
iface=ip_interface('127.0.0.1/32') if check else local_interface()
host=str(iface.ip)
port=8786 if check else 8767
site=f'http://{host}:{port}/'
run=datetime.now().strftime('%Y%m%d_%H%M%S')
out=BASE/'var'/'wushu-demo'/run
out.mkdir(exist_ok=False,parents=True)
p,path,whole,rid,pw,overall=prepare(site)
kept=out/'trial.sqlite3'
retention.persist_database(kept)
retention.save(kept,rid,out)
actors=[p.a,p.w.office,p.w.dept]
verbs=['submit','approve','confirm']
steps=['draft','office','dept','archived']
labels=['任课教师提交','教研室主任审批','系主任确认','已归档']
entry=secrets.token_urlsafe(22)
desktop=secrets.token_urlsafe(28)
pdfkey=secrets.token_urlsafe(30)
link=site+'#'+entry
desk=site+'computer#'+desktop
picture=qr_png(link)
qrpath=out/'武术扫码签批.png'
qrpath.write_bytes(picture)
end=time.time()+(900 if check else 7200)
end_text=datetime.fromtimestamp(end).strftime('%H:%M')
app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
lock=threading.Lock()
received={}
last={}
archives={}

def stage():
    with db.connect() as c:
        s=c.execute('SELECT state FROM teaching_reports WHERE id=?',(rid,)).fetchone()[0]
    return steps.index(s)

def save_archive():
    try:
        archives.update(retention.save(kept,rid,out))
        return True
    except (OSError,ValueError,sqlite3.Error):
        return False

def fail(reason='请重新扫描电脑上的武术体验码。',code=403):
    return JSONResponse({'detail':reason},status_code=code)

@app.middleware('http')
async def protect(req,call_next):
    if time.time()>=end:return fail('本次试用已结束。',410)
    if not req.client or ip_address(req.client.host) not in iface.network or req.headers.get('host')!=f'{host}:{port}':return fail()
    if req.method=='POST':
        if req.headers.get('x-course-app')!='1' or req.headers.get('origin',site[:-1])!=site[:-1] or req.headers.get('sec-fetch-site') in ('cross-site','same-site'):return fail()
        n=req.headers.get('content-length','')
        if not n.isdigit() or int(n)>600000:return fail('本次提交过大，请重签。',413)
        key=req.headers.get('x-trial','')
        private=req.url.path.startswith('/desk/')
        if private and req.client.host!=host:return fail()
        if not secrets.compare_digest(key.encode(),(desktop if private else entry).encode()):return fail()
    res=await call_next(req)
    res.headers.update({'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer',
        'Content-Security-Policy':"default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"})
    return res

@app.get('/')
def phone():
    html=(WEB/'sign.html').read_text().replace('/sign-mobile.js','/practice.js')
    html=html.replace('<section class="phonePaper">','<div id="stepTitle" style="margin:0 0 13px;color:#065b52;font-size:16px;font-weight:700">武术 · 手机签批体验</div><section class="phonePaper">')
    html=html.replace('二维码限本次操作使用，请勿截图转发。','每步限时 5 分钟，超时可重新扫码继续。')
    return HTMLResponse(html)

@app.get('/computer')
def computer(request:Request):
    if request.client.host!=host:return fail()
    return FileResponse(HERE/'computer.html')

@app.post('/desk/info')
def panel():
    with lock:
        i=stage()
        if i==3:save_archive()
        return dict(active=i,clock=end_text,pw=pw,score=f'{overall:.4f}',qr='data:image/png;base64,'+base64.b64encode(picture).decode(),
                    receipt=[received.get(j) if received.get(j,{}).get('at',0)+30>time.time() else None for j in range(3)],
                    pdf=pdfkey if len(archives)==2 else None)

@app.post('/desk/stop')
def stop():
    threading.Timer(.6,shutdown).start()
    return dict(ended=True)

@app.post('/begin')
def begin():
    # 每次核验都使用原服务按当前状态生成的短期凭证，不在二维码中保存账号或密码。
    with lock:
        i=stage()
        if i==3:
            return dict(i=i,saved=save_archive())
        actor=actors[i]
        doc=ok(actor.get(path))
        body=dict(kind='teaching',ref=rid,revision=doc['report']['token'],version=doc['version'],action=verbs[i])
        hand=actor.post('/api/sign/create',json=body)
        if not hand.is_success:return JSONResponse(hand.json(),hand.status_code)
        ticket=hand.json()['ticket']
        last.clear()
        last['id']=ticket
        return dict(i=i,ticket=ticket)

@app.post('/api/sign/{op}')
def mobile(op:str,payload:dict):
    if op not in ('info','verify','submit'):return fail()
    with lock:
        i=stage()
        if i>2 or not last.get('id') or payload.get('ticket')!=last['id']:return fail('本次签批已更新，请刷新页面继续。',409)
        result=p.anon.post('/api/sign/'+op,json=payload)
        data=result.json()
        if result.is_success and op=='submit':
            report=actors[i].post('/api/sign/status',json={'ticket':last['id']})
            if report.is_success and report.json().get('receipt'):
                received[i]=dict(at=time.time(),ink=report.json()['receipt'])
            last.clear()
            data['saved']=save_archive()
            if stage()==3 and data['saved'] and len(archives)==2:data['pdf']=pdfkey
        return JSONResponse(data,result.status_code)

@app.get('/reports/{secret}/{idx}.pdf')
def pdf(secret:str,idx:int):
    if not secrets.compare_digest(secret.encode(),pdfkey.encode()) or idx not in archives:return fail()
    return Response(archives[idx],media_type='application/pdf',headers={'Content-Disposition':f'inline; filename="Wushu-{idx+1}.pdf"'})

@app.get('/practice.js')
def practice():
    js=(WEB/'sign-mobile.js').read_text()
    js=js.replace("const ticket=location.hash.slice(1),get=", "let ticket; const get=")
    js=js.replace("history.replaceState(null,'',location.pathname)",(HERE/'phone.part').read_text())
    js=js.replace("headers:{'Content-Type'", "headers:{'X-Trial':trial,'Content-Type'")
    js=js.replace("const meta=await send('info')","const meta=await send('info');setup(meta)")
    js=js.replace("check.hidden=false","check.hidden=false;get('how').textContent='请使用电脑上显示的模拟'+(meta.by_code?'学年码。':'密码。账号已填好。')")
    js=js.replace("wait.hidden=false;window.scrollTo(0,0)","complete(result);window.scrollTo(0,0)")
    js=js.replace("  init()\n", "  boot()\n")
    return Response(js,media_type='text/javascript')

@app.get('/{asset}')
def files(asset:str):
    if asset in ('brand.svg','paper.svg','style.css','signature.css','ink.js','goal-27D52941.webp'):return FileResponse(WEB/asset)
    if asset=='computer.js':return FileResponse(HERE/asset)
    return fail('没有这个页面',404)

def shutdown():svc.should_exit=True
def watch():
    while not svc.started and not svc.should_exit:time.sleep(.1)
    if not svc.started:return
    print('试用目录',out,flush=True)
    print('请在这台电脑打开下方本机控制页。请勿分享控制页链接。',flush=True)
    print(desk,flush=True)
    print(f'READY {site} {qrpath} {end_text}',flush=True)
    if not check and '--open' in sys.argv:webbrowser.open(desk)
    while time.time()<end and not svc.should_exit:time.sleep(2)
    shutdown()

if __name__=='__main__':
    svc=uvicorn.Server(uvicorn.Config(app,host=host,port=port,access_log=False,proxy_headers=False,log_level='warning'))
    threading.Thread(target=watch,daemon=True).start()
    try:svc.run()
    finally:
        try:
            save_archive()
            with db.connect(True) as c:
                c.execute('DELETE FROM sessions')
        finally:
            p.doCleanups()
