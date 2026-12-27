"""同一学期、年级和班级共用一个匿名入口，提交时仅更新各课程的五级计数。"""
from collections import defaultdict
from decimal import Decimal
import json
import os
import re
import secrets
from typing import Literal

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field, StrictInt

import database as db
import likert
import reports
import semester
import surveys
from access import qr_png
from scoring import LIMIT, dec, dump, require


def init(c):
    c.execute("""CREATE TABLE IF NOT EXISTS class_forms(
        id INTEGER PRIMARY KEY, ref TEXT UNIQUE NOT NULL, grouping TEXT NOT NULL,
        term TEXT NOT NULL, grade TEXT NOT NULL, name TEXT NOT NULL,
        capacity INTEGER NOT NULL, mode TEXT NOT NULL, received INTEGER NOT NULL DEFAULT 0,
        created TEXT NOT NULL, owner INTEGER NOT NULL REFERENCES users(id),
        closed TEXT, closer INTEGER REFERENCES users(id))""")
    c.execute('CREATE UNIQUE INDEX IF NOT EXISTS live_form ON class_forms(grouping) WHERE closed IS NULL')
    c.execute("""CREATE TABLE IF NOT EXISTS class_sections(
        batch INTEGER NOT NULL REFERENCES class_forms(id),
        survey INTEGER NOT NULL UNIQUE REFERENCES surveys(id),optional INTEGER NOT NULL,
        PRIMARY KEY(batch,survey))""")
    # 只记录本轮已用的随机关联标记或匿名码，关卷后清除。没有答案、时间戳或学生信息。
    c.execute("""CREATE TABLE IF NOT EXISTS class_passes(
        batch INTEGER NOT NULL REFERENCES class_forms(id), token TEXT NOT NULL, used INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY(batch,token))""")


class Fields(BaseModel):
    model_config=ConfigDict(extra='forbid')

class Selection(Fields):
    task:StrictInt
    optional:bool=False
    percent:float=Field(default=20,strict=True,gt=0,lt=100)

class Open(Fields):
    group:str=Field(max_length=64)
    stamp:str=Field(max_length=64)
    capacity:StrictInt=Field(ge=1,le=LIMIT)
    mode:Literal['scan','ticket']
    courses:list[Selection]=Field(min_length=1,max_length=200)

class Finish(Fields):
    stamp:str=Field(max_length=64)
    publish:bool
    confirm_partial:bool=False

class Entry(Fields):
    ref:str=Field(min_length=10,max_length=48)
    code:str=Field(default='',max_length=32)

class Choices(Fields):
    course:str=Field(min_length=1,max_length=60)
    choices:list[str]|None=Field(max_length=8)

class Submission(Entry):
    answers:list[Choices]=Field(min_length=1,max_length=200)


def group_id(term,grade,name):
    # 同一课程跨年级重名班有时带有系统补上的“2026级 ”前缀。
    g=semester.norm(grade)
    if re.fullmatch(r'\d{4}',g):g+='级'
    label=semester.norm(name)
    if g and label.startswith(g) and len(label)>len(g):label=label[len(g):]
    return db.digest(dump([term,g,label]))


def catalog(c):
    sql="""SELECT t.id,t.term,t.class_name,t.code,t.state,json_extract(t.rule,'$.short') title,
        json_array_length(t.rule,'$.goals') goals,json_extract(t.rule,'$.version') version,
        json_extract(t.rule,'$.pending') pending,m.grade,m.expected,m.course,a.state course_state,
        u.name teacher,json_array_length(t.roster) preset,json_extract(t.data,'$.count') graded,
        EXISTS (SELECT 1 FROM surveys s WHERE s.task=t.id AND s.kind='goals'
            AND (s.closed IS NULL OR s.received>0)) prior
        FROM tasks t JOIN users u ON u.id=t.teacher JOIN course_members m ON m.task=t.id
        JOIN course_runs a ON a.id=m.course ORDER BY t.term DESC,m.grade,t.class_name,t.id"""
    groups={}
    shares=defaultdict(set)
    for q in c.execute("""SELECT m.course,json_extract(p.summary,'$.student_percent') pct
            FROM course_members m JOIN report_publications p ON p.task=m.task
            WHERE p.id=(SELECT max(id) FROM report_publications WHERE task=m.task)"""):
        if q['pct']:shares[q['course']].add(q['pct'])
    for q in c.execute("""SELECT m.course,json_extract(s.info,'$.planned_percent') pct
             FROM course_members m JOIN surveys s ON m.task=s.task WHERE s.kind='goals' AND s.closed IS NULL"""):
        if q['pct']:shares[q['course']].add(q['pct'])
    from faculty_access import SIX
    for t in c.execute(sql):
        if not db.DEMO or t['code'] in SIX:continue
        key=group_id(t['term'],t['grade'],t['class_name'])
        item=groups.setdefault(key,dict(group=key,term=t['term'],grade=t['grade'],name=t['class_name'],courses=[]))
        if len(t['class_name'])<len(item['name']):item['name']=t['class_name']
        reason=None
        if not t['grade']:reason='请先配置年级'
        elif t['course_state'] not in ('draft','returned') or t['state'] not in ('empty','draft','returned'):
            reason='已提交或归档'
        elif t['prior']:reason='已有问卷在收集或已回收'
        pct=shares[t['course']]
        item['courses'].append(dict(task=t['id'],code=t['code'],title=t['title'],teacher=t['teacher'],
             limit=t['preset'] or t['graded'] or t['expected'],goals=t['goals'],version=t['version'],
             pending=bool(t['pending']),percent=next(iter(pct)) if len(pct)==1 else 20,
             reason=reason,class_name=t['class_name']))
    live={r['grouping']:r['id'] for r in c.execute('SELECT id,grouping FROM class_forms WHERE closed IS NULL')}
    for key,item in groups.items():
        item['active']=live.get(key)
        item['stamp']=db.digest(dump(item))
    return groups


def form(c,key):
    f=c.execute('SELECT * FROM class_forms WHERE id=?',(key,)).fetchone()
    if not f:raise HTTPException(404,'未找到本班学期问卷')
    return f


def sections(c,key):
    return c.execute("""SELECT s.*,m.optional FROM surveys s JOIN class_sections m ON s.id=m.survey
             WHERE m.batch=? ORDER BY s.id""",(key,)).fetchall()


def brief(f):
    return {k:f[k] for k in ('id','term','grade','name','capacity','mode','received','created','closed')}


def show(c,f,request):
    a=brief(f)
    a['courses']=[]
    if not f['closed']:
        a['url']=(db.PUBLIC_URL or str(request.base_url))+'student.html#term='+f['ref']
    for s in sections(c,f['id']):
        p=reports.latest(c,s['task'])
        info=json.loads(s['info'])
        published=bool(p and p['sid']==s['id'])
        a['courses'].append(dict(sid=s['id'],title=info['title'],code=info['code'],teacher=info['teacher_name'],
            optional=bool(s['optional']),capacity=s['capacity'],received=s['received'],published=published,
            percent=p.get('student_percent') if published else info['planned_percent'],
            goals=len(info['questions']),previous=bool(p and not published)))
    a['stamp']=db.digest(dump(a))
    return a


def start(c,admin,x):
    plan=catalog(c).get(x.group)
    if not plan or plan['stamp']!=x.stamp:raise HTTPException(409,'开课表或问卷状态已更新，请刷新后核对。')
    require(not plan['active'],'本班已生成学期问卷，请使用原二维码。')
    candidates={r['task']:r for r in plan['courses']}
    checked=set()
    for sel in x.courses:
        row=candidates.get(sel.task)
        require(row and not row['reason'],'课程不属于本学期本班，或已经收集、发布或归档。请重新核对。')
        require(row['code'] not in checked,'同一门课程只能选一个教学班。')
        checked.add(row['code'])
        require(not row['limit'] or sel.optional or x.capacity<=row['limit'],
                row['title']+' 的人数少于全班。若只有部分同学修读，请标记为选修。')
        require(dec(sel.percent)==dec(sel.percent).quantize(Decimal('0.01')),'比例最多保留两位小数。')
    key=c.execute("""INSERT INTO class_forms(ref,grouping,term,grade,name,capacity,mode,created,owner)
        VALUES(?,?,?,?,?,?,?,?,?)""",(secrets.token_urlsafe(24),x.group,plan['term'],plan['grade'],plan['name'],
                                      x.capacity,x.mode,db.now(),admin['id'])).lastrowid
    for sel in x.courses:
        limit=candidates[sel.task]['limit']
        n=min(x.capacity,limit) if limit else x.capacity
        sid=surveys.launch(c,admin,surveys.Launch(task_id=sel.task,kind='goals',count=n),
                           sharing='semester',planned_percent=sel.percent,batch=key)
        c.execute('INSERT INTO class_sections(batch,survey,optional) VALUES(?,?,?)',(key,sid,int(sel.optional)))
    if x.mode=='ticket':
        # 每名学生随机领一张纸条，整学期共用一次，无需在系统维护领用人。
        codes=set()
        while len(codes)<x.capacity:
            codes.add(''.join(secrets.choice(surveys.ALPHABET) for _ in range(10)))
        c.executemany('INSERT INTO class_passes(batch,token) VALUES(?,?)',[(key,k) for k in codes])
    return form(c,key)


def finish(c,u,f,x,request):
    current=show(c,f,request)
    if current['stamp']!=x.stamp:raise HTTPException(409,'回收进度或发布状态已变化，请刷新后核对。')
    require(not f['closed'] or x.publish,'本轮已结束。')
    if not f['closed']:
        require(x.confirm_partial or f['received']==f['capacity'],'尚未收齐，请先确认提前结束。')
        for s in sections(c,f['id']):surveys.close_one(c,u,s['id'],batch=f['id'])
        c.execute('UPDATE class_forms SET closed=?,closer=? WHERE id=?',(db.now(),u['id'],f['id']))
        c.execute('DELETE FROM class_passes WHERE batch=?',(f['id'],))
    if x.publish:
        require(f['received'],'没有有效问卷，请选择只结束收集。')
        for s in sections(c,f['id']):
            if not s['received']:continue
            old=reports.latest(c,s['task'])
            if old and old['sid']==s['id']:continue
            require(not old,'该课程已采用其他轮次。请到单课问卷核对，避免覆盖。')
            info=json.loads(s['info'])
            t=c.execute('SELECT rule FROM tasks WHERE id=?',(s['task'],)).fetchone()
            require(likert.questions(json.loads(t['rule']))==info['questions'],'课程目标已变动，请先核对问卷。')
            reports.publish_one(c,u,s['id'],reports.Publication(student_percent=info['planned_percent']))
    return form(c,f['id'])

def participant(c,request,x):
    surveys.student_only(c,request)
    f=c.execute('SELECT * FROM class_forms WHERE ref=?',(x.ref,)).fetchone()
    require(f and not f['closed'],'问卷已结束或链接无效，请联系学院管理员。')
    token=None
    if f['mode']=='ticket':
        if x.code:
            token=re.sub(r'[\s-]','',x.code).upper()
            require(c.execute('SELECT 1 FROM class_passes WHERE batch=? AND token=? AND used=0',
                              (f['id'],token)).fetchone(),'匿名码不匹配或已经提交。每个码只能使用一次。')
    else:
        require(not x.code,'请从本班二维码重新进入。')
        mark=request.cookies.get(surveys.browser_cookie(f),'')
        if mark:
            require(re.fullmatch('[A-Za-z0-9_-]{32}',mark),'请重新打开二维码。')
            token=db.digest(f['ref']+':'+mark)
            require(not c.execute('SELECT 1 FROM class_passes WHERE batch=? AND token=?',
                                  (f['id'],token)).fetchone(),'本浏览器已提交本轮评价，各门课程无需重复填写。')
    require(f['received']<f['capacity'],'本班已收齐问卷，入口已停止接收。')
    return f,token


def check(c,request,x):
    f,token=participant(c,request,x)
    response={k:f[k] for k in ('term','grade','name','mode')}
    response['demo']=db.DEMO
    if f['mode']=='ticket' and not token:
        return JSONResponse(dict(response,need_code=True))
    data=[]
    for s in sections(c,f['id']):
        info=json.loads(s['info'])
        data.append(dict(course=info['code'],title=info['title'],teacher=info['teacher_name'],
                         questions=info['questions'],optional=bool(s['optional'])))
    out=JSONResponse(dict(response,courses=data,options=likert.OPTIONS))
    if not token:
        out.set_cookie(surveys.browser_cookie(f),secrets.token_urlsafe(24),max_age=190*86400,
                       path='/api/student',httponly=True,samesite='strict',secure=os.getenv('PE_SECURE')=='1')
    return out


def collect(c,request,x):
    f,token=participant(c,request,x)
    require(token,'请先扫描本班二维码并允许浏览器保存匿名提交标记，核验后再提交。')
    items=sections(c,f['id'])
    answers={r.course:r.choices for r in x.answers}
    require(len(items)==len(answers)==len(x.answers),'课程遗漏或重复，请核对本班所有课程。')
    totals=[]
    for s in items:
        info=json.loads(s['info'])
        code=info['code']
        require(code in answers and not s['closed'] and info.get('batch')==f['id'],'课程与当前学期问卷不一致。')
        picks=answers[code]
        if picks is None:
            require(s['optional'],info['title']+' 为全班修读课程，请完成该门课的自评。')
            continue
        require(s['received']<s['capacity'],info['title']+' 已达本班回收上限，请联系管理员核对。')
        counts=json.loads(s['sums'])
        likert.record(counts,picks)
        totals.append((dump(counts),s['id']))
    require(totals,'至少完成一门实际修读课程的评价。')
    # 所有题目均通过后，再一次性核销标记并逐课累加。任何异常整次回滚。
    if f['mode']=='ticket':
        used=c.execute('UPDATE class_passes SET used=1 WHERE batch=? AND token=? AND used=0',(f['id'],token))
        require(used.rowcount==1,'本匿名码已使用。')
    else:
        c.execute('INSERT INTO class_passes(batch,token,used) VALUES(?,?,1)',(f['id'],token))
    for sums,sid in totals:
        cur=c.execute('UPDATE surveys SET received=received+1,sums=? WHERE id=? AND closed IS NULL AND received<capacity',
                      (sums,sid))
        require(cur.rowcount==1,'问卷状态已变化，本次未提交。')
    c.execute('UPDATE class_forms SET received=received+1 WHERE id=?',(f['id'],))
    return {'ok':True,'courses':len(totals)}


def register(app):
    base='/api/admin/class-forms'

    @app.get(base)
    def index(request:Request):
        with db.connect() as c:
            db.current(c,request,['admin'])
            forms=[dict(brief(f),count=f['n'],waiting=f['waiting']) for f in c.execute("""
                SELECT f.*,count(*) n,sum(CASE WHEN s.received>0 AND NOT EXISTS
                   (SELECT 1 FROM report_publications p WHERE p.survey=s.id) THEN 1 ELSE 0 END) waiting
                FROM class_forms f JOIN class_sections m ON f.id=m.batch JOIN surveys s ON m.survey=s.id
                GROUP BY f.id ORDER BY f.closed IS NULL DESC,f.id DESC""")]
            return dict(groups=list(catalog(c).values()),forms=forms)

    @app.post(base)
    def create(request:Request,x:Open):
        with db.connect(True) as c:
            a=db.current(c,request,['admin'])
            return show(c,start(c,a,x),request)

    @app.get(base+'/{key}')
    def details(request:Request,key:int):
        with db.connect() as c:
            db.current(c,request,['admin'])
            return show(c,form(c,key),request)

    @app.get(base+'/{key}/qr')
    def qr(request:Request,key:int):
        with db.connect() as c:
            db.current(c,request,['admin'])
            f=form(c,key)
            require(not f['closed'],'本轮问卷已结束。')
            link=show(c,f,request)['url']
        return Response(qr_png(link),media_type='image/png')

    @app.get(base+'/{key}/tickets')
    def codes(request:Request,key:int):
        with db.connect() as c:
            db.current(c,request,['admin'])
            f=form(c,key)
            require(f['mode']=='ticket' and not f['closed'],'本轮没有可下载的匿名码。')
            # 按固定顺序重复下载，既不新增名额，也不暴露某个码的使用情况。
            lines=[r[0] for r in c.execute('SELECT token FROM class_passes WHERE batch=? ORDER BY rowid',(key,))]
            return {'codes':[v[:5]+'-'+v[5:] for v in lines]}

    @app.post(base+'/{key}/finish')
    def end(request:Request,key:int,x:Finish):
        with db.connect(True) as c:
            u=db.current(c,request,['admin'])
            return show(c,finish(c,u,form(c,key),x,request),request)

    @app.post('/api/student/term/check')
    def entry(request:Request,x:Entry):
        with db.connect() as c:return check(c,request,x)

    @app.post('/api/student/term/answer')
    def submit(request:Request,x:Submission):
        with db.connect(True) as c:return collect(c,request,x)

