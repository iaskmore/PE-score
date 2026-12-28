"""单学院部署。业务记录按教学班隔离，流转与归档在同一写事务中完成。"""
import contextlib
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import HTTPException

from scoring import peer_guidance,HOME,ROLES,CAT,STEPS,require,clean_text,dump

if os.environ.get('PE_MODE','formal') not in ('formal','demo'):raise RuntimeError('PE_MODE 只接受 formal 或 demo')
DEMO=os.environ.get('PE_MODE','formal')=='demo'
WIFI=bool(os.getenv('PE_WIFI_IP'))
if WIFI and not DEMO:raise RuntimeError('正式成绩不能用于同网试用')
MODE='wifi' if WIFI else 'demo' if DEMO else 'formal'
from access import public_url
PUBLIC_URL=public_url(DEMO,WIFI)
ROOT=Path(os.environ.get('PE_DATA',str(HOME/'var'))).resolve()
DB=ROOT/(MODE+'.sqlite3')
PASSFILE=(HOME if ROOT==HOME/'var' else ROOT)/('试用账号.txt' if DEMO else '首次管理员.txt')
if WIFI:PASSFILE=HOME/'同网试用账号.txt'
COOKIE='course_'+MODE
HASH=PasswordHasher()
def now():return dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).strftime('%Y-%m-%d %H:%M:%S')
def digest(x):return hashlib.sha256(x.encode()).hexdigest()
def valid(password,encoded):
    try:return HASH.verify(encoded,password)
    except VerificationError:return False

@contextlib.contextmanager
def connect(write=False):
    c=sqlite3.connect(DB,timeout=20)
    c.row_factory=sqlite3.Row
    try:
        c.execute('PRAGMA foreign_keys=ON')
        c.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:c.close()

def validate_roles(roles):
    require(roles and len(roles)<=2 and all(r in ROLES for r in roles),'请选择一个默认身份，最多增加一个兼任身份')
    require(len(set(roles))==len(roles),'兼任身份与默认身份不能相同')
    require('admin' not in roles or len(roles)==1,'管理员使用独立账号，不能兼任教学或签批身份')

def role_list(c,uid):
    return [r[0] for r in c.execute('''SELECT a.role FROM user_roles a JOIN users u ON u.id=a.user_id
        WHERE u.id=? ORDER BY a.role=u.role DESC,a.role''',(uid,))]

def set_roles(c,uid,roles):
    validate_roles(roles)
    before=role_list(c,uid)
    require(before,'找不到该账号')
    require('admin' not in before and 'admin' not in roles,'管理员账号单独设置，不能与教学身份互换')
    # 原来只有年度码的教师首次兼任审批人时，由管理员独立签发管理口令。
    if before==['teacher'] and any(r in ('office','dept') for r in roles):
        import faculty_access
        if faculty_access.relevant(c,uid):
            c.execute("UPDATE users SET pw=? WHERE id=?",(HASH.hash(secrets.token_urlsafe(32)),uid))
            c.execute('INSERT OR REPLACE INTO account_setup VALUES(?,0)',(uid,))
    if 'teacher' in before and 'teacher' not in roles:
        import faculty_access
        faculty_access.revoke(c,uid,None)
    for role in STEPS:
        if role not in before or role in roles:continue
        import course_runs
        course_runs.active_role(c,uid,role)
        task=c.execute(f"SELECT class_name FROM tasks WHERE {role}=? AND state NOT IN ('archived','survey','filed') LIMIT 1",(uid,)).fetchone()
        if task:raise ValueError(f'该账号仍在「{task[0]}」担任{ROLES[role]}，归档前请保留此身份')
        c.execute('DELETE FROM sessions WHERE user_id=? AND active_role=?',(uid,role))
        c.execute('DELETE FROM user_roles WHERE user_id=? AND role=?',(uid,role))
    c.execute('UPDATE users SET role=? WHERE id=?',(roles[0],uid))
    c.executemany('INSERT OR IGNORE INTO user_roles(user_id,role) VALUES(?,?)',[(uid,r) for r in roles])

def add_user(c,username,name,role,pw,roles=None):
    roles=[role] if roles is None else roles
    validate_roles(roles)
    require(role is None or roles[0]==role,'请核对默认身份')
    role=roles[0]
    username=username.strip().lower()
    require(re.fullmatch(r'[a-z0-9_.-]{3,40}',username),'账号用 3 至 40 位字母、数字、点、短横线或下划线')
    require(10<=len(pw)<=128 and len(pw.strip())>=10,'密码长度需为 10 至 128 位')
    uid=c.execute('INSERT INTO users(username,name,role,pw) VALUES(?,?,?,?)',
                     (username,clean_text(name,'姓名',24),role,HASH.hash(pw))).lastrowid
    c.executemany('INSERT INTO user_roles(user_id,role) VALUES(?,?)',[(uid,r) for r in roles])
    return uid

def add_task(c,code,term,cls,staff,roster,uid=None,*,survey_only=False,revision=None):
    rule=CAT.get(code)
    if survey_only:
        require(rule and not rule['available'] and rule['texts'],'请选择权重待核的自评课程')
        require(len(staff)==3 and staff[1:]==[None,None],'自评班仅需指定任课教师')
        require(c.execute("""SELECT 1 FROM users u JOIN user_roles a ON u.id=a.user_id
                    WHERE u.id=? AND a.role='teacher' AND u.active=1""",(staff[0],)).fetchone(),'请指定有效的任课教师')
        return c.execute("""INSERT INTO tasks(uid,term,class_name,code,rule,teacher,roster,updated,state)
               VALUES (?,?,?,?,?,?,?,?,'survey')""",(uid or secrets.token_hex(8),clean_text(term,'学期',40),
               clean_text(cls,'班级',42),code,dump(rule),staff[0],dump(roster),now())).lastrowid
    import registry
    rule=registry.current(c,code)
    if revision is not None and revision!=rule.get('revision',0):raise HTTPException(409,'核定内容已更新，请刷新后核对')
    require(rule['available'],'缺少课程计算规则')
    require(len(staff)==len(STEPS),'请指定三个环节的负责人')
    for role,user in zip(STEPS,staff):
        require(c.execute('SELECT 1 FROM users u JOIN user_roles a ON u.id=a.user_id WHERE u.id=? AND a.role=? AND u.active=1',(user,role)).fetchone(),f'请指定有效的{ROLES[role]}')
    return c.execute('''INSERT INTO tasks(uid,term,class_name,code,rule,teacher,office,dept,roster,updated)
        VALUES (?,?,?,?,?,?,?,?,?,?)''',(uid or secrets.token_hex(8),clean_text(term,'学期',40),clean_text(cls,'班级',42),
        code,dump(rule),*staff,dump(roster),now())).lastrowid

DEMO_CODES=['27EX2120','27D53141']
def examples(code):
    values={
        DEMO_CODES[0]:[[90,80,70],[98,92,88],[84,74,62],[92,88,76],[88,72,64],[88,74,60]],
        DEMO_CODES[1]:[[90,80,85,75],[98,92,93,88],[84,74,81,71],[92,88,97,82],[88,72,73,68],[88,74,81,66]]
    }
    return [dict(sid=f'202600{i:02}',name=f'示例学生{j}',values=v)
        for i,(j,v) in enumerate(zip('甲乙丙丁戊己',values[code]),1)]

def sample_for(t):
    if t['code'] in DEMO_CODES:return examples(t['code'])
    return [dict(sid=f'202600{i:02}',name='示例学生'+name,
        values=[70+(7*i+3*j)%30 for j in range(len(t['rule']['fields']))])
        for i,name in enumerate('甲乙丙丁戊己',1)]

def seed_dual(c):
    # 仅在首次安装或旧版试用库升级时添加，正式库不预授任何权限。
    people={r['username']:r['id'] for r in c.execute('''SELECT id,username FROM users
        WHERE username IN ('office','dept') AND role=username AND active=1 AND name LIKE '模拟%' ''')}
    if len(people)!=2:return
    office,dept=people['office'],people['dept']
    term='2026–2027 学年第一学期'
    for tag,code,teacher in [('A',DEMO_CODES[0],office),('B',DEMO_CODES[1],dept)]:
        uid='TEST-DUAL-'+tag
        cls='兼任练习班 '+tag
        if c.execute('SELECT 1 FROM tasks WHERE uid=? OR (term=? AND class_name=? AND code=?)',(uid,term,cls,code)).fetchone():continue
        c.execute("INSERT OR IGNORE INTO user_roles VALUES(?,'teacher')",(teacher,))
        add_task(c,code,term,cls,[teacher,office,dept],[],uid)

def init_db():
    _initialize()
    import course_runs,semester,cohort
    with connect(True) as c:
        import faculty_access,corrections,shared_poll
        import mobile_sign
        faculty_access.init(c)
        mobile_sign.init(c)
        corrections.init(c)
        shared_poll.init(c)
        semester.init(c)
        import admin_authority
        admin_authority.init(c)
        course_runs.init(c)
        cohort.init(c)

def _initialize():
    ROOT.mkdir(mode=0o700,parents=True,exist_ok=True)
    with connect(True) as c:
        migrate=not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='user_roles'").fetchone()
        for ddl in [
          '''CREATE TABLE IF NOT EXISTS user_roles(user_id INTEGER NOT NULL REFERENCES users(id),
          role TEXT NOT NULL,PRIMARY KEY(user_id,role))''',
          '''CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,username TEXT UNIQUE NOT NULL,
          name TEXT NOT NULL,role TEXT NOT NULL,pw TEXT NOT NULL,active INTEGER DEFAULT 1)''',
          '''CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,user_id INTEGER REFERENCES users(id),
          expires INTEGER NOT NULL,active_role TEXT)''',
          '''CREATE TABLE IF NOT EXISTS failed(key TEXT NOT NULL,at INTEGER NOT NULL)''',
          '''CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY,uid TEXT UNIQUE NOT NULL,term TEXT NOT NULL,
          class_name TEXT NOT NULL,code TEXT NOT NULL,rule TEXT NOT NULL,roster TEXT NOT NULL,
          teacher INTEGER REFERENCES users(id),office INTEGER REFERENCES users(id),dept INTEGER REFERENCES users(id),
          state TEXT DEFAULT 'empty',version INTEGER DEFAULT 0,updated TEXT NOT NULL,data TEXT,archive BLOB,
          UNIQUE(term,class_name,code))''',
          '''CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY,task INTEGER REFERENCES tasks(id),
          version INTEGER,user_id INTEGER REFERENCES users(id),name TEXT,role TEXT,action TEXT,label TEXT,
          time TEXT,note TEXT,signature TEXT)''',
          '''CREATE TABLE IF NOT EXISTS revisions(task INTEGER REFERENCES tasks(id),version INTEGER,data TEXT,
          PRIMARY KEY(task,version))''',
          'CREATE INDEX IF NOT EXISTS evt_task ON events(task,id)']:
            c.execute(ddl)
        # 保留 users.role 作为默认身份，活动身份只存于本次登录会话。
        c.execute('INSERT OR IGNORE INTO user_roles(user_id,role) SELECT id,role FROM users')
        if 'active_role' not in [r[1] for r in c.execute('PRAGMA table_info(sessions)')]:
            c.execute('ALTER TABLE sessions ADD COLUMN active_role TEXT')
        c.execute('UPDATE sessions SET active_role=(SELECT role FROM users WHERE id=user_id) WHERE active_role IS NULL')
        import surveys
        surveys.init(c)
        import reports
        reports.init(c)
        import registry
        registry.init(c)
        if c.execute('SELECT 1 FROM users').fetchone():
            if DEMO and migrate:seed_dual(c)
            return
        users={}
        lines=['同一 Wi-Fi 专用练习账号  ·  仅供模拟，请勿输入真实成绩、签名或正式密码' if WIFI else '体育教育（师范）  ·  本机试用账号' if DEMO else '正式库首次管理员，请立即修改密码',
               '请扫描同目录的手机登录二维码，网址会随本机网络改变。' if WIFI else (PUBLIC_URL or 'http://127.0.0.1:'+('8765' if DEMO else '8766')+'/'), '',
               '角色\t登录账号\t初始密码']
        for role,label in ROLES.items():
            if not DEMO and role!='admin':continue
            pw=''.join(secrets.choice('abcdefghjkmnpqrstuvwxyz23456789') for _ in range(12)) if WIFI else secrets.token_urlsafe(12)
            users[role]=add_user(c,role,'模拟'+label if DEMO else '系统管理员',role,pw)
            if role=='teacher':label='仅旧课模拟账号'
            lines.append('\t'.join([label,role,pw]))
        if DEMO:
            for idx,cls in enumerate(['体育教育 1 班','体育教育 2 班','流程测试班'],1):
                for ci,code in enumerate(DEMO_CODES,1):
                    roster=[[p['sid'],p['name']] for p in examples(code)] if idx==3 else []
                    add_task(c,code,'2026–2027 学年第一学期',cls,[users[k] for k in STEPS],roster,f'TEST-{idx}-{ci}')
            seed_dual(c)
            lines+=['','请从管理与审批入口登录。教师由管理员在“教师授权”签发年度码，首次登录需登记签名。','请分别把对应的练习账号交给各位测试人员。电脑端上传，手机端登录后直接签批。' if WIFI else '可在右上角更换模拟账号。请只使用虚构数据和练习签名。','成绩和审批记录仅在本机保存。首次密码修改后此文件不会更新。']
        else:lines+=['','请在首次进入后更改管理员密码，妥善保管并移除此初始密码文件。']
        if PASSFILE.exists():raise RuntimeError('账号文件已存在，但未找到对应数据库。请检查数据目录并恢复数据库，或先把旧账号文件移至安全位置。')
        with os.fdopen(os.open(PASSFILE,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),'w',encoding='utf-8') as f:
            f.write('\n'.join(lines)+'\n')
        os.chmod(DB,0o600)

def current(c,request,roles=None):
    row=c.execute('''SELECT u.id,u.username,u.name,s.active_role role FROM users u JOIN sessions s ON s.user_id=u.id
        JOIN user_roles a ON a.user_id=u.id AND a.role=s.active_role
        WHERE s.token=? AND s.expires>? AND u.active=1''',(digest(request.cookies.get(COOKIE,'')),time.time())).fetchone()
    if not row:raise HTTPException(401,'登录已过期，请重新登录')
    if roles and row['role'] not in roles:raise HTTPException(403,'当前角色无权执行此操作')
    import faculty_access
    return faculty_access.restrict(c,request,dict(row,roles=role_list(c,row['id'])))

def pending(c,u):
    import teaching
    result={}
    for role in STEPS:
        if role not in u['roles']:continue
        condition="state IN ('empty','draft','returned')" if role=='teacher' else f"state='{role}'"
        older=c.execute(f'SELECT COUNT(*) FROM tasks WHERE {role}=? AND {condition} AND id NOT IN (SELECT task FROM course_members)',(u['id'],)).fetchone()[0]
        if role=='teacher':
            older+=c.execute("SELECT COUNT(*) FROM tasks WHERE teacher=? AND state='empty' AND id IN (SELECT task FROM course_members)",(u['id'],)).fetchone()[0]
            condition="state IN ('draft','returned') AND NOT EXISTS (SELECT 1 FROM course_members m JOIN tasks t ON m.task=t.id WHERE m.course=course_runs.id AND (t.data IS NULL OR NOT EXISTS (SELECT 1 FROM report_publications WHERE task=t.id)))"
        key='leader' if role=='teacher' else role
        result[role]=older+teaching.pending(c,u['id'],role)+c.execute(f'SELECT COUNT(*) FROM course_runs WHERE {key}=? AND {condition} AND NOT EXISTS (SELECT 1 FROM teaching_reports r WHERE r.course=course_runs.id)',(u['id'],)).fetchone()[0]
    if 'office' in result:
        result['office']+=c.execute("SELECT COUNT(*) FROM change_requests WHERE office=? AND status='pending'",(u['id'],)).fetchone()[0]
    return result

def scope(user):
    if user['role']=='admin':return '1',()
    role=user['role']
    cond=" AND t.state NOT IN ('empty','draft')" if role=='office' else " AND t.state IN ('dept','archived','returned')" if role=='dept' else ''
    if role in ('office','dept'):cond+=' AND t.id NOT IN (SELECT task FROM course_members)'
    return 't.'+role+'=?'+cond,(user['id'],)

JOINS=''' FROM tasks t JOIN users a ON t.teacher=a.id LEFT JOIN users b ON t.office=b.id LEFT JOIN users d ON t.dept=d.id '''
BASIC='''SELECT t.id,t.uid,t.code,t.term,t.class_name,t.state,t.version,t.updated,
a.name teacher_name,b.name office_name,d.name dept_name,json_extract(t.rule,'$.short') title,
json_array_length(t.roster) roster_count,json_extract(t.data,'$.count') count,json_extract(t.data,'$.avg.total') total,json_extract(t.data,'$.avg.overall') overall'''
def tasks(c,u):
    cond,args=scope(u)
    import reports
    extra=""",json_array_length(t.rule,'$.breakdown') has_items,json_extract(t.rule,'$.pending') pending_rule,json_extract(t.data,'$.avg.goals') direct,json_extract(t.rule,'$.goals') weights,
        (SELECT frozen FROM report_edits WHERE task=t.id AND version=t.version) snapshot,
        (SELECT summary FROM report_publications WHERE task=t.id ORDER BY id DESC LIMIT 1) published"""
    result=[]
    for row in c.execute(BASIC+extra+JOINS+' WHERE '+cond+' ORDER BY t.id',args):
        item=dict(row)
        direct,weights,frozen,pub=(item.pop(k) for k in ('direct','weights','snapshot','published'))
        import shared_poll
        common=shared_poll.latest(c,item['id'])
        if common:pub=dump(common)
        if frozen:mix=json.loads(frozen)['automatic'].get('fusion')
        elif row['state'] in ('draft','returned','included','filed') and direct and pub and row['overall'] is not None:
            mix=reports.combine(json.loads(direct),json.loads(weights),json.loads(pub))
        else:mix=None
        item['certification']=mix['overall'] if mix else None
        import course_runs
        item['course']=course_runs.member(c,item['id'])
        if not common and item['course'] and pub and item['count'] and json.loads(pub)['received']>item['count']:
            item['certification']=None
        result.append(item)
    return result

def carried_exists(c,tid,version,state):
    return state=='empty' and version and c.execute('SELECT 1 FROM class_rules WHERE task=? AND version=? AND previous_data IS NOT NULL',(tid,version)).fetchone()

def get_task(c,u,tid):
    cond,args=scope(u)
    row=c.execute(BASIC+',t.rule,t.roster,t.data,t.teacher,t.office,t.dept'+JOINS+' WHERE t.id=? AND '+cond,(tid,*args)).fetchone()
    if not row:raise HTTPException(404,'未找到可访问的教学班')
    t=dict(row)
    assigned={role:t.pop(role) for role in STEPS}
    t['my_roles']=[r for r in STEPS if assigned[r]==u['id'] and r in u['roles']]
    t['shared_roles']=[r for r in STEPS if assigned[r] and list(assigned.values()).count(assigned[r])>1]
    for k in ('rule','data','roster'):t[k]=json.loads(t[k]) if t[k] else None
    if t['data'] and 'feedback' in t['data']:
        old=t['data'].pop('feedback') or {}
        t['data']['teaching']={k:v for k,v in old.get('comments',{}).items() if k in ('教师反思','改进措施')}
        t['legacy']=True
    t['demo']=DEMO
    t['peerGuide']=peer_guidance(t['code'])
    import registry
    t['carried']=bool(registry.applicable(t['code']) and carried_exists(c,tid,t['version'],t['state']))
    t['sample']=DEMO and not t['carried'] and t['state']!='survey' and (not t['roster'] or t['uid'].startswith('TEST-'))
    if u['role']=='admin' and registry.applicable(t['code']) and t['state'] in ('empty','draft'):
        new=registry.current(c,t['code'])
        if new['version']!=t['rule']['version']:
            t['next_rule']=dict(revision=new['revision'],fields=new['fields'],notice=new['notice'] or new.get('review',{}).get('change',''),pending=bool(new.get('pending')))
    t['events']=[dict(e,signature=json.loads(e['signature']) if e['signature'] else None) for e in c.execute(
        'SELECT version,name,role,action,label,time,note,signature FROM events WHERE task=? ORDER BY id',(tid,))]
    import reports
    import course_runs
    t['course']=course_runs.member(c,tid)
    t["report"]=reports.describe(c,t)
    return t
def record(c,tid,version,u,action,label,note='',ink=None):
    c.execute('''INSERT INTO events(task,version,user_id,name,role,action,label,time,note,signature)
        VALUES (?,?,?,?,?,?,?,?,?,?)''',(tid,version,u['id'],u['name'],u['role'],action,label,now(),note,dump(ink) if ink else None))
