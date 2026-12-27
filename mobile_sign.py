"""扫码签批只授权一个动作。二维码、手机凭据均不签发网站登录会话。"""
import base64
import json
import re
import secrets
import time
from types import SimpleNamespace
from cryptography.fernet import Fernet
from fastapi import HTTPException,Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel,ConfigDict,Field,StrictBool
import access
import database as db
import faculty_access as faculty
import course_runs as runs
import teaching
import corrections
from scoring import STEPS,ROLES,require,signature,dump

LIFE=300
LABEL=dict(enroll='首次登记常用签名',submit='签名提交',approve='审批通过',confirm='确认归档',
           allow='同意本次修改',deny='驳回修改申请',**{'return':'退回修改'})
ERROR='本次扫码已失效，请关闭此页，在电脑上重新核对并生成二维码。'

def init(c):
    c.execute("""CREATE TABLE IF NOT EXISTS mobile_signs(
        ticket TEXT PRIMARY KEY,session TEXT UNIQUE NOT NULL REFERENCES sessions(token) ON DELETE CASCADE,
        uid INTEGER NOT NULL,role TEXT NOT NULL,kind TEXT NOT NULL,ref INTEGER NOT NULL,
        action TEXT NOT NULL,version INTEGER NOT NULL,revision TEXT NOT NULL,
        note TEXT NOT NULL,expires INTEGER NOT NULL,proof TEXT,state TEXT NOT NULL,transfer BLOB)""")
    c.execute("""CREATE TRIGGER IF NOT EXISTS mobile_sign_role BEFORE UPDATE OF token,active_role,user_id
        ON sessions BEGIN DELETE FROM mobile_signs WHERE session=OLD.token; END""")
    c.execute('DELETE FROM mobile_signs WHERE expires<=?',(time.time(),))

class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid')
class Start(Strict):
    kind:str=Field(pattern='^(enroll|teaching|course|task|change)$')
    ref:int=Field(ge=0,le=999999999)
    action:str=Field(max_length=12)
    version:int=Field(ge=0,le=999999999)
    revision:str=Field(default='',max_length=200)
    note:str=Field(default='',max_length=180)
class Ticket(Strict):
    ticket:str=Field(pattern='^[A-Za-z0-9_-]{43}=$')
class Verify(Ticket):
    username:str=Field(default='',max_length=48)
    password:str=Field(min_length=1,max_length=128)
class Submit(Ticket):
    proof:str=Field(min_length=32,max_length=80)
    consent:StrictBool
    ink:list
    note:str=Field(default='',max_length=180)

def assert_live(valid):
    if not valid:raise HTTPException(409,ERROR)

def owner(c,request):
    u=db.current(c,request,STEPS)
    return u,db.digest(request.cookies[db.COOKIE])

def find(c,ticket):
    row=c.execute('SELECT * FROM mobile_signs WHERE ticket=? AND expires>?',(db.digest(ticket),time.time())).fetchone()
    assert_live(row)
    return dict(row)

def mobile(c,x,state):
    j=find(c,x.ticket)
    assert_live(j['state']==state)
    u=c.execute("""SELECT u.id,u.username,u.name,u.pw,s.active_role role
       FROM sessions s JOIN users u ON u.id=s.user_id
       JOIN user_roles ur ON ur.user_id=u.id AND ur.role=s.active_role
       WHERE s.token=? AND s.user_id=? AND s.active_role=? AND s.expires>? AND u.active=1""",
       (j['session'],j['uid'],j['role'],time.time())).fetchone()
    assert_live(u)
    u=dict(u,roles=db.role_list(c,j['uid']))
    key=None
    if u['role']=='teacher' and faculty.relevant(c,u['id']):
        key=c.execute("""SELECT k.* FROM staff_keys k JOIN teacher_sessions t ON t.token=?
            WHERE k.uid=? AND k.code_tag IS NOT NULL""",(j['session'],u['id'])).fetchone()
        assert_live(key and key['year']==faculty.school_year() and key['pin'] and key['failures']<faculty.LIMIT
                    and bool(key['ink'])==(j['kind']!='enroll'))
        u.update(by_code=True,signed=bool(key['ink']),roles=['teacher'])
    return j,u,key

def check_context(c,u,j,new=False):
    k,r,a=j['kind'],j['ref'],j['action']
    role=u['role']
    if k=='enroll':
        assert_live(a=='enroll' and r==0 and j['version']==0 and u.get('by_code') and not u['signed'])
        return dict(title='登记本人常用签名',term='首次登录',scope='本人任教的课程',reason='')
    assert_live(not u.get('by_code') or u['signed'])
    reason=''
    if k=='change':
        assert_live(role=='office' and a in ('allow','deny'))
        obj=c.execute("SELECT * FROM change_requests WHERE id=? AND status='pending' AND office=?",(r,u['id'])).fetchone()
        assert_live(obj and obj['version']==j['version'])
        t=teaching.details(c,u,obj['report'])
        assert_live(t['office']==u['id'] and t['state'] in ('office','dept','archived'))
        reason=obj['reason']
        if new:j['revision']=t['report']['token']
    else:
        if k=='task':
            runs.no_single(c,r)
            t=db.get_task(c,u,r)
        elif k=='teaching':
            t=teaching.details(c,u,r)
            if corrections.pending(c,r):raise HTTPException(409,'请先处理待审批的修改申请。')
        else:
            t=runs.detail(c,u,r)
            assert_live(not t.get('is_summary'))
        assert_live(role in t['my_roles'])
        allowed={'teacher':('submit',),'office':('approve','return'),'dept':('confirm','return')}
        assert_live(a in allowed[role] and (t['state'] in runs.DRAFT if role=='teacher' else t['state']==role))
        assert_live(t.get('data') and not t.get('issues') and t.get('report') and t['report'].get('ready'))
    assert_live(t['version']==j['version'] and t['report']['token']==j['revision'])
    auto=t['report'].get('automatic') or {}
    return dict(title=t['title'],term=t['term'],scope=t['class_name'],person=t.get('leader_name') or t.get('teacher_name'),
                count=t.get('count'),overall=(auto.get('fusion') or {}).get('overall'),reason=reason,
                answers=t['report'].get('answers',[]),sections=t['report'].get('sections',[]),
                goals=[dict(name=z['label'],value=v) for z,v in zip(auto.get('goals',[]),(auto.get('fusion') or {}).get('goals',[]))])

def register(app,task_action):
    @app.post('/api/sign/create')
    def create(x:Start,request:Request):
        with db.connect(True) as c:
            u,sid=owner(c,request)
            base=db.PUBLIC_URL
            require(base and (base.startswith('https://') or (db.WIFI and db.DEMO)),
                    '手机扫码需要同网试用入口或校园 HTTPS 网址。当前可直接手写或上传签名。')
            payload=x.model_dump()
            check_context(c,u,payload,True)
            ticket=Fernet.generate_key().decode()
            deadline=int(time.time())+LIFE
            picture=access.qr_png(base+'sign.html#'+ticket)
            c.execute('DELETE FROM mobile_signs WHERE expires<=? OR session=?',(time.time(),sid))
            c.execute("""INSERT INTO mobile_signs(ticket,session,uid,role,kind,ref,action,version,revision,note,expires,state)
                        VALUES(?,?,?,?,?,?,?,?,?,?,?,'open')""",
                      (db.digest(ticket),sid,u['id'],u['role'],x.kind,x.ref,x.action,x.version,
                       payload['revision'],x.note,deadline))
            return dict(ticket=ticket,seconds=LIFE,qr='data:image/png;base64,'+base64.b64encode(picture).decode())

    @app.post('/api/sign/status')
    def status(x:Ticket,request:Request):
        with db.connect() as c:
            u,sid=owner(c,request)
            j=find(c,x.ticket)
            assert_live(j['session']==sid)
            if not j['transfer']:
                return dict(state=j['state'],seconds=max(0,int(j['expires']-time.time())))
        # 仅首次登记需要原设备完成本地绑定。手机不持有电脑的设备密钥。
        with db.connect(True) as c:
            u,sid=owner(c,request)
            j=find(c,x.ticket)
            assert_live(j['session']==sid and j['transfer'])
            # 仅发起会话可读取一次短时加密回执。常规进度接口不返回此回执。
            ink=json.loads(Fernet(x.ticket.encode()).decrypt(j['transfer']))
            if j['state']=='done':
                c.execute('UPDATE mobile_signs SET transfer=NULL WHERE session=?',(sid,))
                return dict(state='done',receipt=ink)
            assert_live(j['kind']=='enroll' and j['state']=='transfer')
            check_context(c,u,j)
            c.execute('UPDATE staff_keys SET ink=?,registered=? WHERE uid=? AND ink IS NULL',
                      (faculty.encrypt_ink(request,ink,u['id']),db.now(),u['id']))
            faculty.audit(c,u['id'],u['id'],u['year'],'本人扫码登记签名')
            c.execute("UPDATE mobile_signs SET transfer=NULL,state='done' WHERE session=?",(sid,))
            return dict(state='done',receipt=ink)

    @app.post('/api/sign/cancel')
    def cancel(x:Ticket,request:Request):
        with db.connect(True) as c:
            _,sid=owner(c,request)
            c.execute("DELETE FROM mobile_signs WHERE session=? AND ticket=? AND state!='done'",(sid,db.digest(x.ticket)))
            return dict(ok=True)

    @app.post('/api/sign/info')
    def info(x:Ticket):
        with db.connect() as c:
            j,u,key=mobile(c,x,'open')
            return dict(role=ROLES[u['role']],by_code=bool(key),demo=db.DEMO,label=LABEL[j['action']])

    @app.post('/api/sign/verify')
    def verify(x:Verify,request:Request):
        with db.connect(True) as c:
            j,u,key=mobile(c,x,'open')
            throttle=faculty.limited(c,request)
            if key:
                if not re.fullmatch('[0-9]{4}',x.password) or not faculty.check(key,x.password):
                    return faculty.reject(c,request,key,throttle)
                c.execute('UPDATE staff_keys SET failures=0 WHERE uid=?',(u['id'],))
            else:
                account=db.digest(u['username'].lower())
                if c.execute('SELECT COUNT(*) FROM failed WHERE key=?',(account,)).fetchone()[0]>=8:
                    raise HTTPException(429,'核验次数过多，请五分钟后再试。')
                if x.username.strip().lower()!=u['username'].lower() or not db.valid(x.password,u['pw']):
                    c.executemany('INSERT INTO failed VALUES(?,?)',[(i,int(time.time())) for i in [throttle,account]])
                    return JSONResponse(dict(detail='请使用发起本次签批的本人账号和密码。'),status_code=403)
            detail=check_context(c,u,j)
            proof=secrets.token_urlsafe(32)
            c.execute("UPDATE mobile_signs SET state='verified',proof=? WHERE ticket=?",(db.digest(proof),j['ticket']))
            return dict(**detail,proof=proof,name=u['name'],version=j['version'],note=j['note'],
                        action=j['action'],label=LABEL[j['action']],role=ROLES[u['role']])

    @app.post('/api/sign/submit')
    def submit(x:Submit):
        require(x.consent,'请核对当前签名并确认本人操作。')
        ink=signature(x.ink)
        with db.connect(True) as c:
            j,u,key=mobile(c,x,'verified')
            assert_live(secrets.compare_digest(db.digest(x.proof),j['proof']))
            check_context(c,u,j)
            a,r,k=j['action'],j['ref'],j['kind']
            staged=Fernet(x.ticket.encode()).encrypt(dump(ink).encode())
            if k=='change':
                corrections.review(c,u,r,corrections.Review(approve=a=='allow',signature=ink,note=x.note))
            elif k=='task':
                task_action(c,u,r,SimpleNamespace(action=a,version=j['version'],report_token=j['revision'],signature=ink,note=x.note))
            elif k!='enroll':
                v=runs.Decision(action=a,token=j['revision'],note=x.note,signature=ink,consent=bool(key and k=='teaching'))
                if k=='teaching':teaching.action(c,u,r,v,verified_mobile=True)
                else:runs.do_action(c,u,r,v)
            state='transfer' if k=='enroll' else 'done'
            c.execute("""UPDATE mobile_signs SET state=?,transfer=?,proof=NULL,note='',expires=? WHERE ticket=?""",
                      (state,staged,int(time.time())+180,j['ticket']))
            return dict(state=state,label=LABEL[a])
