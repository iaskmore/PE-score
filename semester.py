"""学期开课表。预检只读，确认时在同一事务内重新核对账号、规则和全部班级。"""
from collections import defaultdict
from hashlib import sha256
from io import BytesIO
import json
import re
import secrets
import time
import unicodedata

from fastapi import Form, HTTPException, Request, UploadFile
from openpyxl.utils import get_column_letter
import xlsxwriter

import course_runs
import database as db
import registry
from scoring import CAT, LIMIT, ROLES, STEPS, clean_text, dump, require, validated_excel

HEAD = ['学期','课程','年级','教学班','任课教师','课程负责人','教研室主任','系主任','应交人数（选填）']
STAFF = ('teacher','leader','office','dept')
ROLE = dict(teacher='teacher',leader='teacher',office='office',dept='dept')
NAMES = dict(zip(STAFF,HEAD[4:8]))
TITLE = '学期开课表'
TEMP_DAYS = 7
PAIR = re.compile(r'^(.+?)\s*[（(]([a-zA-Z0-9_.-]{3,40})[）)]$')
ALIASES = {'课程名称':'课程','课程代码':'课程','课程名称或代码':'课程','班级':'教学班','教学班名称':'教学班',
           '学年学期':'学期','教师':'任课教师','应交人数':'应交人数（选填）','人数':'应交人数（选填）',
           '应交人数(选填)':'应交人数（选填）'}

def init(c):
    c.execute("""CREATE TABLE IF NOT EXISTS account_setup(
        user_id INTEGER PRIMARY KEY REFERENCES users(id),expires INTEGER NOT NULL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS semester_imports(
        id INTEGER PRIMARY KEY,operator INTEGER NOT NULL REFERENCES users(id),at TEXT NOT NULL,
        fingerprint TEXT NOT NULL,summary TEXT NOT NULL)""")

def directory(c):
    roles=defaultdict(list)
    for r in c.execute('SELECT user_id,role FROM user_roles ORDER BY user_id,role'):
        roles[r[0]].append(r[1])
    result={}
    for row in c.execute('SELECT id,username,name,role,active FROM users ORDER BY id'):
        result[row['username']]=dict(id=row['id'],username=row['username'],name=row['name'],active=bool(row['active']),
            roles=sorted(roles[row['id']],key=lambda r:r!=row['role']))
    return result

def display(person):
    return f"{person['name']}（{person['username']}）"

def export_rows(c,term,people):
    lookup={p['id']:display(p) for p in people.values()}
    rows=[]
    for q in c.execute("""SELECT t.code,t.class_name,t.teacher,m.grade,m.expected,a.leader,a.office,a.dept
        FROM course_runs a JOIN course_members m ON a.id=m.course JOIN tasks t ON m.task=t.id
        WHERE a.term=? ORDER BY a.id,t.id""",(term,)):
        rows.append([term if not rows else '',CAT[q['code']]['short'],q['grade'],q['class_name'],
                     *[lookup[q[k]] for k in STAFF],q['expected']])
    require(rows,'本学期没有可导出的课程配置')
    require(len(rows)<=LIMIT,'本学期教学班超出单表上限')
    return rows

def workbook(people,rows=()):
    stream=BytesIO()
    w=xlsxwriter.Workbook(stream,{'strings_to_urls':False,'strings_to_formulas':False})
    w.set_properties({'title':'体育教育（师范） · 学期开课表','author':'体育科学学院'})
    sh=w.add_worksheet('开课配置')
    sh.hide_gridlines(2)
    sh.set_tab_color('#08746C')
    sh.freeze_panes(4,1)
    sh.set_zoom(86)
    sh.set_landscape()
    sh.set_paper(9)
    sh.fit_to_pages(1,0)
    sh.repeat_rows(0,3)
    sh.set_margins(.3,.3,.42,.45)
    sh.set_footer('&L开课配置    ·    学院内部使用&R&P / &N')
    def fmt(color,bg,size=11,bold=False,left=False,**extra):
        return w.add_format(dict(font_name='PingFang SC',font_color=color,bg_color=bg,font_size=size,
            bold=bold,align='left' if left else 'center',indent=int(left),valign='vcenter',**extra))
    top=fmt('#FFFFFF','#113D4D',16,True,True)
    hint=fmt('#215361','#EAF4F5',11,False,True)
    note=fmt('#245753','#F2F8F6',11,False,True)
    headings=[fmt('#FFFFFF',color,11,True) for color in ['#17556A','#006D64','#526C7C']]
    sh.merge_range('A1:I1',TITLE+'     /     体育教育（师范）专业',top)
    sh.merge_range('A2:I2','每班一行，从第 5 行开始。学期首行填写，后续空白沿用上一行。同一学期同一门课的 F 至 H 列只需填一次。',hint)
    sh.merge_range('A3:I3','课程可选名称或填代码。人员可选下拉项，也可填账号或唯一姓名。新同事填“姓名（工号）”，请勿在表中填写密码。',note)
    for i,height in enumerate([39,26,26,33]):sh.set_row(i,height)
    for i,label in enumerate(HEAD):sh.write_string(3,i,label,headings[0 if i<4 else 1 if i<8 else 2])
    entry=[fmt('#184F8C',bg,11,False,False,num_format=n,bottom=1,bottom_color='#D8E5E8',
             right=1,right_color='#E0EAED',text_wrap=True)
           for bg,n in [('#F2F8FC','@'),('#F5FBF9','@'),('#FCF9ED','0')]]
    def style(col):return entry[0 if col<4 else 1 if col<8 else 2]
    for col,width in enumerate([33,34,14,25,23,23,23,23,19]):
        sh.set_column(col,col,width,style(col))
    sh.set_default_row(26)
    for i in range(max(28,len(rows))):
        data=rows[i] if i<len(rows) else [None]*9
        for j,val in enumerate(data):
            sh.write(i+4,j,val,style(j))
        if any(len(str(x))>16 for x in data if x):sh.set_row(i+4,40)
    # 辅助选项只提供下拉提示。导入时以服务器当时的人员和课程库为准。
    choices=[r['short'] for r in CAT.values()]
    persons=[display(p) for p in people.values() if p['active'] and 'admin' not in p['roles']][:LIMIT]
    sh.set_column('L:M',28,None,{'hidden':True})
    for k,values,first,last in [('L',choices,1,1),('M',persons,4,7)]:
        if not values:continue
        sh.write_column(k+'1',values)
        sh.data_validation(4,first,LIMIT+3,last,dict(validate='list',source=f'=${k}$1:${k}${len(values)}',
            show_error=False,input_title='选择或粘贴',input_message='也可以直接粘贴课程代码。' if k=='L' else '也可以填现有账号、唯一姓名或姓名（工号）。'))
    sh.data_validation(4,8,LIMIT+3,8,dict(validate='integer',criteria='between',minimum=1,maximum=LIMIT,
        error_title='人数格式',error_message=f'填 1 至 {LIMIT} 的整数，也可留空。'))
    sh.print_area(0,0,max(31,len(rows)+3),8)
    w.close()
    return stream.getvalue()

def value(cell):
    if not cell or cell.value is None:return ''
    require(cell.data_type not in ('f','b','e','d'),'请粘贴为普通文本或数值，勿用公式、日期或错误值')
    v=cell.value
    if isinstance(v,(float,int)):
        require(abs(v)<10**15 and int(v)==v,'请使用整数，长账号请用文本')
        if re.fullmatch(r'0{2,40}',cell.number_format or ''):
            return str(int(v)).zfill(len(cell.number_format))
        return str(int(v))
    return clean_text(v,'单元格',160,True)

def read(raw):
    out=[]
    with validated_excel(raw,extra_rows=4) as wb:
        require(len(wb.sheetnames)==len(wb.worksheets)==1 and wb.active.sheet_state=='visible','请保留一张可见的开课配置表')
        sh=wb.active
        sh.reset_dimensions()
        mapping=None; helper=False; prev=''
        for line,cells in enumerate(sh.iter_rows(max_col=20),1):
            if line==1:helper=str(cells[0].value or '').startswith(TITLE)
            if not mapping:
                headers=[str(v.value or '').strip() for v in cells[:9]]
                labels=[ALIASES.get(v,v) for v in headers]
                if set(HEAD[:8])<=set(labels):
                    require(len(set(v for v in labels if v))==len([v for v in labels if v]) and
                            all(not v or v in HEAD for v in labels),'表头有重复或多余列，请保留原表头')
                    mapping={name:labels.index(name) for name in labels if name}
                    continue
                require(line<4,'未找到完整表头，请从“课程汇总”下载开课表')
                continue
            if not any(c.value is not None for c in cells[:9]) and not any(c.value is not None for j,c in enumerate(cells[9:],9) if not helper or j not in (11,12)):continue
            for j,cell in enumerate(cells):
                if j not in mapping.values() and (not helper or j not in (11,12)) and cell.value is not None:
                    raise ValueError(f'{get_column_letter(j+1)}{line} 含模板以外的内容，请仅保留开课列')
            values={}
            for name,col in mapping.items():
                try:values[name]=value(cells[col])
                except ValueError as exc:raise ValueError(f'{get_column_letter(col+1)}{line} {name} · {exc}') from exc
            if not any(values.values()):continue
            term,title,grade,cls,teacher,leader,office,dept,count=[values.get(x,'') for x in HEAD]
            term=term or prev
            prev=term
            out.append(dict(line=line,term=term,title=title,grade=grade,cls=cls,teacher=teacher,
                            leader=leader,office=office,dept=dept,count=count))
    require(out,'请填写至少一行开课信息')
    require(len(out)<=LIMIT,'请分批导入，每次最多 1500 个教学班')
    return out

def norm(v):
    return re.sub(r'\s+','',unicodedata.normalize('NFKC',v)).casefold()

def termkey(v):
    return re.sub(r'[-—–－―~～]','-',norm(v)).replace('学年','')

def coursekey(v):
    return re.sub(r'[·•]','',norm(v))

def pair(raw):
    found=PAIR.fullmatch(raw)
    if found:return found[1].strip(),found[2].lower()
    return None

def prepare(c,source):
    people=directory(c)
    names=defaultdict(set)
    for uid,p in people.items():names[norm(p['name'])].add(uid)
    errors=[];warn=[];checks={};assigned=defaultdict(set);needed=defaultdict(set)
    routes={};existing={};groups=defaultdict(list);schedule=[]
    def error(n,msg):
        errors.append(f'第 {n} 行 · {msg}')
    # 先登记显式工号，再解析简称。排课表中调换两行不会导致新旧身份匹配发生变化。
    for x in source:
        for key in STAFF:
            parsed=pair(x[key])
            if not parsed:continue
            name,uid=parsed
            if uid in people:continue
            if db.WIFI:
                error(x['line'],NAMES[key]+' · 同网试用只允许预置账号')
                continue
            try:clean_text(name,'姓名',24)
            except ValueError as exc:
                error(x['line'],str(exc));continue
            if names[norm(name)]:
                warn.append(f"第 {x['line']} 行 · {name} 有同名账号，请复核新工号 {uid}。")
            people[uid]=dict(id=None,username=uid,name=name,active=True,roles=[])
            names[norm(name)].add(uid)

    def identify(value):
        parsed=pair(value)
        if parsed:
            name,uid=parsed
            require(uid in people,'没有可用工号')
            require(norm(people[uid]['name'])==norm(name),f'工号 {uid} 的姓名不一致，请核对')
        elif value.startswith('@'):
            uid=value[1:].strip().lower()
            require(uid in people,'未找到指定的登录账号')
        else:
            matches=names.get(norm(value),set()).copy()
            if value.lower() in people:matches.add(value.lower())
            require(matches,'查不到“'+value+'”，现有人员请核对账号，新同事请填姓名（工号）')
            require(len(matches)==1,'“'+value+'”有重名，请用姓名（工号）或 @登录账号 区分')
            uid=next(iter(matches))
        p=people[uid]
        require(p['active'],f'{uid} 账号已停用，请先核对账号状态')
        require('admin' not in p['roles'],'管理员须使用独立账号，不能承担授课或签批')
        return uid

    catalog=defaultdict(set)
    for code,r in CAT.items():
        for value in (code,r['title'],r['short']):catalog[coursekey(value)].add(code)
    terms=defaultdict(set)
    for row in c.execute('SELECT DISTINCT term FROM tasks'):terms[termkey(row[0])].add(row[0])
    for row in c.execute("""SELECT a.id,a.term,a.code,a.state,a.rev,b.username leader,
             d.username office,e.username dept FROM course_runs a JOIN users b ON a.leader=b.id
             JOIN users d ON a.office=d.id JOIN users e ON a.dept=e.id"""):
        routes[(row['term'],row['code'])]=dict(row)
    for row in c.execute("""SELECT t.id,t.term,t.code,t.class_name,t.state,t.version,t.teacher,
        m.grade,m.expected,m.course,u.username, json_extract(t.rule,'$.version') rule_version
        FROM tasks t JOIN users u ON u.id=t.teacher LEFT JOIN course_members m ON t.id=m.task"""):
        existing.setdefault((row['term'],row['code'],norm(row['class_name'])),[]).append(dict(row))
    rules={}
    for raw in source:
        x=raw.copy()
        n=x['line']
        try:
            for k,label,limit in [('term','学期',40),('grade','年级',20),('cls','教学班',42)]:
                x[k]=clean_text(x[k],label,limit)
            require(x['teacher'],'缺少任课教师')
            require(x['title'],'缺少课程名称或课程代码')
            options=catalog.get(coursekey(x['title']),set())
            require(options,'课程“'+x['title']+'”不在课程库，请用下拉菜单或课程代码')
            require(len(options)==1,'多门课程名称相同，请填课程代码')
            code=x['code']=next(iter(options))
            if code not in rules:rules[code]=registry.current(c,code)
            require(rules[code]['available'],'该课程尚无成绩规则')
            match=terms[termkey(x['term'])]
            require(len(match)<2 or x['term'] in match,'多个相近学期并存，请准确填写系统内的学期')
            if not match:match.add(x['term'])
            if x['term'] not in match:
                x['term']=next(iter(match))
                warn.append(f"第 {n} 行 · 学期写法已统一为 {x['term']}。")
            count=x.pop('count')
            require(not count or (count.isdecimal() and 1<=int(count)<=LIMIT),'应交人数请填 1 至 1500 的整数，或留空')
            x['expected']=int(count) if count else None
            for key in STAFF:
                if x[key]:
                    try:x[key]=identify(x[key])
                    except ValueError as exc:raise ValueError(NAMES[key]+' · '+str(exc)) from exc
            groups[(x['term'],code)].append(x)
        except ValueError as exc:error(n,str(exc))

    touched=[];seen={};same=0;created=0;newruns=0
    for (term,code),rows in groups.items():
        route=routes.get((term,code))
        rule=rules[code]
        if route:touched.append(route)
        managers={}
        for key in STAFF[1:]:
            values={x[key] for x in rows if x[key]}
            if route:values.add(route[key])
            if len(values)>1:
                ids='、'.join(str(x['line']) for x in rows if x[key])
                error(ids,f"{rule['short']} 的{NAMES[key]}不一致。"+('请核对已有课程配置。' if route else '同一学期同一课程只设一位。'))
            elif not values:
                error(rows[0]['line'],f"{rule['short']} 缺少{NAMES[key]}，每门课至少填一次")
            else:managers[key]=next(iter(values))
        if len(managers)!=3:continue
        if not route:newruns+=1
        grades=defaultdict(set)
        for x in rows:grades[norm(x['cls'])].add(norm(x['grade']))
        for x in rows:
            n=x['line']
            try:
                x.update(managers)
                for k in STAFF:
                    uid=x[k]
                    require(people[uid]['active'] and 'admin' not in people[uid]['roles'],f'{NAMES[k]}账号不可用')
                base=x.pop('cls')
                pref=x['grade']+' '+base
                key=(term,code,norm(base))
                prefkey=(term,code,norm(pref))
                own=existing.get(key,[])
                alt=[q for q in existing.get(prefkey,[]) if q['grade']==x['grade']]
                if not own and (alt or len(grades[norm(base)])>1):
                    x['class_name']=clean_text(pref,'含年级的教学班名',42)
                    key=prefkey
                else:x['class_name']=base
                require(not (own and alt),'已有两种同名班，请填写完整教学班名称')
                hits=existing.get(key,[])
                require(len(hits)<=1,'多个名称相近的教学班，请在后台核对')
                old=hits[0] if hits else None
                if old:
                    require(old['course'] and route and old['course']==route['id'],'该班属于旧版独立记录，不能覆盖')
                    if x['expected'] is None:x['expected']=old['expected']
                    diffs=[s for s,a,b in [('年级',x['grade'],old['grade']),('任课教师',x['teacher'],old['username']),
                            ('应交人数',x['expected'],old['expected'])] if a!=b]
                    require(not diffs,'与现有教学班的'+'、'.join(diffs)+'冲突，未覆盖。不同年级的同名班请填写含年级的班名。')
                    x['class_name']=old['class_name']
                    touched.append(old)
                stamp=(x['grade'],x['teacher'],x['expected'])
                if key in seen:
                    require(seen[key][0]==stamp,f'同班配置与第 {seen[key][1]} 行冲突，请保留一行')
                    x['result']='duplicate'
                    same+=1
                elif old:
                    x['result']='exists'
                    same+=1
                else:
                    require(not route or route['state'] in course_runs.DRAFT,'本课程已提交或已归档，不能追加班级')
                    if route:
                        require(all(t['rule_version']==rule['version'] for t in members_for(existing,route['id'])),
                                '原班与现行规则版本不同，请先在“课程核对”统一版本')
                    x['result']='new'
                    created+=1
                    if registry.needs_check(rule) or rule.get('pending'):
                        review=rule.get('review') or {}
                        checks[code]=dict(code=code,title=rule['short'],pending=bool(rule.get('pending')),
                            text=rule.get('notice') or review.get('change') or '请核对当前课程的考核规则。')
                    for k in STAFF:needed[x[k]].add(ROLE[k])
                seen.setdefault(key,(stamp,n))
                for k in STAFF:assigned[x[k]].add(n)
                x.update(title=rule['short'],rule=rule['version'])
                schedule.append(x)
            except ValueError as exc:error(n,str(exc))

    linked=[]
    for uid,lines in assigned.items():
        p=people[uid]
        after=p['roles']+[r for r in STEPS if r in needed[uid] and r not in p['roles']]
        added=after[len(p['roles']):]
        if len(after)>2:
            error(min(lines),display(p)+' 超出两个身份，请调整分工')
        if added and db.WIFI:error(min(lines),'同网试用账号身份固定，请使用已授权人员')
        if p['id'] is None and not added:error(min(lines),'已有班级不应关联新账号')
        linked.append(dict(**p,after=after,added=added,lines=sorted(lines)))
    if errors:return dict(errors=errors[:80],error_count=len(errors))
    schedule.sort(key=lambda x:x['line'])
    summary=dict(terms=list(dict.fromkeys(x['term'] for x in schedule)),courses=len(groups),new_courses=newruns,
                 new_classes=created,skipped=same,accounts=len(linked),new_accounts=sum(p['id'] is None for p in linked),
                 grants=sum(bool(p['added']) and p['id'] is not None for p in linked))
    return dict(errors=[],rows=schedule,people=linked,checks=list(checks.values()),warnings=warn,summary=summary,
                current=db.digest(dump([touched,rules])))

def members_for(existing,key):
    for rows in existing.values():
        for t in rows:
            if t['course']==key:yield t


def check_first_login(c,row,password,replacement):
    # 仅在服务器已验证初始口令后执行。设置个人密码前不签发会话。
    activation=c.execute('SELECT expires FROM account_setup WHERE user_id=?',(row['id'],)).fetchone()
    if not activation:return False
    if activation[0]<=time.time():
        if row['role']=='admin':
            import admin_authority
            who='服务器运维人员' if admin_authority.is_owner(c,row['id']) else '超级管理员'
            raise ValueError('初始口令已过期，请联系'+who+'重新签发。')
        raise ValueError('初始口令已过期，请联系管理员重新签发')
    if replacement is None:return True
    require(replacement!=password and 10<=len(replacement.strip())<=128,'请另设至少 10 位的个人密码')
    c.execute('UPDATE users SET pw=? WHERE id=?',(db.HASH.hash(replacement),row['id']))
    c.execute('DELETE FROM account_setup WHERE user_id=?',(row['id'],))
    c.execute('DELETE FROM sessions WHERE user_id=?',(row['id'],))
    return False

def passcode():
    return secrets.token_urlsafe(15)

def expires():
    return int(time.time())+TEMP_DAYS*86400

def save(c,admin,plan,fingerprint,authorize,reviewed):
    s=plan['summary']
    if s['new_accounts'] or s['grants']:
        require(authorize and not db.WIFI,'请核对并确认新增账号及兼任身份')
    if plan['checks']:require(reviewed,'请核对本批课程当前的适用规则和待核事项')
    import faculty_access
    ids={};initial=[];changes=[]
    for p in plan['people']:
        key=p['username']
        uid=p['id']
        if uid is None:
            pw=passcode()
            uid=db.add_user(c,key,p['name'],None,pw,p['after'])
            c.execute('INSERT INTO account_setup(user_id,expires) VALUES(?,?)',(uid,expires()))
            teaching_six=any(row['code'] in faculty_access.SIX and key in (row['teacher'],row['leader']) for row in plan['rows'])
            if p['after']!=['teacher'] or (db.DEMO and not teaching_six):
                initial.append(dict(username=key,name=p['name'],code=pw))
        elif p['added']:
            db.set_roles(c,uid,p['after'])
        if p['added']:changes.append([uid,p['roles'],p['after']])
        ids[key]=uid
    tasks=[]
    for x in plan['rows']:
        if x['result']!='new':continue
        tid=db.add_task(c,x['code'],x['term'],x['class_name'],[ids[x[k]] for k in STEPS],[])
        course_runs.enroll(c,tid,ids[x['leader']],x['grade'],x['expected'])
        tasks.append(tid)
    require(len(tasks)==s['new_classes'],'保存的班级数与预检不符')
    if tasks:
        c.execute('INSERT INTO semester_imports(operator,at,fingerprint,summary) VALUES(?,?,?,?)',
                  (admin['id'],db.now(),fingerprint,dump(dict(counts=s,changes=changes,classes=tasks))))
    return dict(summary=s,initial=initial)

def register(app,download):
    @app.get('/api/admin/semester/template')
    def template(request:Request,term:str='',sample:bool=False,five:bool=False):
        with db.connect() as c:
            db.current(c,request,['admin'])
            users=directory(c)
            rows=[]
            label='学期开课表_空白模板.xlsx'
            if term:
                rows=export_rows(c,term,users)
                label='开课配置_'+re.sub(r'[\\/:*?"<>|\x00-\x1f]','_',term)+'.xlsx'
            elif five:
                require(db.DEMO,'请从体验版下载模拟表')
                rows=[['2027–2028 学年第二学期（分班演练）' if i==1 else '','乒乓球','2026级',
                        f'体育教育 {i} 班','teacher' if i<=3 else 'office',
                        *(['teacher','office','dept'] if i==1 else ['','','']),30] for i in range(1,6)]
                label='乒乓球_两位教师五个班_模拟开课.xlsx'
            elif sample:
                require(db.DEMO,'请从本机体验版下载模拟表')
                rows=[
                    ['2027–2028 学年第一学期（开课演练）','体育教学技能训练','2026级','体育教育 1 班','teacher','teacher','office','dept',30],
                    ['','体育教学技能训练','2026级','体育教育 2 班','teacher','','','',30],
                    ['','乒乓球','2026级','体育教育 1 班','teacher','teacher','office','dept',30],
                    ['','乒乓球','2026级','体育教育 2 班','office','','','',30]]
                label='学期开课表_两课四班模拟.xlsx'
        return download(workbook(users,rows),label)

    @app.post('/api/admin/semester/preview')
    @app.post('/api/admin/semester/apply')
    def import_sheet(request:Request,file:UploadFile,stamp:str=Form(''),authorize:bool=Form(False),reviewed:bool=Form(False)):
        with db.connect() as c:db.current(c,request,['admin'])
        require((file.filename or '').lower().endswith('.xlsx'),'请选择 .xlsx 格式的学期开课表')
        raw=file.file.read(5*1024*1024+1)
        records=read(raw)
        apply=request.url.path.endswith('/apply')
        with db.connect(apply) as c:
            admin=db.current(c,request,['admin'])
            plan=prepare(c,records)
            if plan['errors']:
                if apply:raise HTTPException(409,'当前配置已变化，请重新预检。'+plan['errors'][0])
                return plan
            fingerprint=sha256(raw).hexdigest()
            current=db.digest(dump([admin['id'],fingerprint,plan]))
            if not apply:
                plan.pop('current')
                return dict(**plan,stamp=current)
            if not stamp or stamp!=current:raise HTTPException(409,'文件、账号、班级或课程规则已变化，请重新预检后再确认。')
            return save(c,admin,plan,fingerprint,authorize,reviewed)

    @app.post('/api/admin/users/{uid}/issue-setup')
    def issue(request:Request,uid:int):
        with db.connect(True) as c:
            db.current(c,request,['admin'])
            if db.WIFI:raise HTTPException(403,'同网试用身份固定')
            target=c.execute("""SELECT id,username,name FROM users u JOIN account_setup p ON p.user_id=u.id
                WHERE u.id=? AND u.active=1 AND u.role!='admin' AND p.expires>=0""",(uid,)).fetchone()
            require(target,'只能为已启用且尚未激活的导入账号重新签发口令')
            import faculty_access
            require(not faculty_access.relevant(c,uid) or db.role_list(c,uid)!=['teacher'],'教师请在教师授权页签发年度码。')
            code=passcode()
            c.execute('UPDATE users SET pw=? WHERE id=?',(db.HASH.hash(code),uid))
            c.execute('UPDATE account_setup SET expires=? WHERE user_id=?',(expires(),uid))
            c.execute('DELETE FROM failed WHERE key=?',(db.digest(target['username']),))
            return dict(name=target['name'],username=target['username'],code=code)

