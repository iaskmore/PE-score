"""全课共用问卷。只保存课程各题各档累计人数，匿名票据库不存人名、班级、教师或答卷内容。"""
import json,secrets,re,os
from decimal import Decimal
from fastapi import Request,HTTPException
from fastapi.responses import Response,JSONResponse
from pydantic import BaseModel,ConfigDict,Field
from access import qr_png
import database as db
import likert,surveys
from faculty_access import SIX
from scoring import HOME,require,dump

OUTLINE=json.loads((HOME/'poll_goals.json').read_text())
def init(c):
    c.execute("""CREATE TABLE IF NOT EXISTS shared_groups(
      id INTEGER PRIMARY KEY,ref TEXT UNIQUE,term TEXT,grade TEXT,capacity INTEGER,received INTEGER DEFAULT 0,
      status TEXT DEFAULT 'open',creator INTEGER,created TEXT,closed TEXT,revision INTEGER DEFAULT 0)""")
    c.execute("""CREATE TABLE IF NOT EXISTS shared_goals(
      id INTEGER PRIMARY KEY,batch INTEGER REFERENCES shared_groups(id),course INTEGER REFERENCES course_runs(id),
      sheet TEXT,counts TEXT,ratio REAL,published TEXT,actor INTEGER,summary TEXT,UNIQUE(course))""")
    c.execute("""CREATE TABLE IF NOT EXISTS shared_tickets(batch INTEGER REFERENCES shared_groups(id),
      digest TEXT PRIMARY KEY)""")
    if 'direct' not in {r[1] for r in c.execute('PRAGMA table_info(shared_groups)')}:
        c.execute('ALTER TABLE shared_groups ADD COLUMN direct INTEGER NOT NULL DEFAULT 0')
    c.execute("""CREATE TABLE IF NOT EXISTS shared_seen(
        batch INTEGER REFERENCES shared_groups(id) ON DELETE CASCADE,
        marker TEXT NOT NULL,PRIMARY KEY(batch,marker))""")
def has(c,key):
    return c.execute('SELECT 1 FROM shared_goals WHERE course=?',(key,)).fetchone() is not None
def current(c,key):
    r=c.execute('SELECT summary FROM shared_goals WHERE course=?',(key,)).fetchone()
    return json.loads(r[0]) if r and r[0] else None
def latest(c,tid):
    r=c.execute("""SELECT g.summary FROM shared_goals g JOIN course_members m ON m.course=g.course
                  WHERE m.task=? AND g.published IS NOT NULL""",(tid,)).fetchone()
    return json.loads(r[0]) if r else None
def options(c):
    rows=[]
    for a in c.execute("SELECT * FROM course_runs WHERE state='draft' ORDER BY term DESC,id"):
        if (db.DEMO and a['code'] not in SIX) or has(c,a['id']):continue
        cls=c.execute("""SELECT m.grade,m.expected,t.state,t.rule,json_extract(t.data,'$.count') size,
            EXISTS(SELECT 1 FROM surveys s WHERE s.task=t.id AND s.kind='goals' AND (s.closed IS NULL OR s.received>0)) prev
            FROM course_members m JOIN tasks t ON t.id=m.task WHERE m.course=?""",(a['id'],)).fetchall()
        if not cls or any(k['prev'] or k['state'] not in ('empty','draft') for k in cls):continue
        rule=json.loads(cls[0]['rule'])
        if not rule.get('texts') or not all(rule['texts']==json.loads(k['rule'])['texts'] for k in cls):continue
        items=OUTLINE.get(a['code'])
        if not items or [q['detail'] for q in items]!=rule['texts']:items=likert.questions(rule)
        questions=[{k:q[k] for k in ('title','label','topic')} for q in items]
        sizes=[r['expected'] or r['size'] for r in cls]
        grades={r['grade'] for r in cls}
        rows.append(dict(id=a['id'],code=a['code'],term=a['term'],title=db.CAT[a['code']]['short'],
                    grade=next(iter(grades)) if len(grades)==1 else '',capacity=sum(sizes) if all(sizes) else None,
                    classes=len(cls),questions=[q['title'] for q in items],items=questions))
    return rows
def batch(c,k):
    r=c.execute('SELECT * FROM shared_groups WHERE id=?',(k,)).fetchone()
    if not r:raise HTTPException(404,'找不到这轮问卷。')
    return r
def sections(c,k):
    return c.execute('SELECT * FROM shared_goals WHERE batch=? ORDER BY id',(k,)).fetchall()
def entry_url(req,b):
    return (db.PUBLIC_URL or str(req.base_url))+'self.html'+('' if b['direct'] else '#'+b['ref'])
def totals(b,r,at):
    bins=json.loads(r['counts'])
    n=b['received']
    require(n and all(len(x)==5 and sum(x)==n for x in bins),'问卷人数与分布不符。')
    units=[sum(k*w for k,w in zip(x,likert.UNITS)) for x in bins]
    return dict(id=-r['id'],sid='Q'+str(r['id']),scale=likert.SCALE,at=at,scope='course',
         capacity=b['capacity'],received=n,units=units,counts=bins,values=[k/(5*n) for k in units],
         student_percent=r['ratio'],assessment_percent=float(Decimal(100)-Decimal(str(r['ratio']))),
         topics=[q['topic'] for q in json.loads(r['sheet'])['questions']])
def detail(c,b,req):
    courses=[]
    for r in sections(c,b['id']):
        info=json.loads(r['sheet'])
        courses.append(dict(**info,id=r['course'],ratio=r['ratio'],
           summary=json.loads(r['summary']) if r['summary'] else totals(b,r,b['closed']) if b['closed'] and b['received'] else None))
    return dict(id=b['id'],term=b['term'],grade=b['grade'],courses=courses,capacity=b['capacity'],received=b['received'],
                direct=bool(b['direct']),status=b['status'],created=b['created'],closed=b['closed'],url=entry_url(req,b),revision=b['revision'])
def distribute(c,k,n):
    alphabet='ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
    codes=[''.join(secrets.choice(alphabet) for _ in range(14)) for i in range(n)]
    c.executemany("INSERT INTO shared_tickets VALUES(?,?)",[(k,db.digest(s)) for s in codes])
    return codes
class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid')
class New(Strict):
    ids:list[int]=Field(min_length=1,max_length=6)
    capacity:int=Field(ge=1,le=3000)
    ratio:float=Field(default=20,gt=0,lt=100)
    term:str
    grade:str
class Op(Strict):
    revision:int
    received:int
    action:str
    partial:bool=False
class Entry(Strict):
    ref:str=Field(max_length=64)
    ticket:str=Field(max_length=40)
class Answer(Entry):
    answers:dict[str,list[str]]
def check(c,request,x):
    surveys.student_only(c,request)
    ticket=db.digest(re.sub(r'[\s-]','',x.ticket).upper())
    row=c.execute("""SELECT g.* FROM shared_groups g JOIN shared_tickets t ON t.batch=g.id
              WHERE (g.ref=? OR ?='') AND t.digest=? AND g.direct=0 AND g.status='open' AND g.received<g.capacity""",(x.ref,x.ref,ticket)).fetchone()
    require(row,'入口已关闭、匿名码不正确或已使用，请核对。')
    return row,ticket

class Choice(Strict):
    id:int=Field(gt=0)
    capacity:int=Field(ge=1,le=3000)
    grade:str=Field(min_length=1,max_length=50)
class StartDirect(Strict):
    term:str=Field(min_length=1,max_length=80)
    courses:list[Choice]=Field(min_length=1,max_length=100)
    ratio:float=Field(default=20,gt=0,lt=100)
class SubmitDirect(Strict):
    ref:str=Field(min_length=20,max_length=64)
    answers:list[str]=Field(min_length=1,max_length=8)

def open_direct(c,u,x):
    # 一门课一轮，每门独立统计、收卷和发布，课表中的人数上限不能被客户端改大。
    require(u['role']=='admin','仅管理员可开放问卷。')
    require(len({q.id for q in x.courses})==len(x.courses),'课程重复，请刷新。')
    require(round(x.ratio,2)==x.ratio,'自评占比最多两位小数。')
    choices={r['id']:r for r in options(c)}
    created=[]
    for q in x.courses:
        r=choices.get(q.id)
        require(r and r['term']==x.term and r['grade']==q.grade and q.grade.strip(),'课程状态或年级已有变化，请刷新。')
        require(not r['capacity'] or r['capacity']==q.capacity,'请按实际修读人数开放。')
        k=c.execute("""INSERT INTO shared_groups(ref,term,grade,capacity,creator,created,direct)
            VALUES(?,?,?,?,?,?,1)""",(secrets.token_urlsafe(22),x.term,q.grade,q.capacity,u['id'],db.now())).lastrowid
        sheet=dict(title=r['title'],code=r['code'],questions=r['items'])
        c.execute('INSERT INTO shared_goals(batch,course,sheet,counts,ratio) VALUES(?,?,?,?,?)',
          (k,q.id,dump(sheet),dump(likert.empty(len(r['items']))),x.ratio))
        created.append(k)
    return created

def cookie_name():
    return 'pe_anon_'+db.MODE
def marker(req):
    v=req.cookies.get(cookie_name(),'')
    return v if re.fullmatch('[A-Za-z0-9_-]{43}',v) else ''
def receipt(b,token):
    # 按问卷分别摘要。标识不与选项保存到一起，收卷时即删除。
    return db.digest(b['ref']+':'+token)

def register_direct(app,prefix):
    @app.post(prefix+'/direct')
    def open_all(x:StartDirect,request:Request):
        with db.connect(True) as c:
            u=db.current(c,request,['admin'])
            ids=open_direct(c,u,x)
            return dict(created=len(ids),first=detail(c,batch(c,ids[0]),request))
    @app.get('/api/student/whole/courses')
    def directory(request:Request):
        with db.connect() as c:
            surveys.student_only(c,request)
            token=marker(request) or secrets.token_urlsafe(32)
            rows=c.execute("""SELECT g.*,s.sheet FROM shared_groups g JOIN shared_goals s ON s.batch=g.id
                            WHERE g.direct=1 AND g.status='open' ORDER BY g.term DESC,g.grade,s.course""")
            items=[]
            for b in rows:
                seen=bool(c.execute('SELECT 1 FROM shared_seen WHERE batch=? AND marker=?',(b['id'],receipt(b,token))).fetchone())
                if b['received']>=b['capacity'] and not seen:continue
                items.append(dict(**json.loads(b['sheet']),term=b['term'],grade=b['grade'],ref=b['ref'],submitted=seen))
            res=JSONResponse({'courses':items})
            if items and not marker(request):
                res.set_cookie(cookie_name(),token,httponly=True,samesite='strict',secure=os.getenv('PE_SECURE')=='1',
                               max_age=365*86400,path='/api/student/whole')
            return res
    @app.post('/api/student/whole/submit')
    def submit_one(x:SubmitDirect,request:Request):
        with db.connect(True) as c:
            surveys.student_only(c,request)
            token=marker(request)
            require(token,'请允许浏览器存储匿名标记，重新打开问卷。')
            b=c.execute("SELECT * FROM shared_groups WHERE ref=? AND status='open' AND direct=1",(x.ref,)).fetchone()
            if not b:raise HTTPException(409,'本课程问卷已关闭，请返回课程列表。')
            k=b['id']
            saved=c.execute('INSERT OR IGNORE INTO shared_seen(batch,marker) VALUES(?,?)',(k,receipt(b,token)))
            if not saved.rowcount:raise HTTPException(409,'本浏览器已提交过这门课程，请勿重复填写。')
            if b['received']>=b['capacity']:raise HTTPException(409,'本课程已收齐，请返回课程列表。')
            parts=sections(c,k)
            require(len(parts)==1,'问卷配置有误，请联系管理员。')
            r=parts[0]
            counts=json.loads(r['counts'])
            likert.record(counts,x.answers)
            c.execute('UPDATE shared_goals SET counts=? WHERE id=?',(dump(counts),r['id']))
            c.execute('UPDATE shared_groups SET received=received+1 WHERE id=?',(k,))
            return dict(ok=True)

def register(app,download):
    prefix='/api/admin/whole-polls'
    register_direct(app,prefix)
    @app.get(prefix)
    def index(request:Request):
        with db.connect() as c:
            db.current(c,request,['admin'])
            return dict(available=options(c),groups=[detail(c,b,request) for b in c.execute('SELECT * FROM shared_groups ORDER BY id DESC')])
    @app.post(prefix)
    def create(x:New,request:Request):
        with db.connect(True) as c:
            admin=db.current(c,request,['admin'])
            choices={r['id']:r for r in options(c)}
            require(len(set(x.ids))==len(x.ids) and all(i in choices for i in x.ids),'课程已开通或已进入审批，请刷新。')
            require(db.DEMO,'请从全课匿名问卷开放选课入口。')
            selection=[choices[i] for i in x.ids]
            require(x.grade and all((q['term'],q['grade'])==(x.term,x.grade) for q in selection),'只可合并同学期、同年级的课程，请核对配置。')
            require(all(not q['capacity'] or x.capacity==q['capacity'] for q in selection),'请按全课实际人数发放。不同人数的课程请分开发起。')
            require(round(x.ratio,2)==x.ratio,'自评占比最多两位小数。')
            k=c.execute("""INSERT INTO shared_groups(ref,term,grade,capacity,creator,created) VALUES(?,?,?,?,?,?)""",
              (secrets.token_urlsafe(22),x.term,x.grade,x.capacity,admin['id'],db.now())).lastrowid
            for r in selection:
                sheet=dict(title=r['title'],code=r['code'],questions=r['items'])
                c.execute('INSERT INTO shared_goals(batch,course,sheet,counts,ratio) VALUES(?,?,?,?,?)',
                         (k,r['id'],dump(sheet),dump(likert.empty(len(r['questions']))),x.ratio))
            return dict(**detail(c,batch(c,k),request),tickets=distribute(c,k,x.capacity))
    @app.get(prefix+'/{key}/qr')
    def qr(key:int,request:Request):
        with db.connect() as c:
            db.current(c,request,['admin'])
            return Response(qr_png(entry_url(request,batch(c,key))),media_type='image/png')
    @app.post(prefix+'/{key}')
    def process(key:int,x:Op,request:Request):
        with db.connect(True) as c:
            u=db.current(c,request,['admin']);b=batch(c,key)
            if b['revision']!=x.revision or b['received']!=x.received or b['status']=='published':raise HTTPException(409,'问卷人数或状态已更新，请刷新核对。')
            ts=db.now()
            extra={}
            if x.action=='reissue' and b['status']=='open' and not b['direct']:
                require(b['received']==0,'已有答卷，请继续使用原匿名码。')
                c.execute('DELETE FROM shared_tickets WHERE batch=?',(key,))
                extra['tickets']=distribute(c,key,b['capacity'])
            elif x.action=='cancel' and b['received']==0:
                c.execute('DELETE FROM shared_tickets WHERE batch=?',(key,))
                c.execute('DELETE FROM shared_goals WHERE batch=?',(key,))
                c.execute('DELETE FROM shared_groups WHERE id=?',(key,))
                return {'cancelled':True}
            elif x.action=='close' and b['status']=='open':
                require(b['received'] and (b['received']==b['capacity'] or x.partial),'请核对有效答卷数量并确认部分回收。')
                c.execute('DELETE FROM shared_tickets WHERE batch=?',(key,))
                c.execute('DELETE FROM shared_seen WHERE batch=?',(key,))
                c.execute("UPDATE shared_groups SET status='closed',closed=? WHERE id=?",(ts,key))
            elif x.action=='publish' and b['status']=='closed':
                for r in sections(c,key):
                    require(not c.execute("SELECT 1 FROM teaching_reports WHERE course=? AND state NOT IN ('draft','returned')",(r['course'],)).fetchone(),'已签批报告不能覆盖问卷。')
                    result=totals(b,r,ts)
                    c.execute('UPDATE shared_goals SET summary=?,actor=?,published=? WHERE id=?',(dump(result),u['id'],ts,r['id']))
                    c.execute('UPDATE course_runs SET rev=rev+1,updated=? WHERE id=?',(ts,r['course']))
                c.execute("UPDATE shared_groups SET status='published' WHERE id=?",(key,))
            else:raise HTTPException(409,'请先核对进度。')
            c.execute('UPDATE shared_groups SET revision=revision+1 WHERE id=?',(key,))
            return dict(**detail(c,batch(c,key),request),**extra)
    @app.post('/api/student/whole/check')
    def enter(x:Entry,request:Request):
        with db.connect() as c:
            b,_=check(c,request,x)
            return dict(term=b['term'],grade=b['grade'],courses=[json.loads(r['sheet']) for r in sections(c,b['id'])])
    @app.post('/api/student/whole/answer')
    def submit(x:Answer,request:Request):
        with db.connect(True) as c:
            b,ticket=check(c,request,x)
            parts=sections(c,b['id'])
            require({json.loads(r['sheet'])['code'] for r in parts}==x.answers.keys(),'请完成本次全部课程。')
            for r in parts:
                counts=json.loads(r['counts'])
                likert.record(counts,x.answers[json.loads(r['sheet'])['code']])
                c.execute('UPDATE shared_goals SET counts=? WHERE id=?',(dump(counts),r['id']))
            require(c.execute('DELETE FROM shared_tickets WHERE batch=? AND digest=?',(b['id'],ticket)).rowcount==1,'匿名码已使用。')
            c.execute('UPDATE shared_groups SET received=received+1 WHERE id=?',(b['id'],))
            return dict(ok=True,courses=len(parts))
