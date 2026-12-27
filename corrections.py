"""教师提出修改、主任签批和原档留存。次数属于一份教师报告，与班级、登录和版本无关。"""
import json
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED
from fastapi import HTTPException, Request
from pydantic import BaseModel, Field, ConfigDict
import database as db
from faculty_access import SIX
from scoring import clean_text, signature, require, dump

def init(c):
    for sql in (
        """CREATE TABLE IF NOT EXISTS change_requests(
        id INTEGER PRIMARY KEY,report INTEGER,version INTEGER,teacher INTEGER,office INTEGER,
        status TEXT,reason TEXT,created TEXT,decided TEXT,reviewer INTEGER,note TEXT,ink TEXT)""",
        """CREATE UNIQUE INDEX IF NOT EXISTS one_waiting ON change_requests(report) WHERE status='pending'""",
        """CREATE TABLE IF NOT EXISTS past_files(
        id INTEGER PRIMARY KEY,course INTEGER NOT NULL,report INTEGER,version INTEGER,
        task INTEGER,kind TEXT,archived TEXT,pdf BLOB NOT NULL)"""):
        c.execute(sql)

def pending(c,rid):
    return c.execute("SELECT 1 FROM change_requests WHERE report=? AND status='pending'",(rid,)).fetchone()

def state(c,rid,status):
    rows=[dict(r) for r in c.execute("""SELECT id,version,status,reason,created,decided,note
               FROM change_requests WHERE report=? ORDER BY id DESC""",(rid,))]
    # 一旦有过正式归档，修订版本也始终走主任批准。
    archived=status=='archived' or bool(c.execute('SELECT 1 FROM past_files WHERE report=?',(rid,)).fetchone())
    left=0 if archived else 3-sum(r['status']=='self' for r in rows)
    waiting=bool(rows and rows[0]['status']=='pending')
    can_edit=status in ('office','dept','archived') and not waiting
    return dict(after_archive=archived,left=left,waiting=waiting,can_unlock=can_edit and left>0 and status!='archived',
                can_request=can_edit and (not left or status=='archived'),history=rows)

def files(c,course,rid=None):
    return [dict(r) for r in c.execute("""SELECT DISTINCT version,archived FROM past_files
       WHERE course=? AND report IS ? AND task IS NULL ORDER BY version DESC""",(course,rid))]

def preserve(c,t,rid):
    cid=t['course_id']
    def save(kind,row,report=None,tid=None):
        require(row and row['pdf'],'找不到原始归档，未解锁。')
        c.execute('INSERT INTO past_files(course,report,version,task,kind,archived,pdf) VALUES(?,?,?,?,?,?,?)',
                  (cid,report,row['version'],tid,kind,row['updated'],row['pdf']))
    save('teacher',c.execute('SELECT version,updated,pdf FROM teaching_reports WHERE id=?',(rid,)).fetchone(),rid)
    for cl in t['classes']:
        row=c.execute('SELECT ? version,updated,archive pdf FROM tasks WHERE id=?',(t['version'],cl['id'])).fetchone()
        save('class',row,rid,cl['id'])
    whole=c.execute("SELECT version,updated,pdf FROM course_runs WHERE id=? AND state='archived'",(cid,)).fetchone()
    if whole:
        save('course',whole)
        c.execute("UPDATE course_runs SET state='draft',pdf=NULL,frozen=NULL,version=version+1 WHERE id=?",(cid,))

def reopen(c,t,rid,u,label,reason):
    if t['state']=='archived':preserve(c,t,rid)
    ts=db.now()
    n=c.execute("""UPDATE teaching_reports SET state='returned',frozen=NULL,pdf=NULL,source=NULL,version=version+1,
                rev=rev+1,updated=? WHERE id=? AND version=? AND state=?""",(ts,rid,t['version'],t['state'])).rowcount
    require(n==1,'进度已变化，请刷新后重试。')
    c.execute('UPDATE course_runs SET rev=rev+1,updated=? WHERE id=?',(ts,t['course_id']))
    c.execute("""INSERT INTO teaching_history(report,version,user_id,role,name,time,action,label,note)
      VALUES(?,?,?,?,?,?,'reopen',?,?)""",(rid,t['version'],u['id'],u['role'],u['name'],ts,label,reason))
    for cl in t['classes']:
        tid=cl['id']
        changed=c.execute("""UPDATE tasks SET state='draft',archive=NULL,updated=?,version=version+1
            WHERE id=? AND teacher=? AND version=? AND state IN ('included','filed')""",
            (ts,tid,t['leader'],cl['version'])).rowcount
        require(changed==1,'班级数据已变化，未解锁。')
        c.execute('INSERT INTO revisions SELECT id,version,data FROM tasks WHERE id=?',(tid,))
        db.record(c,tid,cl['version']+1,u,'reopen',label,reason)

class Change(BaseModel):
    model_config=ConfigDict(extra='forbid')
    token:str
    mode:str
    reason:str=Field(max_length=180)
class Review(BaseModel):
    model_config=ConfigDict(extra='forbid')
    approve:bool
    signature:list
    note:str=Field(default='',max_length=180)

def register(app,download):
    import teaching,course_runs
    @app.post('/api/course-runs/t{rid:int}/change')
    def request_change(rid:int,x:Change,request:Request):
        with db.connect(True) as c:
            u=db.current(c,request,['teacher']);t=teaching.details(c,u,rid)
            require(t['code'] in SIX and u.get('by_code'),'请使用本人的学年码进入。')
            course_runs.check(t,x.token)
            step=state(c,rid,t['state'])
            if not ((x.mode=='self' and step['can_unlock']) or (x.mode=='request' and step['can_request'])):
                raise HTTPException(409,'当前不可执行该操作，请刷新核对剩余次数与审批状态。')
            reason=clean_text(x.reason,'修改原因',180)
            status='self' if x.mode=='self' else 'pending'
            c.execute("""INSERT INTO change_requests(report,version,teacher,office,status,reason,created)
                VALUES(?,?,?,?,?,?,?)""",(rid,t['version'],u['id'],t['office'],status,reason,db.now()))
            if status=='self':reopen(c,t,rid,u,'教师主动解锁',reason)
            else:c.execute('UPDATE teaching_reports SET rev=rev+1 WHERE id=?',(rid,))
            return {'status':status}
    @app.get('/api/office/changes')
    def waiting(request:Request):
        with db.connect() as c:
            u=db.current(c,request,['office'])
            rows=c.execute("""SELECT x.id,x.version,x.created,x.reason,a.term,a.code,r.state,r.id report,u.name
               FROM change_requests x JOIN teaching_reports r ON r.id=x.report JOIN course_runs a ON a.id=r.course
               JOIN users u ON u.id=r.teacher WHERE x.office=? AND x.status='pending' AND a.office=x.office
               ORDER BY x.id""",(u['id'],))
            return [dict(row,title=db.CAT[row['code']]['short']) for row in rows]
    @app.post('/api/office/changes/{key:int}')
    def handle(key:int,x:Review,request:Request):
        with db.connect(True) as c:
            u=db.current(c,request,['office'])
            return review(c,u,key,x)
    @app.get('/api/past/{ref}/{version}')
    def previous(ref:str,version:int,request:Request):
        with db.connect() as c:
            u=db.current(c,request)
            rid=None
            if ref.startswith('t') and ref[1:].isdecimal() and len(ref)<14:
                rid=int(ref[1:])
                t=teaching.details(c,u,rid);cid=t['course_id']
            else:
                require(ref.isdecimal() and len(ref)<14,'报告编号错误')
                cid=int(ref)
                a=c.execute(course_runs.BASE+' WHERE a.id=?',(cid,)).fetchone()
                if not a or not (u['role']=='admin' or (u['role']=='teacher' and a['leader']==u['id']) or
                         (u['role'] in ('office','dept') and a[u['role']]==u['id'])):raise HTTPException(404)
            data=c.execute("""SELECT kind,pdf,task FROM past_files WHERE course=? AND report IS ?
                AND version=? AND (task IS NULL OR ?)""",(cid,rid,version,u['role']=='teacher')).fetchall()
            if not data:raise HTTPException(404,'未找到历史归档。')
            name=f'历史归档_{ref}_V{version}'
            if len(data)==1:return download(data[0]['pdf'],name+'.pdf')
            b=BytesIO()
            with ZipFile(b,'w',ZIP_DEFLATED) as z:
                for d in data:z.writestr(('班级明细_'+str(d['task']) if d['task'] else '教师报告')+'.pdf',d['pdf'])
            return download(b.getvalue(),name+'.zip')

def review(c,u,key,x):
    import teaching
    r=c.execute("SELECT * FROM change_requests WHERE id=? AND status='pending' AND office=?",(key,u['id'])).fetchone()
    if not r:raise HTTPException(409,'该申请不可操作或已处理。')
    rid=r['report']
    t=teaching.details(c,u,rid)
    require(t['version']==r['version'] and t['state'] in ('office','dept','archived') and t['office']==u['id'],'报告状态已变更。')
    ink=signature(x.signature)
    require(not any(e['signature']==ink and e['role']=='teacher' for e in t['events']),'请重新手写审批签名。')
    note=clean_text(x.note,'驳回理由',180,x.approve)
    status='approved' if x.approve else 'denied'
    c.execute('UPDATE change_requests SET status=?,reviewer=?,decided=?,ink=?,note=? WHERE id=?',
            (status,u['id'],db.now(),dump(ink),note,key))
    if x.approve:reopen(c,t,rid,u,'教研室主任准许一次修改',r['reason'])
    else:c.execute('UPDATE teaching_reports SET rev=rev+1 WHERE id=?',(rid,))
    return dict(status=status)
