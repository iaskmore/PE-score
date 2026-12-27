"""班级录入，按学期和课程汇总。任课教师各自签批，历史课程保留旧流程。"""
from decimal import Decimal
from io import BytesIO
import json
import re
from zipfile import ZipFile,ZIP_DEFLATED
from fastapi import HTTPException, Request
from pydantic import BaseModel, Field
import database as db
import reports, surveys, likert, exports
import teaching,shared_poll,corrections,faculty_access
from scoring import STEPS,ROLES,compute,dec,dump,require,clean_text,signature,display4

DRAFT=('draft','returned')
COLUMNS={'teacher':'leader','office':'office','dept':'dept'}
STAGES={'submit':('teacher',DRAFT,'office','签名提交'),
        'approve':('office',('office',),'dept','审批通过'),
        'confirm':('dept',('dept',),'archived','确认归档')}
def init(c):
    for sql in [
      """CREATE TABLE IF NOT EXISTS course_runs(
      id INTEGER PRIMARY KEY,term TEXT NOT NULL,code TEXT NOT NULL,leader INTEGER NOT NULL REFERENCES users(id),
      office INTEGER NOT NULL REFERENCES users(id),dept INTEGER NOT NULL REFERENCES users(id),
      state TEXT NOT NULL DEFAULT 'draft',version INTEGER NOT NULL DEFAULT 1,rev INTEGER NOT NULL DEFAULT 0,
      source TEXT,answers TEXT,updated TEXT NOT NULL,frozen TEXT,pdf BLOB,UNIQUE(term,code))""",
      """CREATE TABLE IF NOT EXISTS course_members(task INTEGER PRIMARY KEY REFERENCES tasks(id),
      course INTEGER NOT NULL REFERENCES course_runs(id),grade TEXT NOT NULL DEFAULT '')""",
      "CREATE INDEX IF NOT EXISTS members_course ON course_members(course,task)",
      """CREATE TABLE IF NOT EXISTS course_events(
      id INTEGER PRIMARY KEY,course INTEGER NOT NULL REFERENCES course_runs(id),version INTEGER NOT NULL,
      user_id INTEGER NOT NULL REFERENCES users(id),role TEXT,name TEXT,time TEXT,action TEXT,label TEXT,
      note TEXT,signature TEXT,snapshot TEXT)""",
      "CREATE INDEX IF NOT EXISTS course_history ON course_events(course,id)"]:
        c.execute(sql)
    if 'expected' not in {r[1] for r in c.execute('PRAGMA table_info(course_members)')}:
        c.execute('ALTER TABLE course_members ADD COLUMN expected INTEGER')
    teaching.init(c)
    # 既有已签班级保留原件。未签草稿按同一学期的课程归组，不改旧成绩、问卷和历史事件。
    for row in c.execute("""SELECT id FROM tasks WHERE state IN ('empty','draft','returned')
        AND id NOT IN (SELECT task FROM course_members) AND NOT EXISTS
        (SELECT 1 FROM events e WHERE e.task=tasks.id AND e.signature IS NOT NULL) ORDER BY id""").fetchall():
        enroll(c,row[0])

def person(c,uid,role):
    require(c.execute("""SELECT 1 FROM users u JOIN user_roles a ON a.user_id=u.id
         WHERE u.id=? AND a.role=? AND u.active=1""",(uid,role)).fetchone(),'请指定有效的'+('课程负责人（教师）' if role=='teacher' else ROLES[role]))

def enroll(c,tid,leader=None,grade='',expected=None):
    t=c.execute('SELECT * FROM tasks WHERE id=?',(tid,)).fetchone()
    if t['state']=='survey':return
    a=c.execute('SELECT * FROM course_runs WHERE term=? AND code=?',(t['term'],t['code'])).fetchone()
    if a:
        require(not shared_poll.has(c,a['id']),'全课问卷已开通，请先核对开课配置。')
        require(a['state'] in DRAFT,'本学期该课程已提交或已归档，不能追加教学班')
        require(leader is None or a['leader']==leader,'该课程已有负责人，如需变更请到“课程汇总”中调整。')
        key=a['id']
    else:
        lead=t['teacher'] if leader is None else leader
        person(c,lead,'teacher')
        key=c.execute("""INSERT INTO course_runs(term,code,leader,office,dept,updated)
              VALUES (?,?,?,?,?,?)""",(t['term'],t['code'],lead,t['office'],t['dept'],db.now())).lastrowid
    if not grade and t['uid'].startswith('TEST-') and db.DEMO:grade='2026级'
    c.execute('INSERT INTO course_members(task,course,grade,expected) VALUES(?,?,?,?)',(tid,key,clean_text(grade,'年级',20,True),expected))
    if not a or teaching.enabled(c,key):teaching.enroll(c,key,t['teacher'])
    return key

def member(c,tid):
    q=c.execute("""SELECT a.id,a.state,a.version,u.name leader_name,a.leader,m.grade,m.expected,
      't'||tr.id teaching_id,tr.state teaching_state FROM course_runs a
      JOIN course_members m ON m.course=a.id JOIN users u ON a.leader=u.id JOIN tasks t ON t.id=m.task
      LEFT JOIN teaching_reports tr ON tr.course=a.id AND tr.teacher=t.teacher WHERE m.task=?""",(tid,)).fetchone()
    return dict(q) if q else None

def no_single(c,tid):
    if member(c,tid):raise HTTPException(409,'本班仅录入成绩，请进入对应的汇总报告填写第五部分并签批。')

def active_role(c,user,role=None):
    for r in STEPS if not role else [role]:
        exists=c.execute(f"""SELECT 1 FROM course_runs WHERE {COLUMNS[r]}=? AND state!='archived' LIMIT 1""",(user,)).fetchone()
        require(not exists,'该账号承担未归档课程的签批职责，请先在课程汇总中更换人选。')

def allowed(c,u,row):
    r=u['role']
    if r=='admin':return True
    if teaching.enabled(c,row['id']):return teaching.summary_allowed(row,u)
    if r=='teacher':
        return row['leader']==u['id'] or bool(c.execute('''SELECT 1 FROM course_members m JOIN tasks t ON t.id=m.task
            WHERE m.course=? AND t.teacher=?''',(row['id'],u['id'])).fetchone())
    return row[r]==u['id'] and row['state'] in (('office','dept','archived','returned') if r=='office' else ('dept','archived','returned'))

BASE="""SELECT a.id,a.code,a.term,a.state,a.leader,a.office,a.dept,a.version,a.updated,a.rev,
 l.name leader_name,o.name office_name,d.name dept_name,
 EXISTS(SELECT 1 FROM account_setup p WHERE p.user_id IN (a.office,a.dept) AND p.expires<0) AS vacant,
 (SELECT COUNT(*) FROM course_members WHERE course=a.id) class_count
 FROM course_runs a JOIN users l ON l.id=a.leader JOIN users o ON o.id=a.office JOIN users d ON d.id=a.dept"""
def lookup(c,u,key):
    row=c.execute(BASE+' WHERE a.id=?',(key,)).fetchone()
    if not row or not allowed(c,u,row):raise HTTPException(404,'没有可访问的课程报告')
    return dict(row)
def progress(c,row,u):
    from scoring import CAT
    a=dict(row)
    a.update(title=CAT[a['code']]['short'],is_leader=u['id']==a['leader'] and u['role']=='teacher')
    x=c.execute("""SELECT count(DISTINCT teacher),sum(CASE WHEN data IS NOT NULL THEN 1 ELSE 0 END),
        sum(COALESCE(json_extract(data,'$.count'),0)),
        sum(EXISTS(SELECT 1 FROM report_publications p WHERE p.task=t.id))
        FROM tasks t JOIN course_members m ON t.id=m.task WHERE m.course=?""",(a['id'],)).fetchone()
    share=shared_poll.current(c,a['id'])
    a.update(teachers=x[0],graded=x[1],count=x[2],published=a['class_count'] if share else x[3],
             common=bool(share),received=share['received'] if share else 0)
    if a['state'] not in DRAFT:
        a['overall']=c.execute("SELECT json_extract(frozen,'$.report.automatic.fusion.overall') FROM course_runs WHERE id=?",(a['id'],)).fetchone()[0]
    return a

def participants(c,key,teacher=None):
    return c.execute("""SELECT t.id,t.teacher,EXISTS(SELECT 1 FROM surveys WHERE task=t.id AND (closed IS NULL OR received>0)) AS surveyed
          FROM course_members m JOIN tasks t ON t.id=m.task
          WHERE m.course=? AND (? IS NULL OR t.teacher=?) ORDER BY t.class_name,t.id""",(key,teacher,teacher)).fetchall()

def source(c,a):
    teacher=a['leader'] if a.get('is_teaching') else None
    items=[list(z) for z in c.execute("""SELECT t.id,t.teacher,t.version,t.rule,m.grade,m.expected,
       COALESCE((SELECT max(id) FROM report_publications WHERE task=t.id),0)
       FROM course_members m JOIN tasks t ON t.id=m.task WHERE m.course=? AND (? IS NULL OR t.teacher=?) ORDER BY t.id""",
       (a.get('course_id',a['id']),teacher,teacher))]
    shared=shared_poll.current(c,a.get('course_id',a['id']))
    if shared:items.append([shared['id'],shared['at']])
    return db.digest(dump([a[k] for k in ('term','code','leader','office','dept')]+[items]))

def events(c,key):
    return [dict(row,signature=json.loads(row['signature']) if row['signature'] else None) for row in c.execute(
        'SELECT version,user_id,name,role,action,label,time,note,signature FROM course_events WHERE course=? ORDER BY id',(key,))]

def pooled(c,a,card=None):
    """仅汇总对应课程、学期的完整成员；不向浏览器发送其他班学生明细。"""
    rows=[];issues=[];seen={};all_scores=[];total=0;returned=0;issued=0;ratio=None;latest=''
    r=None;scale=None;grades_complete=True
    teacher=a['leader'] if a.get('is_teaching') else None
    key=a.get('course_id',a['id'])
    shared=shared_poll.current(c,key)
    if shared:
        returned=shared['received']
        issued=shared['capacity']
        ratio=shared['student_percent']
        latest=shared['at']
    for item in participants(c,key,teacher):
        t=db.get_task(c,{'role':'admin','id':0,'roles':[]},item[0])
        title=t['class_name'];p=reports.latest(c,t['id']);d=t['data']
        if r is None:
            r=t['rule'];bins=[[0]*5 for _ in r['goals']]
        error=[]
        if t['rule']!=r:error.append('大纲版本或计算规则不一致，请由管理员统一核定')
        if t['rule'].get('pending'):error.append('课程目标规则待学院核定')
        expected=t['course']['expected']
        if expected and d and d['count']!=expected:error.append(f"应交 {expected} 人，实际 {d['count']} 人，请核对")
        if not d:error.append('待教师上传成绩')
        else:
            total+=d['count']
            for student in d['rows']:
                sid=student['sid']
                if sid in seen:
                    msg=f"与{seen[sid]}有重复学号，请核对两班名单"
                    if msg not in error:error.append(msg)
                seen[sid]=title
            all_scores.extend(d['rows'])
        if error:grades_complete=False
        if c.execute("SELECT 1 FROM surveys WHERE task=? AND kind='goals' AND closed IS NULL",(t['id'],)).fetchone():
            error.append('新一轮自评正在收集')
        if not p:error.append('待管理员发布自评')
        elif shared:
            require(p==shared and len(p['counts'])==len(r['goals']),'全课问卷与课程目标不匹配。')
        elif p.get('scale')!=likert.SCALE or 'student_percent' not in p:error.append('请使用五级自评并发布融合比例')
        else:
            s=surveys.one(c,p['sid'])
            q=json.loads(s['info'])['questions']
            if scale is None:scale=q
            if s['task']!=t['id'] or s['kind']!='goals' or not s['closed'] or q!=scale or len(q)!=len(r['goals']):
                error.append('各班课程目标问卷不一致，请重新核对')
            if ratio is None:ratio=p['student_percent']
            if p['student_percent']!=ratio:error.append('考核与自评比例不一致，请管理员统一后重新发布')
            if d and p['received']>d['count']:error.append('有效问卷数超过成绩人数')
            returned+=p['received'];issued+=p['capacity'];latest=max(latest,p['at'])
            if not error:
                distribution=json.loads(s['sums'])
                require(len(distribution)==len(bins),'自评题数不符')
                for j,counts in enumerate(distribution):
                    require(len(counts)==5 and sum(counts)==p['received'] and sum(n*w for n,w in zip(counts,likert.UNITS))==p['units'][j],'自评人数与已发布汇总不一致')
                    bins[j]=[v+n for v,n in zip(bins[j],counts)]
        if error:issues.append(title+' · '+'，'.join(error))
        avg=d['avg'] if d else {}
        f=reports.combine(avg['goals'],r['goals'],p) if d and not error else None
        rows.append(dict(id=t['id'],uid=t['uid'],version=t['version'],name=title,expected=expected,grade=t['course']['grade'],teacher=t['teacher_name'],teacher_id=item['teacher'],
             locked=t['state'] in ('included','filed'),fixed_teacher=bool(d or t['version'] or item['surveyed']),
             count=d['count'] if d else 0,avg=avg,capacity=0 if shared else p['capacity'] if p else 0,received=0 if shared else p['received'] if p else 0,common=bool(shared),
             survey=p['sid'] if p else None,publication_id=p['id'] if p else None,mix=f,issues=error))
    require(rows,'课程尚无教学班')
    if shared and not teacher and grades_complete and returned>total:
        issues.append('全课有效答卷超过全课成绩人数，请核对。')
    a['common']=bool(shared)
    a['teachers']=len({item['teacher_id'] for item in rows})
    label='所教班级' if teacher else '全课'
    a.update(is_course=True,class_name=f'{label} · {len(rows)} 个班',title=r['short'],teacher_name=a['leader_name'],
             count=total,rule=r,classes=rows,issues=issues,demo=db.DEMO,total=None,data=None)
    src=source(c,a)
    if card is None:card=c.execute('SELECT answers,source FROM course_runs WHERE id=?',(key,)).fetchone()
    rep=dict(template_version=reports.TEMPLATE_VERSION,automatic=None,publication=None,answers=json.loads(card['answers']) if card['answers'] else ['']*3,
        sections=reports.SECTIONS,prompts=['比较各班差异，结合考核和自评分析主要问题。','说明上轮措施和证据。首次开课可注明暂无可比数据。',
        '提出所教班级的改进措施、分班练习和下次复核安排。'],rev=a['rev'],stale=bool(card['answers'] and card['source']!=src),ready=False,frozen=False)
    if card['answers']:rep['updated']=a['updated']
    a['report']=rep
    if grades_complete and (not issues or teacher):
        agg=compute(all_scores,r)
        agg.pop('rows')
        if issues:
            # 成绩已齐时即可核对本人各班的考核结果。自评未齐时不生成认证综合值。
            a['assessment']=agg
            return a
        a['data']=agg;a['total']=agg['avg']['total']
        p=dict(scale=likert.SCALE,at=latest,received=returned,capacity=issued,counts=bins,
             student_percent=ratio,assessment_percent=float(100-dec(ratio)),
             units=[sum(n*w for n,w in zip(v,likert.UNITS)) for v in bins])
        if shared:p=shared
        else:p['values']=[u/(5*returned) for u in p['units']]
        rep.update(publication=p,automatic=reports.automatic(a,p),ready=card['source']==src and all(rep['answers']))
        m=rep['automatic'];a['overall']=m['fusion']['overall']
        for j,obj in enumerate(m['goals']):
            v=[cl['mix']['goals'][j] for cl in rows]
            obj.update(spread=max(v)-min(v))
        index=max(range(len(m['goals'])),key=lambda i:m['goals'][i]['spread'])
        if len(rows)>1:
            m['comparison']=f"{m['goals'][index]['label']}的班间极差为 {display4(m['goals'][index]['spread'])}。"
        else:m['comparison']='本报告仅含一个教学班，按该班全部有效数据评价。'
    return a

def detail(c,u,key):
    a=lookup(c,u,key)
    if teaching.enabled(c,key):return teaching.summary(c,a,u)
    if a['state'] in DRAFT:
        t=pooled(c,a.copy())
    else:
        t=json.loads(c.execute('SELECT frozen FROM course_runs WHERE id=?',(key,)).fetchone()[0])
        t.update(state=a['state'],rev=a['rev'],updated=a['updated'])
    roles=[r for r,k in COLUMNS.items() if a[k]==u['id'] and r in u['roles']]
    ids=[a[k] for k in COLUMNS.values()]
    t['my_roles']=roles
    t['shared_roles']=[r for r,k in COLUMNS.items() if ids.count(a[k])>1]
    t['is_leader']=u['role']=='teacher' and u['id']==a['leader']
    t['events']=events(c,key)
    t['report']['token']=db.digest(dump([a['state'],a['version'],a['rev'],source(c,a)]))
    t['can_write']=t['is_leader'] and a['state'] in DRAFT and not t['issues']
    return t

def check(t,token):
    if token!=t['report']['token']:raise HTTPException(409,'课程、班级数据、问卷或报告已更新，请复制未保存的文字，刷新后再核对。')
def log(c,k,v,u,act,label,note='',ink=None,snap=None):
    c.execute('''INSERT INTO course_events(course,version,user_id,role,name,time,action,label,note,signature,snapshot)
      VALUES(?,?,?,?,?,?,?,?,?,?,?)''',(k,v,u['id'],u['role'],u['name'],db.now(),act,label,note,dump(ink) if ink else None,snap))

class Route(BaseModel):
    teachers:dict[int,int]=Field(default_factory=dict)
    expected:dict[int,int|None]=Field(default_factory=dict)
    grades:dict[int,str]=Field(default_factory=dict)
    leader:int
    office:int
    dept:int
    rev:int
class Reflection(BaseModel):
    token:str
    answers:list[str]=Field(min_length=3,max_length=3)
class Decision(BaseModel):
    action:str
    token:str
    signature:list|None=None
    note:str=''
    proof:str=Field(default='',max_length=80)
    consent:bool=False
class Batch(BaseModel):
    ids:list[int|str]=Field(min_length=1,max_length=100)
    include_grades:bool=False

def fname(a):
    from scoring import CAT
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]','_',f"{CAT[a['code']]['short']}_{a['code']}_{a['term']}_C{a['id']}_V{a['version']}_课程目标达成度总报告.pdf")
def archived(c,a):
    require(a['state']=='archived','系主任签名确认后方可下载')
    pdf=c.execute('SELECT pdf FROM course_runs WHERE id=?',(a['id'],)).fetchone()[0]
    require(pdf,'未找到课程归档文件')
    return pdf

def do_action(c,u,key,x):
    import report_pdf as course_pdf
    a=lookup(c,u,key)
    require(not teaching.enabled(c,key),'全课汇总无需再次签批，请进入任课教师报告。')
    if x.action=='return' and u['role'] in ('office','dept'):
        step=(u['role'],(u['role'],),'returned','退回修改')
    else:step=STAGES.get(x.action)
    if not step or step[0]!=u['role'] or a[COLUMNS[step[0]]]!=u['id']:
        raise HTTPException(403,'只有本课程当前环节的签批人可以操作')
    if a['state'] not in step[1]:raise HTTPException(409,'课程签批进度已变更')
    t=detail(c,u,key);check(t,x.token)
    require(not t['issues'] and t['report']['ready'],'请先核对全部教学班并由课程负责人完整保存第五部分')
    ink=signature(x.signature)
    note=clean_text(x.note,'退回原因' if x.action=='return' else '意见',180,x.action!='return')
    v=t['version']
    done=[]
    for e in t['events']:
        if e['user_id']==u['id'] and e['role']!=u['role'] and e['signature']==ink:
            raise ValueError('兼任不同角色时请分别重新手写签名')
        if e['version']==v and e['action'] in STAGES and e['signature']:done.append(e['role'])
    require(done==list(STEPS[:STEPS.index(u['role'])]),'请按顺序完成各方签名')
    snapshot=None
    if x.action=='submit':
        snap={k:val for k,val in t.items() if k not in ('events','my_roles','can_write','is_leader')}
        snap['report']['frozen']=True
        snapshot=dump(snap)
        c.execute('UPDATE course_runs SET frozen=? WHERE id=?',(snapshot,key))
    else:require(t['report']['frozen'],'缺少签名时的课程快照')
    log(c,key,v,u,x.action,step[3],note,ink,snapshot)
    now=db.now();state=step[2]
    c.execute('UPDATE course_runs SET state=?,rev=rev+1,updated=? WHERE id=?',(state,now,key))
    if state=='returned':
        c.execute('UPDATE course_runs SET frozen=NULL,version=version+1,source=NULL WHERE id=?',(key,))
    cls_state={'returned':'draft','archived':'filed'}.get(state,'included')
    c.execute('UPDATE tasks SET state=?,updated=? WHERE id IN (SELECT task FROM course_members WHERE course=?)',(cls_state,now,key))
    if state=='archived':
        full=detail(c,u,key)
        pdf=course_pdf.render(full)
        c.execute('UPDATE course_runs SET pdf=? WHERE id=?',(pdf,key))
        for row in full['classes']:
            sub=db.get_task(c,{'role':'admin','id':0,'roles':[]},row['id'])
            sub.update(course_ref=f'C{key}-V{v}',shared_roles=full['shared_roles'],
              events=[dict(e,version=sub['version']) for e in full['events'] if e['version']==v and e['action'] in STAGES])
            c.execute('UPDATE tasks SET archive=? WHERE id=?',(exports.pdf(sub),row['id']))
    return {'state':state}

def register(app,download):
    teaching.register(app,download)
    @app.get('/api/course-runs')
    def courses(request:Request):
        with db.connect() as c:
            u=db.current(c,request)
            return [item for row in c.execute(BASE+' ORDER BY a.term DESC,a.id DESC') for item in teaching.listing(c,row,u)]

    @app.get('/api/course-runs/{key}')
    def show(key:int,request:Request):
        with db.connect() as c:return detail(c,db.current(c,request),key)

    @app.post('/api/course-runs/{key}/staff')
    def staff(key:int,request:Request,x:Route):
        with db.connect(True) as c:
            u=db.current(c,request,['admin']);a=lookup(c,u,key)
            if a['state'] not in DRAFT or a['rev']!=x.rev:raise HTTPException(409,'当前版本不允许变更，请刷新')
            if shared_poll.has(c,key):
                for old in c.execute('SELECT task,grade,expected FROM course_members WHERE course=?',(key,)):
                    i=old['task']
                    require(x.grades.get(i,old['grade'])==old['grade'] and x.expected.get(i,old['expected'])==old['expected'],
                            '全课问卷已开通，年级和人数已锁定。')
            for r,k in COLUMNS.items():person(c,getattr(x,k),r)
            changes=teaching.sync_staff(c,a,x)
            for tid,grade in x.grades.items():
                grade=clean_text(grade,'年级',20)
                require(not c.execute("""SELECT 1 FROM course_members m JOIN surveys s ON s.task=m.task
                    JOIN class_sections b ON b.survey=s.id
                    WHERE m.task=? AND m.course=? AND m.grade<>? AND (s.closed IS NULL OR s.received>0)""",
                    (tid,key,grade)).fetchone(),'本班已有学期问卷在收集或已回收，不能变更年级。')
                require(c.execute('UPDATE course_members SET grade=? WHERE task=? AND course=?',
                  (grade,tid,key)).rowcount==1,'教学班不属于当前课程')
            for tid,count in x.expected.items():
                require(count is None or 1<=count<=1500,'应交人数应为 1 至 1500，或留空')
                require(c.execute('UPDATE course_members SET expected=? WHERE task=? AND course=?',
                  (count,tid,key)).rowcount==1,'教学班不属于当前课程')
            lead_changed=a['leader']!=x.leader
            c.execute("""UPDATE course_runs SET leader=?,office=?,dept=?,rev=rev+1,updated=?,
                answers=CASE WHEN ? THEN NULL ELSE answers END,source=NULL WHERE id=?""",
                (x.leader,x.office,x.dept,db.now(),lead_changed,key))
            c.execute('UPDATE tasks SET office=?,dept=? WHERE id IN (SELECT task FROM course_members WHERE course=?)',(x.office,x.dept,key))
            names=[c.execute('SELECT name FROM users WHERE id=?',(i,)).fetchone()[0] for i in (x.leader,x.office,x.dept)]
            log(c,key,a['version'],u,'staff','调整课程分工','、'.join(names+changes))
            return {'ok':True}

    @app.post('/api/course-runs/{key}/analysis')
    def save(key:int,request:Request,x:Reflection):
        with db.connect(True) as c:
            u=db.current(c,request,['teacher']);t=detail(c,u,key)
            if not t['is_leader']:raise HTTPException(403,'仅本课程负责人可填写第五部分')
            check(t,x.token)
            require(t['can_write'],'请先核对全部教学班的成绩、自评和课程状态')
            vals=[clean_text(' '.join(s.splitlines()),label,400,True) for s,label in zip(x.answers,reports.SECTIONS)]
            c.execute('UPDATE course_runs SET answers=?,rev=rev+1,source=?,updated=? WHERE id=?',(dump(vals),source(c,t),db.now(),key))
            return detail(c,u,key)

    @app.post('/api/course-runs/{key}/action')
    def action(key:int,request:Request,x:Decision):
        with db.connect(True) as c:return do_action(c,db.current(c,request,STEPS),key,x)

    @app.get('/api/course-runs/{key}/pdf')
    def get_pdf(key:int,request:Request):
        with db.connect() as c:
            a=lookup(c,db.current(c,request),key)
            return download(archived(c,a),fname(a))

    @app.post('/api/admin/course-archives')
    def batch(request:Request,x:Batch):
        out=BytesIO()
        with db.connect() as c,ZipFile(out,'w',ZIP_DEFLATED) as pack:
            u=db.current(c,request,['admin'])
            for key in dict.fromkeys(x.ids):
                teacher=None
                if isinstance(key,str) and re.fullmatch(r't[1-9][0-9]{0,14}',key):
                    rid=int(key[1:]);t=teaching.details(c,u,rid)
                    teacher=t['leader'];key=t['course_id']
                    pack.writestr(teaching.filename(t),teaching.archived(c,rid))
                else:
                    require(type(key)==int and 0<key<10**16,'无效的报告编号。')
                a=lookup(c,u,key)
                if teacher is None:pack.writestr(fname(a),archived(c,a))
                if x.include_grades and db.DEMO and a['code'] not in faculty_access.SIX:
                    for r in c.execute("""SELECT t.uid,t.class_name,t.archive FROM tasks t JOIN
                         course_members m ON t.id=m.task WHERE m.course=? AND (? IS NULL OR t.teacher=?) ORDER BY t.id""",(key,teacher,teacher)):
                        require(r['archive'],'缺少班级成绩明细')
                        name=re.sub(r'[\\/:*?"<>|\x00-\x1f]','_',r['class_name'])
                        path=f"成绩明细/{a['code']}_C{key}_{name}_{r['uid']}.pdf"
                        if path not in pack.NameToInfo:pack.writestr(path,r['archive'])
        return download(out.getvalue(),'课程总报告_'+db.now()[:10]+'.zip')

