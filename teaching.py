"""一个学期同一门课，每个任课账号各有一份分析和签批记录。教学班仍是原始数据单位。"""
import json
import re
from fastapi import HTTPException, Request
import database as db
import course_runs as runs
import exports,corrections,faculty_access,shared_poll
from scoring import CAT, STEPS, clean_text, dump, require, signature


def init(c):
    c.execute("""CREATE TABLE IF NOT EXISTS teaching_reports(
        id INTEGER PRIMARY KEY AUTOINCREMENT,course INTEGER NOT NULL REFERENCES course_runs(id),
        teacher INTEGER NOT NULL REFERENCES users(id),state TEXT NOT NULL DEFAULT 'draft',
        version INTEGER NOT NULL DEFAULT 1,rev INTEGER NOT NULL DEFAULT 0,source TEXT,answers TEXT,
        updated TEXT NOT NULL,frozen TEXT,pdf BLOB,UNIQUE(course,teacher))""")
    c.execute("""CREATE TABLE IF NOT EXISTS teaching_history(
        id INTEGER PRIMARY KEY,report INTEGER NOT NULL REFERENCES teaching_reports(id),
        version INTEGER NOT NULL,user_id INTEGER NOT NULL REFERENCES users(id),role TEXT NOT NULL,
        name TEXT,time TEXT,action TEXT,label TEXT,note TEXT,signature TEXT,snapshot TEXT)""")
    c.execute("CREATE INDEX IF NOT EXISTS teaching_log ON teaching_history(report,id)")
    # 只接管尚未填写且未曾签批的旧课程。签批中、退回中和原归档均沿用原流程。
    c.execute("""INSERT OR IGNORE INTO teaching_reports(course,teacher,updated)
        SELECT DISTINCT a.id,t.teacher,a.updated FROM course_runs a
        JOIN course_members m ON m.course=a.id JOIN tasks t ON t.id=m.task
        WHERE a.state='draft' AND a.answers IS NULL AND a.frozen IS NULL AND a.version=1 AND
        NOT EXISTS (SELECT 1 FROM course_events e WHERE e.course=a.id AND e.signature IS NOT NULL)
        AND NOT EXISTS (SELECT 1 FROM teaching_reports r WHERE r.course=a.id)""")


def enabled(c,key):
    return bool(c.execute('SELECT 1 FROM teaching_reports WHERE course=?',(key,)).fetchone())


def enroll(c,key,teacher):
    r=c.execute('SELECT state FROM teaching_reports WHERE course=? AND teacher=?',(key,teacher)).fetchone()
    require(not r or r['state'] in runs.DRAFT,'该教师已提交或归档，不能往这份报告追加班级。')
    if not r:
        c.execute('INSERT INTO teaching_reports(course,teacher,updated) VALUES(?,?,?)',(key,teacher,db.now()))
    c.execute("UPDATE course_runs SET rev=rev+1,updated=? WHERE id=?",(db.now(),key))


def sync_staff(c,a,x):
    """保存课程配置时同时校验班级归属。不能把已收集的成绩或答卷转到他人名下。"""
    key=a['id']
    if not enabled(c,key):
        require(not x.teachers,'历史课程继续按原签批安排办理。')
        return []
    if (x.office,x.dept,x.leader)!=(a['office'],a['dept'],a['leader']):
        require(not c.execute("SELECT 1 FROM teaching_reports WHERE course=? AND state NOT IN ('draft','returned')",(key,)).fetchone(),
                '已有教师报告在签批或已归档，不能更换本课审批人或负责人。')
    rows={r['id']:r for r in c.execute("""SELECT t.id,t.teacher,t.class_name,t.state,t.version,t.data IS NOT NULL graded,
        m.grade,m.expected,EXISTS(SELECT 1 FROM surveys s WHERE s.task=t.id AND (s.closed IS NULL OR s.received>0)) surveyed
        FROM course_members m JOIN tasks t ON t.id=m.task WHERE m.course=?""",(key,))}
    require(set(x.teachers)|set(x.expected)|set(x.grades) <= rows.keys(),'教学班不属于当前课程。')
    notes=[]
    for tid,r in rows.items():
        teacher=x.teachers.get(tid,r['teacher'])
        if (teacher,x.grades.get(tid,r['grade']),x.expected.get(tid,r['expected']))==(r['teacher'],r['grade'],r['expected']):continue
        require(r['state'] in ('empty','draft','returned'),r['class_name']+' 已进入签批，不能修改。')
        if teacher==r['teacher']:continue
        runs.person(c,teacher,'teacher')
        require(not (r['version'] or r['graded'] or r['surveyed']),r['class_name']+' 已有成绩或问卷，不能直接改派。无答卷时可先结束问卷。')
        enroll(c,key,teacher)
        c.execute('UPDATE tasks SET teacher=?,updated=? WHERE id=?',(teacher,db.now(),tid))
        notes.append(f"{r['class_name']}（账号 {r['teacher']} → {teacher}）")
    if notes:
        for r in c.execute("""SELECT id,answers,version FROM teaching_reports r WHERE course=?
                AND NOT EXISTS (SELECT 1 FROM course_members m JOIN tasks t ON t.id=m.task
                WHERE m.course=r.course AND t.teacher=r.teacher)""",(key,)).fetchall():
            require(not r['answers'] and r['version']==1,'原教师已填写分析，不能移走其全部班级。')
            c.execute('DELETE FROM teaching_reports WHERE id=?',(r['id'],))
    return notes


def pending(c,user,role):
    field='r.teacher' if role=='teacher' else 'a.'+role
    check="""r.state IN ('draft','returned') AND NOT EXISTS (
        SELECT 1 FROM course_members m JOIN tasks t ON t.id=m.task WHERE m.course=r.course AND t.teacher=r.teacher
        AND (t.data IS NULL OR (NOT EXISTS (SELECT 1 FROM report_publications p WHERE p.task=t.id) AND NOT EXISTS (SELECT 1 FROM shared_goals g WHERE g.course=r.course AND g.published IS NOT NULL))))""" if role=='teacher' else "r.state='"+role+"'"
    return c.execute(f"""SELECT count(*) FROM teaching_reports r JOIN course_runs a ON a.id=r.course
                 WHERE {field}=? AND {check}""",(user,)).fetchone()[0]


def visible(a,u,teacher,state):
    role=u['role']
    if role=='admin':return True
    if role=='teacher':return teacher==u['id']
    return a[role]==u['id'] and state in (('office','dept','archived','returned') if role=='office' else ('dept','archived','returned'))


def summary_allowed(a,u):
    if u['role']=='admin':return True
    if u['role']=='teacher':return a['leader']==u['id']
    return a['state']=='archived' and u['id']==a[u['role']]


def head(a,r):
    return dict(id='t'+str(r['id']),is_teaching=True,course_id=a['id'],code=a['code'],term=a['term'],
        title=CAT[a['code']]['short'],leader=r['teacher'],leader_name=r['name'],coordinator=a['leader'],
        coordinator_name=a['leader_name'],office=a['office'],dept=a['dept'],office_name=a['office_name'],
        dept_name=a['dept_name'],version=r['version'],rev=r['rev'],updated=r['updated'],state=r['state'],teachers=1)


def roster(c,a):
    rows=c.execute("""SELECT r.id,r.teacher,r.version,r.rev,r.updated,r.state,u.name,
        json_extract(r.frozen,'$.overall') overall,count(*) class_count,
        sum(t.data IS NOT NULL) graded,sum(coalesce(json_extract(t.data,'$.count'),0)) count,
        sum(p.id IS NOT NULL) published,sum(coalesce(json_extract(p.summary,'$.received'),0)) received,
        group_concat(t.class_name,'、') class_names
        FROM teaching_reports r JOIN users u ON u.id=r.teacher
        JOIN course_members m ON m.course=r.course JOIN tasks t ON t.id=m.task AND t.teacher=r.teacher
        LEFT JOIN report_publications p ON p.id=(SELECT max(id) FROM report_publications WHERE task=t.id)
        WHERE r.course=? GROUP BY r.id ORDER BY min(t.id)""",(a['id'],))
    result=[dict(head(a,r),**{k:r[k] for k in ('overall','class_count','graded','count','published','received','class_names')}) for r in rows]
    common=shared_poll.current(c,a['id'])
    for row in result:
        if common:row.update(published=row['class_count'],received=common['received'],common=True)
    return result


def listing(c,a,u):
    rows=roster(c,a)
    if not rows:
        return [runs.progress(c,a,u)] if runs.allowed(c,u,a) else []
    result=[]
    full=summary_allowed(a,u)
    if u['role']!='admin':
        for r in rows:
            if visible(a,u,r['leader'],r['state']):
                result.append(dict(r,is_leader=u['role']=='teacher',summary_id=a['id'] if full else None))
    if full and (not result or u['role'] in ('office','dept')):
        result.append(dict(runs.progress(c,a,u),is_summary=True,is_leader=False,faculty=rows))
    return result


def details(c,u,rid):
    r=c.execute("""SELECT r.*,u.name FROM teaching_reports r JOIN users u ON u.id=r.teacher
            WHERE r.id=?""",(rid,)).fetchone()
    if not r:raise HTTPException(404,'没有可访问的教师报告')
    a=c.execute(runs.BASE+' WHERE a.id=?',(r['course'],)).fetchone()
    if not visible(a,u,r['teacher'],r['state']):raise HTTPException(404,'没有可访问的教师报告')
    t=head(a,r)
    if t['state'] in runs.DRAFT:
        t=runs.pooled(c,t,card=r)
    else:
        t=json.loads(r['frozen'])
        t.update(state=r['state'],rev=r['rev'],updated=r['updated'])
    if not db.DEMO or a['code'] in faculty_access.SIX:
        t['changes']=corrections.state(c,rid,t['state'])
        t['past']=corrections.files(c,a['id'],rid)
    t['summary_id']=a['id'] if summary_allowed(a,u) else None
    t['is_leader']=u['role']=='teacher' and u['id']==r['teacher']
    t['my_roles']=[k for k,v in runs.COLUMNS.items() if t[v]==u['id'] and k in u['roles']]
    users=[t[v] for v in runs.COLUMNS.values()]
    t['shared_roles']=[k for k,v in runs.COLUMNS.items() if users.count(t[v])>1]
    t['events']=[dict(e,signature=json.loads(e['signature']) if e['signature'] else None) for e in c.execute("""
        SELECT version,user_id,role,name,time,action,label,note,signature FROM teaching_history
        WHERE report=? ORDER BY id""",(rid,))]
    t['can_write']=t['is_leader'] and r['state'] in runs.DRAFT and not t['issues']
    t['report']['token']=db.digest(dump([rid,t['state'],t['version'],t['rev'],runs.source(c,t)]))
    return t


def summary(c,a,u):
    """全课重新合并原始成绩和各档人数。仅提供汇总，不合并教师草稿、笔迹或签批权限。"""
    rows=roster(c,a)
    if a['state']=='archived':
        t=json.loads(c.execute('SELECT frozen FROM course_runs WHERE id=?',(a['id'],)).fetchone()[0])
        t.update(state=a['state'],updated=a['updated'],rev=a['rev'])
    else:
        t=runs.pooled(c,dict(a))
        t['faculty']=[]
        for item in rows:
            sub=details(c,{'id':0,'role':'admin','roles':[]},int(item['id'][1:]))
            auto=sub['report']['automatic']
            item.update(overall=sub.get('overall'),average=sub['total'],minimum=auto['fusion']['minimum'] if auto else None,
                        direct=sub['data']['avg']['overall'] if auto else None,
                        student=auto['fusion']['student_overall'] if auto else None)
            if item['state']=='archived':
                item['comments']=sub['report']['answers']
                item['approvals']=[dict(name=e['name'],role=e['role'],time=e['time']) for e in sub['events']
                    if e['version']==sub['version'] and e['action'] in runs.STAGES and e['signature']]
            t['faculty'].append(item)
        t['report'].update(answers=['']*3,ready=False,stale=False)
    t.update(is_summary=True,is_leader=False,can_write=False,my_roles=[],shared_roles=[],events=runs.events(c,a['id']))
    t['report']['token']=db.digest(dump([a['rev'],runs.source(c,a)]))
    t['past']=corrections.files(c,a['id'])
    t['can_open_faculty']=u['role'] in ('admin','office','dept')
    return t

def archive_course(c,key,now):
    if c.execute("SELECT 1 FROM teaching_reports WHERE course=? AND state!='archived'",(key,)).fetchone():return
    import report_pdf
    a=c.execute(runs.BASE+' WHERE a.id=?',(key,)).fetchone()
    t=summary(c,dict(a),{'id':0,'role':'admin','roles':[]})
    require(not t['issues'],'全课资料不一致，请联系管理员核对。'+'；'.join(t['issues'][:3]))
    t.update(state='archived',updated=now)
    t['report'].update(frozen=True,ready=True)
    document=report_pdf.render(t)
    c.execute("""UPDATE course_runs SET frozen=?,state='archived',pdf=?,rev=rev+1,updated=? WHERE id=?""",
            (dump(t),document,now,key))


def action(c,u,rid,x,request=None,*,verified_mobile=False):
    import report_pdf
    t=details(c,u,rid)
    key=t['course_id']
    step=(u['role'],(u['role'],),'returned','退回修改') if x.action=='return' and u['role'] in ('office','dept') else runs.STAGES.get(x.action)
    if not step or step[0]!=u['role'] or t[runs.COLUMNS[step[0]]]!=u['id']:
        raise HTTPException(403,'仅本份教师报告的当前签批人可操作。')
    if t['state'] not in step[1]:raise HTTPException(409,'签批进度已变更。')
    runs.check(t,x.token)
    require(not t['issues'] and t['report']['ready'],'请先由任课教师完整填写并保存第五部分。')
    if corrections.pending(c,rid):raise HTTPException(409,'存在修改申请，教研室主任处理后才能继续签批。')
    if t.get('changes') and x.action=='return' and not t['changes']['left']:
        raise HTTPException(409,'自主修改次数已用完，请由任课教师先申请修改。')
    if x.action=='submit' and (u.get('by_code') or t['code'] in faculty_access.SIX):
        if verified_mobile:
            require(u.get('by_code') and x.consent and not x.proof,'请本人核对签名。')
            ink=signature(x.signature)
        else:
            ink=faculty_access.authorize_signature(c,request,u,rid,x)
    else:
        require(not x.proof and not x.consent,'本环节须单独手写签名。')
        ink=signature(x.signature)
    note=clean_text(x.note,'退回原因' if x.action=='return' else '意见',180,x.action!='return')
    v=t['version'];done=[]
    for e in t['events']:
        require(not (e['user_id']==u['id'] and e['role']!=u['role'] and e['signature']==ink),'不同身份请分别重新手写签名。')
        if e['version']==v and e['action'] in runs.STAGES and e['signature']:done.append(e['role'])
    require(done==list(STEPS[:STEPS.index(u['role'])]),'请按顺序完成各方签名。')
    snapshot=None
    if x.action=='submit':
        require(not c.execute('SELECT 1 FROM account_setup WHERE user_id IN (?,?) AND expires<0',
                              (t['office'],t['dept'])).fetchone(),'请管理员在课程配置指定两级主任后再提交。')
        for row in c.execute("""SELECT frozen FROM teaching_reports WHERE course=? AND frozen IS NOT NULL""",(key,)):
            other=json.loads(row[0])
            require(other['rule']==t['rule'] and other['report']['publication']['student_percent']==t['report']['publication']['student_percent'],
                    '与同课程已签批报告的大纲或自评比例不一致，请联系管理员核对。')
        frozen={k:value for k,value in t.items() if k not in ('events','my_roles','can_write','is_leader','summary_id','past','changes')}
        frozen['report']['frozen']=True
        snapshot=dump(frozen)
        c.execute('UPDATE teaching_reports SET frozen=? WHERE id=?',(snapshot,rid))
    else:require(t['report']['frozen'],'缺少教师签批快照。')
    now=db.now();state=step[2]
    c.execute("""INSERT INTO teaching_history(report,version,user_id,role,name,time,action,label,note,signature,snapshot)
        VALUES (?,?,?,?,?,?,?,?,?,?,?)""",(rid,v,u['id'],u['role'],u['name'],now,x.action,step[3],note,dump(ink),snapshot))
    c.execute('UPDATE teaching_reports SET state=?,rev=rev+1,updated=? WHERE id=?',(state,now,rid))
    if state=='returned':
        c.execute('UPDATE teaching_reports SET frozen=NULL,version=version+1,source=NULL WHERE id=?',(rid,))
    status={'returned':'draft','archived':'filed'}.get(state,'included')
    changed=c.execute('''UPDATE tasks SET state=?,updated=? WHERE teacher=? AND
                id IN (SELECT task FROM course_members WHERE course=?)''',(status,now,t['leader'],key))
    require(changed.rowcount==len(t['classes']),'教学班分工有变，请刷新后再核对。')
    c.execute('UPDATE course_runs SET rev=rev+1,updated=? WHERE id=?',(now,key))
    if state=='archived':
        full=details(c,u,rid)
        pdf=report_pdf.render(full)
        c.execute('UPDATE teaching_reports SET pdf=? WHERE id=?',(pdf,rid))
        for row in full['classes']:
            sub=db.get_task(c,{'role':'admin','id':0,'roles':[]},row['id'])
            sub.update(course_ref=f'C{key}-T{rid}-V{v}',teaching_ref=True,shared_roles=full['shared_roles'],
                    events=[dict(e,version=sub['version']) for e in full['events'] if e['version']==v and e['action'] in runs.STAGES])
            c.execute('UPDATE tasks SET archive=? WHERE id=?',(exports.pdf(sub),row['id']))
        archive_course(c,key,now)
    return {'state':state}


def filename(t):
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]','_',f"{t['title']}_{t['term']}_{t['leader_name']}_C{t['course_id']}_{t['id'].upper()}_V{t['version']}_任课教师报告.pdf")


def archived(c,rid):
    r=c.execute("SELECT pdf FROM teaching_reports WHERE id=? AND state='archived'",(rid,)).fetchone()
    require(r and r[0],'系主任确认后方可下载任课教师报告。')
    return r[0]


def public(t):
    from faculty_access import SIX
    if not db.DEMO or t['code'] in SIX:
        for item in t['events']:
            item['signed']=bool(item.pop('signature',None))
    return t

def register(app,download):
    # 网址中的 t 前缀与既有的整课数字编号区分。课程归属只从数据库取得。
    path='/api/course-runs/t{rid:int}'
    @app.get(path)
    def show(rid:int,request:Request):
        with db.connect() as c:return public(details(c,db.current(c,request),rid))

    @app.post(path+'/analysis')
    def save(rid:int,request:Request,x:runs.Reflection):
        with db.connect(True) as c:
            u=db.current(c,request,['teacher']);t=details(c,u,rid)
            runs.check(t,x.token)
            require(t['can_write'],'请先核对本人所有教学班的成绩和自评。')
            answers=[clean_text(' '.join(s.splitlines()),label,400,True) for s,label in zip(x.answers,t['report']['sections'])]
            c.execute("""UPDATE teaching_reports SET answers=?,rev=rev+1,source=?,updated=? WHERE id=?""",
                    (dump(answers),runs.source(c,t),db.now(),rid))
            return public(details(c,u,rid))

    @app.post(path+'/action')
    def decide(rid:int,request:Request,x:runs.Decision):
        with db.connect(True) as c:return action(c,db.current(c,request,STEPS),rid,x,request)

    @app.get(path+'/pdf')
    def pdf(rid:int,request:Request):
        with db.connect() as c:
            t=details(c,db.current(c,request),rid)
            return download(archived(c,rid),filename(t))
