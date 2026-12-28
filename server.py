from contextlib import asynccontextmanager
from io import BytesIO
import json
import os
import re
import secrets
import sqlite3
import time
from urllib.parse import quote
from zipfile import ZipFile,ZIP_DEFLATED

from fastapi import FastAPI,Form,UploadFile,Request,HTTPException
from fastapi.responses import Response,JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.exceptions import RequestValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel,Field

import database as db
from access import qr_png
from ipaddress import ip_address,ip_network
WIFI_NET=ip_network(os.environ['PE_WIFI_NET']) if db.WIFI else None
QRCODE=qr_png(db.PUBLIC_URL) if db.PUBLIC_URL else None
from database import connect,current,get_task,record,now
from scoring import HOME,STEPS,CAT,dump,compute,require,clean_text,parse_excel,signature,roster_text
import exports
import reports
import report_pdf
import faculty_access as faculty
import registry
import admin_authority

@asynccontextmanager
async def lifespan(app):
    db.init_db()
    yield
app=FastAPI(lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)
HOSTS=['localhost','127.0.0.1','testserver']
if db.WIFI:HOSTS=[os.environ['PE_WIFI_IP']]
if not db.DEMO and os.getenv('PE_HOST'):HOSTS.append(os.environ['PE_HOST'].lower())
app.add_middleware(TrustedHostMiddleware,allowed_hosts=HOSTS)
def error(msg,status=400):return JSONResponse({'detail':msg},status_code=status)
@app.exception_handler(ValueError)
async def value_handler(_,exc):return error(str(exc))
@app.exception_handler(RequestValidationError)
async def input_handler(_,exc):return error('请检查必填项、参数格式及长度',422)
@app.exception_handler(sqlite3.IntegrityError)
async def conflict_handler(_,exc):return error('该账号或同一学期的课程班级已经存在，请核对',409)
@app.middleware('http')
async def guard(request,call_next):
    if WIFI_NET and (not request.client or ip_address(request.client.host) not in WIFI_NET):
        return error('此入口仅限当前局域网使用',403)
    if request.url.path.startswith('/api/') and request.headers.get('x-session') and request.cookies.get(db.COOKIE):
        if request.headers['x-session']!=db.digest(request.cookies[db.COOKIE])[:24]:
            return error('当前浏览器已切换账号或身份，请刷新后重新操作',401)
    if request.method not in ('GET','HEAD'):
        if db.WIFI and request.url.path in ('/api/password','/api/admin/users'):
            return error('同网试用仅使用预设的四个模拟账号',403)
        if db.WIFI and request.url.path.startswith('/api/admin/users/'):
            return error('同网试用账号的身份和状态已预设',403)
        if request.headers.get('x-course-app')!='1' or request.headers.get('sec-fetch-site') in ('cross-site','same-site'):
            return error('请从本站提交',403)
        size=request.headers.get('content-length','')
        if not size.isdigit() or int(size)>6*1024*1024:return error('文件或表单过大，请分班处理',413)
        if request.url.path not in ('/api/login','/api/teacher/enter','/api/student/whole/submit') and request.cookies.get(db.COOKIE):
            if request.headers.get('x-session')!=db.digest(request.cookies[db.COOKIE])[:24]:
                return error('当前浏览器已切换账号或身份，请刷新后重新操作',401)
    res=await call_next(request)
    res.headers['Cache-Control']='no-store'
    res.headers['X-Content-Type-Options']='nosniff'
    res.headers['Referrer-Policy']='no-referrer'
    res.headers['Content-Security-Policy']="default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    return res

class Login(BaseModel):
    username:str=Field(max_length=48)
    password:str=Field(default='',max_length=128)
class StaffLogin(Login):
    new_password:str|None=Field(default=None,max_length=128)
class TryUser(BaseModel):
    role:str
class Password(BaseModel):
    old:str=Field(max_length=128)
    password:str=Field(min_length=10,max_length=128)
class User(Login):
    name:str
    role:str|None=None
    roles:list[str]|None=None
class RoleChange(BaseModel):
    roles:list[str]
class Active(BaseModel):
    active:bool
class Assignment(BaseModel):
    code:str
    term:str
    class_name:str
    teacher:int
    grade:str=Field(default='',max_length=20)
    expected:int|None=Field(default=None,ge=1,le=1500)
    leader:int|None=None
    office:int|None=None
    dept:int|None=None
    survey_only:bool=False
    revision:int|None=None
    roster:str=Field(default='',max_length=120000)
    reviewed:bool=False
class Action(BaseModel):
    action:str
    version:int
    signature:list|None=None
    note:str=''
    report_token:str=''
class Batch(BaseModel):
    include_grades:bool=False
    ids:list[int]=Field(min_length=1,max_length=100)

@app.get('/api/status')
def status(request:Request):
    session=False
    if request.cookies.get(db.COOKIE):
        try:
            with connect() as c:current(c,request)
            session=True
        except HTTPException:pass
    return {'service':'pe-course','demo':db.DEMO,'font':bool(exports.FONT),'session':session,'wifi':db.WIFI,'entry':db.PUBLIC_URL}

@app.get('/api/qr.png')
def qr():
    if not QRCODE:raise HTTPException(404,'本机地址不能用于手机扫码')
    return Response(QRCODE,media_type='image/png')

@app.post('/api/login')
def login(x:StaffLogin,request:Request):
    key=db.digest(x.username.strip().lower())
    ts=int(time.time());token=secrets.token_urlsafe(32)
    with connect(True) as c:
        c.execute('DELETE FROM failed WHERE at<?',(ts-300,))
        c.execute('DELETE FROM sessions WHERE expires<=?',(ts,))
        if c.execute('SELECT COUNT(*) FROM failed WHERE key=?',(key,)).fetchone()[0]>=8:
            raise HTTPException(429,'尝试过于频繁，请 5 分钟后重试')
        row=c.execute('SELECT * FROM users WHERE username=? AND active=1',(x.username.strip().lower(),)).fetchone()
        if not row or not db.valid(x.password,row['pw']):
            c.execute('INSERT INTO failed VALUES(?,?)',(key,ts))
            return error('账号或密码不正确，或该账号已停用',401)
        roles=db.role_list(c,row['id'])
        privileged=[r for r in roles if r!='teacher']
        if not privileged and faculty.relevant(c,row['id']):
            return error('教师请使用年度码入口。',403)
        if semester.check_first_login(c,row,x.password,x.new_password):
            return JSONResponse({'activate':True})
        c.execute('DELETE FROM failed WHERE key=?',(key,))
        c.execute('DELETE FROM sessions WHERE token=?',(db.digest(request.cookies.get(db.COOKIE,'')),))
        c.execute('INSERT INTO sessions(token,user_id,expires,active_role) VALUES(?,?,?,?)',(db.digest(token),row['id'],ts+8*3600,(privileged or roles)[0] if faculty.relevant(c,row['id']) else row['role']))
    res=JSONResponse({'ok':True})
    res.set_cookie(db.COOKIE,token,httponly=True,samesite='strict',secure=os.getenv('PE_SECURE')=='1',max_age=28800)
    return res
@app.post('/api/try')
def try_user(x:TryUser,request:Request):
    if not db.DEMO or db.WIFI:raise HTTPException(403,'此入口请使用账号和密码登录')
    require(x.role in db.ROLES,'请选择模拟角色')
    token=secrets.token_urlsafe(32)
    with connect(True) as c:
        row=c.execute('SELECT id FROM users JOIN user_roles a ON a.user_id=users.id WHERE username=? AND active=1 AND a.role=?',(x.role,x.role)).fetchone()
        require(row,'该模拟账号已停用')
        require(x.role!='teacher' or not faculty.relevant(c,row[0]),'请用教师年度码登录。')
        c.execute('DELETE FROM sessions WHERE token=? OR expires<=?',(db.digest(request.cookies.get(db.COOKIE,'')),time.time()))
        c.execute('INSERT INTO sessions(token,user_id,expires,active_role) VALUES(?,?,?,?)',(db.digest(token),row['id'],int(time.time())+8*3600,x.role))
    res=JSONResponse({'ok':True})
    res.set_cookie(db.COOKIE,token,httponly=True,samesite='strict',max_age=28800)
    return res
@app.post('/api/role')
def switch_role(request:Request,x:TryUser):
    # 换身份后旧标签页的提交凭据立即失效，其他设备保持各自身份。
    old=db.digest(request.cookies.get(db.COOKIE,''))
    token=secrets.token_urlsafe(32)
    with connect(True) as c:
        u=current(c,request)
        if u.get('by_code') or (x.role=='teacher' and faculty.relevant(c,u['id'])):
            raise HTTPException(403,'请退出后从相应入口重新登录。')
        if x.role not in u['roles']:raise HTTPException(403,'该账号未获此身份授权')
        expires=c.execute('SELECT expires FROM sessions WHERE token=?',(old,)).fetchone()[0]
        c.execute('UPDATE sessions SET token=?,active_role=? WHERE token=?',(db.digest(token),x.role,old))
    res=JSONResponse({'ok':True})
    res.set_cookie(db.COOKIE,token,httponly=True,samesite='strict',secure=os.getenv('PE_SECURE')=='1',
                   max_age=max(0,expires-int(time.time())))
    return res

@app.get('/api/me')
def me(request:Request):
    with connect() as c:
        u=current(c,request)
        if u['role']=='admin':u['superadmin']=admin_authority.is_owner(c,u['id'])
        return {'user':u,'pending':{} if u.get('signed') is False else db.pending(c,u),'session':db.digest(request.cookies[db.COOKIE])[:24],'demo':db.DEMO}
@app.post('/api/logout')
def logout(request:Request):
    with connect(True) as c:c.execute('DELETE FROM sessions WHERE token=?',(db.digest(request.cookies.get(db.COOKIE,'')),))
    res=JSONResponse({'ok':True});res.delete_cookie(db.COOKIE)
    return res
@app.post('/api/password')
def change(request:Request,x:Password):
    with connect(True) as c:
        u=current(c,request)
        require(not u.get('by_code'),'请由管理员换发教师年度码')
        require(db.valid(x.old,c.execute('SELECT pw FROM users WHERE id=?',(u['id'],)).fetchone()[0]),'原密码不正确')
        require(x.old!=x.password and len(x.password.strip())>=10,'请换一个新密码，至少 10 位')
        c.execute('UPDATE users SET pw=? WHERE id=?',(db.HASH.hash(x.password),u['id']))
        c.execute('DELETE FROM sessions WHERE user_id=?',(u['id'],))
    return {'ok':True}
@app.get('/api/tasks')
def tasks(request:Request):
    with connect() as c:return db.tasks(c,current(c,request))
@app.get('/api/tasks/{tid}')
def details(tid:int,request:Request):
    with connect() as c:
        u=current(c,request);t=get_task(c,u,tid)
        return admin_view(u,t)

def admin_view(u,t):
    if (not db.DEMO or t['code'] in faculty.SIX) and u['role']=='admin':
        t['roster']=[]
        if t.get('data'):t['data']={k:v for k,v in t['data'].items() if k in ('avg','count')}
        t['aggregate_only']=True
    return t

def download(raw,name):
    mime={'png':'image/png','xlsx':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet','pdf':'application/pdf','zip':'application/zip'}[name.split('.')[-1]]
    return Response(raw,media_type=mime,headers={'Content-Disposition':"attachment; filename*=UTF-8''"+quote(name,safe='')})

@app.get('/api/admin/report-templates')
def report_templates(request:Request,code:str|None=None):
    """按当前课程库生成未签批样张。无权访问教学班成绩或已签批材料。"""
    import pilot_pdf
    with connect() as c:
        current(c,request,['admin'])
        require(code is None or code in CAT,'未找到课程')
        rules=[registry.current(c,k) for k in ([code] if code else CAT)]
    def name(r):
        label = '待核定' if r.get('pending') else '样张'
        safe = re.sub(r'[\\/:*?"<>|\x00-\x1f]','_',r['short']).strip('. ')
        return f"{safe}_{r['code']}_学院模板{reports.TEMPLATE_VERSION}_{label}.pdf"
    if code:
        return download(pilot_pdf.preview(rules[0]),name(rules[0]))
    out=BytesIO()
    with ZipFile(out,'w',ZIP_DEFLATED) as z:
        for r in rules:
            folder='02 规则待核定' if r.get('pending') else '01 规则完整'
            z.writestr(folder+'/'+name(r),pilot_pdf.preview(r))
    return download(out.getvalue(),f"全院{len(rules)}门课程_报告空白样张_{reports.TEMPLATE_VERSION}.zip")

def filename(t,kind,ext):
    name=f"{t['title']}_{t['class_name']}_{t['uid']}_V{t['version']}_{kind}.{ext}"
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]','_',name).lstrip('.')
@app.get('/api/tasks/{tid}/file/{kind}')
def getfile(tid:int,kind:str,request:Request):
    with connect() as c:
        u=current(c,request)
        t=get_task(c,u,tid)
        if u['role']=='admin' and (not db.DEMO or t['code'] in faculty.SIX):raise HTTPException(403,'学生明细由任课教师管理。')
        require(t['state']!='survey','仅自评的教学班不开放成绩文件')
        if kind=='items':
            if u['role']!='teacher':raise HTTPException(403,'仅任课教师可下载模板')
            require(t['rule'].get('breakdown'),'本课没有分项录入模板')
            return download(exports.template(t,items=True),filename(t,'分项录入模板','xlsx'))
        if kind in ('template','sample'):
            if u['role']!='teacher':raise HTTPException(403,'仅任课教师可下载模板')
            if kind=='sample':require(t['sample'],'此班不提供模拟成绩')
            return download(exports.template(t,db.sample_for(t) if kind=='sample' else registry.carried(c,t)),filename(t,'示例' if kind=='sample' else '录入模板','xlsx'))
        require(t['data'],'尚无成绩可导出')
        if kind=='excel':return download(exports.excel(t),filename(t,'成绩与达成度','xlsx'))
        require(kind in ('pdf','grades') and (t['state']=='archived' or kind=='grades' and t['state']=='filed'),'完成系主任签名确认后才能导出归档表')
        if kind=='pdf' and t['report']:
            row=c.execute('SELECT pdf FROM report_edits WHERE task=? AND version=?',(tid,t['version'])).fetchone()
            require(row and row[0],'未找到已归档的分析报告')
            return download(row[0],filename(t,'课程目标达成度分析报告','pdf'))
        return download(c.execute('SELECT archive FROM tasks WHERE id=?',(tid,)).fetchone()[0],filename(t,'成绩明细' if t['report'] else '签批表','pdf'))

def editable(t,version):
    if version!=t['version'] or t['state'] not in ('empty','draft','returned'):
        raise HTTPException(409,'该版本已变更或已锁定，请刷新后核对')
@app.post('/api/tasks/{tid}/upload')
def upload(request:Request,tid:int,file:UploadFile,version:int=Form(...)):
    with connect() as c:
        user=current(c,request,['teacher']);t=get_task(c,user,tid);editable(t,version)
    require((file.filename or '').lower().endswith('.xlsx'),'请上传 .xlsx 模板')
    raw=file.file.read(5*1024*1024+1)
    teaching={}
    results=compute(parse_excel(raw,t,teaching),t['rule'])
    results['teaching']=teaching
    encoded=dump(results)
    with connect(True) as c:
        u=current(c,request,['teacher'])
        live=get_task(c,u,tid)
        editable(live,version)
        course_books.crosscheck(c,[(live,results)])
        c.execute("UPDATE tasks SET version=?,data=?,state='draft',updated=? WHERE id=?",(version+1,encoded,now(),tid))
        c.execute('INSERT INTO revisions VALUES(?,?,?)',(tid,version+1,encoded))
        record(c,tid,version+1,u,'upload','上传成绩',str(results['count'])+' 人，已自动保存')
        return get_task(c,u,tid)

TRANSITIONS={'submit':('teacher','draft','office','签名提交'),
             'approve':('office','office','dept','审批通过'),
             'confirm':('dept','dept','archived','确认归档')}
@app.post('/api/tasks/{tid}/action')
def action(request:Request,tid:int,x:Action):
    with connect(True) as c:
        return task_action(c,current(c,request,STEPS),tid,x)

def task_action(c,u,tid,x):
    t=get_task(c,u,tid)
    course_runs.no_single(c,tid)
    if x.version!=t['version']:raise HTTPException(409,'版本已过期，请刷新后重新审核')
    if x.action=='return' and u['role'] in ('office','dept'):
        step=(u['role'],u['role'],'returned','退回修改')
    else:step=TRANSITIONS.get(x.action)
    if not step or step[0]!=u['role']:raise HTTPException(403,'无权执行此操作')
    if t['state']!=step[1] or not t['data']:raise HTTPException(409,'当前进度不允许此操作，请刷新后核对')
    note=clean_text(x.note,'退回原因' if x.action=='return' else '意见',180,x.action!='return')
    ink=signature(x.signature)
    if u['role'] in t['shared_roles']:
        previous=c.execute('''SELECT signature FROM events WHERE task=? AND user_id=?
            AND role<>? AND signature IS NOT NULL''',(tid,u['id'],u['role']))
        require(not any(json.loads(row[0])==ink for row in previous),
                '本次笔迹与本人另一身份的签名完全相同，请清空后重新手写签名')
    signed={e['role'] for e in t['events'] if e['version']==x.version and e['signature'] and e['action'] in TRANSITIONS}
    require(all(s in signed for s in STEPS[:STEPS.index(u['role'])]),'上一环节尚未签名')
    reports.lock(c,t,x.action,x.report_token)
    record(c,tid,x.version,u,x.action,step[3],note,ink)
    c.execute('UPDATE tasks SET state=?,updated=? WHERE id=?',(step[2],now(),tid))
    if step[2]=='archived':
        full=get_task(c,u,tid)
        data=exports.pdf(full)
        report=report_pdf.render(full)
        updated=c.execute('UPDATE report_edits SET pdf=? WHERE task=? AND version=? AND frozen IS NOT NULL AND pdf IS NULL',
                          (report,tid,x.version)).rowcount
        require(updated==1,'报告归档失败，请刷新后核对')
        c.execute('UPDATE tasks SET archive=? WHERE id=?',(data,tid))
    return {'state':step[2]}

@app.get('/api/admin/review-sheet')
def review_sheet(request:Request):
    with connect() as c:
        current(c,request,['admin'])
    return download((HOME/'review-form.xlsx').read_bytes(),'体育教育_17门课程复核与修改建议.xlsx')

@app.get('/api/admin/confirmation-sheet')
def confirmation_sheet(request:Request):
    with connect() as c:
        current(c,request,['admin'])
    return download((HOME/'audit-form.xlsx').read_bytes(),'体育教育_14门课程核对与学院确认表.xlsx')

@app.get('/api/admin')
def management(request:Request):
    with connect() as c:
        current(c,request,['admin'])
        return {'users':[dict(r,roles=db.role_list(c,r['id'])) for r in c.execute('SELECT id,username,name,role,active,EXISTS(SELECT 1 FROM account_setup WHERE user_id=users.id AND expires>=0) AS pending_setup,EXISTS(SELECT 1 FROM account_setup WHERE user_id=users.id AND expires<0) AS vacancy FROM users WHERE role!=? ORDER BY id',('admin',))],
                'courses':registry.catalog(c),'report_template':reports.TEMPLATE_VERSION}
@app.post('/api/admin/users')
def create_user(request:Request,x:User):
    with connect(True) as c:
        current(c,request,['admin'])
        require(x.role!='admin' and 'admin' not in (x.roles or []),'请由超级管理员在管理员任命中创建独立账号。')
        teacher_only=(x.roles or [x.role])==['teacher']
        pw=secrets.token_urlsafe(32) if teacher_only and (not db.DEMO or not x.password) else x.password
        return {'id':db.add_user(c,x.username,x.name,x.role,pw,x.roles)}
@app.post('/api/admin/users/{uid}/roles')
def edit_roles(request:Request,uid:int,x:RoleChange):
    with connect(True) as c:
        current(c,request,['admin'])
        db.set_roles(c,uid,x.roles)
        return {'ok':True}
@app.post('/api/admin/users/{uid}')
def switch_user(request:Request,uid:int,x:Active):
    with connect(True) as c:
        u=current(c,request,['admin'])
        if 'admin' in db.role_list(c,uid):raise HTTPException(403,'管理员账号仅能在管理员任命中操作。')
        require(uid!=u['id'],'不能停用当前账号')
        require(c.execute('SELECT 1 FROM users WHERE id=?',(uid,)).fetchone(),'用户不存在')
        if not x.active:
            course_runs.active_role(c,uid)
            require(not c.execute("SELECT 1 FROM tasks WHERE ? IN (teacher,office,dept) AND state NOT IN ('archived','survey','filed')",(uid,)).fetchone(),'该用户还有未结束的教学班，暂不能停用')
        if not x.active:faculty.revoke(c,uid,u['id'])
        c.execute('UPDATE users SET active=? WHERE id=?',(x.active,uid))
        c.execute('DELETE FROM sessions WHERE user_id=?',(uid,))
        return {'ok':True}
@app.post('/api/admin/tasks')
def create_task(request:Request,x:Assignment):
    with connect(True) as c:
        current(c,request,['admin'])
        if not db.DEMO or x.code in faculty.SIX:require(not x.roster.strip(),'名单只由任课教师上传。')
        if not x.survey_only:
            active=registry.current(c,x.code)
            if registry.needs_check(active):require(x.reviewed,'请先阅读本班暂用规则和待核事项')
            prev=c.execute("SELECT office,dept FROM course_runs WHERE term=? AND code=?",(x.term.strip(),x.code)).fetchone()
            if prev:x.office,x.dept=prev
        tid=db.add_task(c,x.code,x.term,x.class_name,[x.teacher,x.office,x.dept],roster_text(x.roster),survey_only=x.survey_only,revision=x.revision)
        if not x.survey_only:course_runs.enroll(c,tid,x.leader,x.grade,x.expected)
        return {'id':tid}
@app.post('/api/admin/batch')
def batch(request:Request,x:Batch):
    out=BytesIO()
    with connect() as c,ZipFile(out,'w',ZIP_DEFLATED) as z:
        current(c,request,['admin'])
        for tid in dict.fromkeys(x.ids):
            target=c.execute('SELECT code FROM tasks WHERE id=?',(tid,)).fetchone()
            if target and (not db.DEMO or target[0] in faculty.SIX):
                raise HTTPException(403,'六课请从课程报告归档下载，无学生明细。')
            row=c.execute("""SELECT uid,json_extract(rule,'$.short') title,class_name,t.version,archive,r.pdf
                FROM tasks t LEFT JOIN report_edits r ON t.id=r.task AND t.version=r.version
                WHERE t.id=? AND state='archived' AND archive IS NOT NULL""",(tid,)).fetchone()
            require(row is not None,'选中的记录包含未归档班级，请刷新后重选')
            if row['pdf']:
                z.writestr(filename(row,'课程目标达成度分析报告','pdf'),row['pdf'])
                if x.include_grades:z.writestr(filename(row,'成绩明细','pdf'),row['archive'])
            else:z.writestr(filename(row,'签批表','pdf'),row['archive'])
    return download(out.getvalue(),'体育教育_课程归档_'+now()[:10]+'.zip')
import surveys
import corrections, shared_poll, faculty_batch
admin_authority.register(app)
faculty.register(app)
faculty_batch.register(app,download)
corrections.register(app,download)
shared_poll.register(app,download)
surveys.register(app,download)
reports.register(app)
registry.register(app)
import course_books,course_runs,semester,course_surveys,cohort
cohort.register(app)
semester.register(app,download)
course_surveys.register(app,download)
course_runs.register(app,download)
course_books.register(app,download)
import mobile_sign
mobile_sign.register(app,task_action)
app.mount('/',StaticFiles(directory=HOME/'web',html=True),name='web')
