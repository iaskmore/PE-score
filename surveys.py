"""学院管理端独立组织学生评价。只有主动发布的课程目标自评汇总进入报告。"""
from io import BytesIO
import json
import os
import re
import secrets
from decimal import Decimal, ROUND_HALF_UP

from fastapi import HTTPException, Request
from fastapi.responses import Response, JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictFloat

import database as db
import exports
import likert
import likert_exports
from access import qr_png
from scoring import dump, require, clean_text, LIMIT

KINDS={'goals':'课程目标自评','teaching':'学生评教'}
ALPHABET='23456789ABCDEFGHJKLMNPQRSTUVWXYZ'

def init(c):
    c.execute('''CREATE TABLE IF NOT EXISTS surveys(
        id INTEGER PRIMARY KEY, ref TEXT UNIQUE NOT NULL,
        task INTEGER NOT NULL REFERENCES tasks(id), kind TEXT NOT NULL, info TEXT NOT NULL,
        opened_by INTEGER NOT NULL REFERENCES users(id), owner TEXT NOT NULL, opened TEXT NOT NULL,
        capacity INTEGER NOT NULL, received INTEGER DEFAULT 0, sums TEXT NOT NULL,
        closed_by INTEGER REFERENCES users(id), closer TEXT, closed TEXT)''')
    c.execute('''CREATE UNIQUE INDEX IF NOT EXISTS active_survey ON surveys(task,kind) WHERE closed IS NULL''')
    c.execute('''CREATE TABLE IF NOT EXISTS survey_passes(
        code TEXT PRIMARY KEY, survey INTEGER NOT NULL REFERENCES surveys(id), taken INTEGER DEFAULT 0)''')
    c.execute('CREATE INDEX IF NOT EXISTS passes_by_survey ON survey_passes(survey)')

class Launch(BaseModel):
    model_config=ConfigDict(extra='forbid')
    task_id:int
    kind:str
    count:int=Field(ge=1,le=LIMIT)
    questions:list[str]=Field(default_factory=list,max_length=8)

class Pass(BaseModel):
    model_config=ConfigDict(extra='forbid')
    code:str=Field(default='',max_length=32)
    ref:str=Field(default='',max_length=48)
class Answer(Pass):
    scores:list[StrictFloat]|None=Field(None,min_length=1,max_length=8,strict=True)
    choices:list[str]|None=Field(None,min_length=1,max_length=8,strict=True)

def items(rule,kind,questions):
    if kind=='teaching':
        require(questions,'请至少填写一个评教问题')
        fields=[clean_text(v,'评教问题',100) for v in questions]
        require(len(set(fields))==len(fields),'评教问题不能重复')
        return [dict(label=f'Q{j+1}',title=x,detail='') for j,x in enumerate(fields)]
    require(kind=='goals' and not questions,'课程目标自评按本班大纲生成，不接受另行赋值')
    return likert.questions(rule)

def launch(c,admin,x,*,sharing='individual',planned_percent=None,batch=None):
    require(x.kind in KINDS,'不支持的评价类型')
    t=db.get_task(c,admin,x.task_id)
    from faculty_access import SIX
    require(db.DEMO and t['code'] not in SIX,'课程问卷由管理员在「全课匿名问卷」统一发起，不按教师或班级建问卷。')
    if x.kind=='goals' and t.get('course'):require(t['state'] not in ('included','filed'),'课程已签批，不能再发起课程目标自评')
    require(not c.execute('SELECT id FROM surveys WHERE task=? AND kind=? AND closed IS NULL',
            (x.task_id,x.kind)).fetchone(),'本班同类评价正在收集中，请勿重复发起')
    require(not t['roster'] or x.count<=len(t['roster']),'发码数不能超出管理员预置的班级名单人数')
    questions=items(t['rule'],x.kind,x.questions)
    info={k:t[k] for k in ('title','code','term','class_name','teacher_name','uid')}
    info.update(questions=questions,kind_name=KINDS[x.kind])
    totals=[0]*len(questions)
    if x.kind=='goals':
        info['sharing']=sharing
        if batch is not None:info['batch']=batch
        if planned_percent is not None:info['planned_percent']=planned_percent
        info.update(scale=likert.SCALE,options=likert.OPTIONS,
                    weights=t['rule']['goals'] if t['state']!='survey' and all(t['rule']['goals']) else None)
        totals=likert.empty(len(questions))
    sid=c.execute('''INSERT INTO surveys(ref,task,kind,info,opened_by,owner,opened,capacity,sums)
        VALUES(?,?,?,?,?,?,?,?,?)''',(secrets.token_urlsafe(16),x.task_id,x.kind,dump(info),
        admin['id'],admin['name'],db.now(),x.count,dump(totals))).lastrowid
    if sharing=='individual':
        c.executemany('INSERT INTO survey_passes(code,survey) VALUES(?,?)',(
            (''.join(secrets.choice(ALPHABET) for _ in range(12)),sid) for _ in range(x.count)))
    return sid

def one(c,sid):
    record=c.execute('SELECT * FROM surveys WHERE id=?',(sid,)).fetchone()
    if not record:raise HTTPException(404,'评价任务不存在')
    return record

def describe(row,detail=False):
    info=json.loads(row['info'])
    summary={k:row[k] for k in ('id','task','kind','capacity','received','opened','owner','closed','closer')}
    if not detail:
        info.pop('questions');info.pop('options',None)
    summary.update(info)
    if detail and row['closed']:
        # No averages, sums or individual values leave the API while collection is open.
        n=row['received']
        if info.get('scale')==likert.SCALE:
            summary.update(likert.summarize(json.loads(row['sums']),n,info.get('weights')))
            return summary
        summary['sums']=[v/100 for v in json.loads(row['sums'])]
        summary['means']=[float((Decimal(v)/n/100).quantize(Decimal('0.01'),ROUND_HALF_UP))
            if n else None for v in json.loads(row['sums'])]
    return summary

def close_one(c,admin,sid,*,batch=None):
    row=one(c,sid)
    require(not row['closed'],'任务已经结束')
    require(json.loads(row['info']).get('batch')==batch,'该问卷属于学期自评，请在“一班一码”中统一结束。')
    c.execute('UPDATE surveys SET closed=?,closed_by=?,closer=? WHERE id=?',
              (db.now(),admin['id'],admin['name'],sid))
    c.execute('DELETE FROM survey_passes WHERE survey=?',(sid,))

def is_shared(r):
    return r['kind']=='goals' and json.loads(r['info']).get('sharing')=='class'

def browser_cookie(r):
    return db.COOKIE+'_survey_'+r['ref']

def student_only(c,request):
    if request.cookies.get(db.COOKIE):
        try:db.current(c,request)
        except HTTPException as exc:
            if exc.status_code!=401:raise HTTPException(403,'请退出教职工账号后使用学生入口。')
        else:raise HTTPException(403,'教职工会话不能提交学生评价，请学生使用独立设备或独立浏览器填写')

def participant(c,request,x):
    student_only(c,request)
    code=re.sub(r'[\s-]','',x.code).upper()
    if not code:
        r=c.execute('SELECT * FROM surveys WHERE ref=? AND closed IS NULL',(x.ref,)).fetchone()
        require(r and is_shared(r),'班级入口无效或已结束，请向管理员核对链接或个人评价码。')
        # 仅用于本轮防止同一浏览器重复提交。没有学生身份、设备指纹或答案明细。
        marker=request.cookies.get(browser_cookie(r),'')
        require(not marker or re.fullmatch('[a-zA-Z0-9_-]{32}',marker),'请重新打开班级入口')
        key='seen:'+db.digest(r['ref']+':'+marker) if marker else None
        if key:require(not c.execute('SELECT 1 FROM survey_passes WHERE code=?',(key,)).fetchone(),
                       '本浏览器已提交过本轮匿名自评，请勿重复填写。')
        require(r['received']<r['capacity'],'本班已收齐问卷，入口已停止接收。')
        return key,r
    r=c.execute('''SELECT s.* FROM surveys s JOIN survey_passes p ON p.survey=s.id
        WHERE p.code=? AND p.taken=0 AND s.closed IS NULL AND s.received<s.capacity''',(code,)).fetchone()
    require(r and (not x.ref or x.ref==r['ref']),'评价码不可用。请核对任务和评价码，已用或已结束的评价码不能再次提交。')
    return code,r

def url(request,row):
    require(not json.loads(row['info']).get('batch'),'该课程已加入学期自评，请在“一班一码”中分发。')
    base=db.PUBLIC_URL or str(request.base_url)
    return base+'student.html#'+('class=' if is_shared(row) else '')+row['ref']

def register(app,download):
    from reports import publication_state
    @app.get('/api/admin/surveys')
    def surveys(request:Request):
        with db.connect() as c:
            db.current(c,request,['admin'])
            return [publication_state(c,describe(r)) for r in c.execute('SELECT * FROM surveys ORDER BY closed IS NULL DESC,id DESC')]

    @app.post('/api/admin/surveys')
    def start(request:Request,x:Launch):
        with db.connect(True) as c:
            admin=db.current(c,request,['admin'])
            return {'id':launch(c,admin,x)}

    @app.get('/api/admin/surveys/{sid}')
    def show(sid:int,request:Request):
        with db.connect() as c:
            db.current(c,request,['admin']);r=one(c,sid);data=describe(r,True)
            publication_state(c,data)
            if not r['closed'] and not data.get('batch'):data['url']=url(request,r)
            return data

    @app.post('/api/admin/surveys/{sid}/close')
    def close(sid:int,request:Request):
        with db.connect(True) as c:
            admin=db.current(c,request,['admin'])
            close_one(c,admin,sid)
            return describe(one(c,sid),True)

    @app.get('/api/admin/surveys/{sid}/file/{kind}')
    def getfile(sid:int,kind:str,request:Request):
        with db.connect() as c:
            db.current(c,request,['admin']);r=one(c,sid);data=describe(r,True)
            name=re.sub(r'[\\/:*?"<>|\x00-\x1f]','_',f"{data['title']}_{data['class_name']}_{data['kind_name']}_S{sid}").lstrip('.')
            if kind in ('qr','codes'):
                require(not r['closed'],'评价已结束，评价码已注销')
                entry=url(request,r)
                if kind=='qr':
                    return Response(qr_png(entry),media_type='image/png')
                require(not is_shared(r),'本轮使用匿名班级链接，不生成个人码表')
                codes=[row[0] for row in c.execute('SELECT code FROM survey_passes WHERE survey=? ORDER BY rowid',(sid,))]
                return download(codebook(data,codes,entry),name+'_个人评价码.xlsx')
            require(kind in ('pdf','excel') and r['closed'],'结束评价后可导出独立汇总')
            if kind=='pdf':return download(report_pdf(data),name+'_汇总.pdf')
            return download(report_excel(data),name+'_汇总.xlsx')

    @app.get('/api/admin/tasks/{tid}/questions')
    def outline(tid:int,request:Request):
        with db.connect() as c:
            t=db.get_task(c,db.current(c,request,['admin']),tid)
            return dict(questions=likert.questions(t['rule']),options=likert.OPTIONS,scale=likert.SCALE)

    @app.get('/api/student/preview')
    def preview(code:str='27D53141'):
        if not db.DEMO:raise HTTPException(404,'正式环境请使用管理员发放的评价码')
        rule=db.CAT.get(code)
        require(rule,'未找到该课程')
        return dict(title=rule['short'],code=code,questions=likert.questions(rule),options=likert.OPTIONS,
                    scale=likert.SCALE,preview=True,demo=True,kind='goals',kind_name=KINDS['goals'],
                    catalog=[dict(code=k,title=r['short']) for k,r in db.CAT.items()])

    @app.post('/api/student/check')
    def check(request:Request,x:Pass):
        with db.connect() as c:
            key,r=participant(c,request,x)
            data=json.loads(r['info'])
            response=JSONResponse({**{k:data[k] for k in ('term','title','class_name','teacher_name','kind_name','questions')},
                    'ref':r['ref'],'kind':r['kind'],'demo':db.DEMO,'code':data['code'],
                    'shared':is_shared(r),'scale':data.get('scale','percent'),'options':data.get('options',[])})
            if is_shared(r) and not key:
                response.set_cookie(browser_cookie(r),secrets.token_urlsafe(24),max_age=60*86400,
                    path='/api/student',httponly=True,samesite='strict',secure=os.getenv('PE_SECURE')=='1')
            return response

    @app.post('/api/student/answer')
    def answer(request:Request,x:Answer):
        with db.connect(True) as c:
            code,r=participant(c,request,x)
            require(x.ref==r['ref'],'请先核对评价任务')
            sums=json.loads(r['sums'])
            if json.loads(r['info']).get('scale')==likert.SCALE:
                require(x.scores is None,'请使用页面上的五级选项，不能填写百分制分数')
                likert.record(sums,x.choices)
            else:
                require(x.choices is None and x.scores and len(x.scores)==len(sums),'请逐项完成全部评分')
                for i,v in enumerate(x.scores):
                    require(0<=v<=100 and Decimal(str(v))*100==int(Decimal(str(v))*100),
                            '每项请填 0 至 100 的分数，最多保留两位小数')
                    sums[i]+=int(Decimal(str(v))*100)
            if is_shared(r):
                require(code,'请允许浏览器保存本轮匿名提交标记，然后重新打开问卷。')
                c.execute('INSERT INTO survey_passes(code,survey,taken) VALUES(?,?,1)',(code,r['id']))
            else:
                used=c.execute('UPDATE survey_passes SET taken=1 WHERE code=? AND taken=0 AND survey=?',(code,r['id']))
                require(used.rowcount==1,'该评价码已使用')
            c.execute('UPDATE surveys SET received=received+1,sums=? WHERE id=? AND closed IS NULL',(dump(sums),r['id']))
            return {'ok':True}

def brief(s):
    return f"{s['term']} · {s['class_name']} · {s['code']} · {s['teacher_name']} · S{s['id']}"

def codebook(s,codes,entry):
    f,w,a=exports.workbook()
    b=exports.sheet(w,'个人评价码',[14,28,75]);b.hide_gridlines(2);b.freeze_panes(4,0)
    b.merge_range('A1:C1',('【模拟】' if db.DEMO else '')+s['title']+' · '+s['kind_name']+' · 仅限管理员分发',a['title'])
    b.set_row(0,36);b.merge_range('A2:C2',brief(s),a['sub'])
    b.merge_range('A3:C3','每名学生仅发一行。切勿共享整表。链接与评价码一一对应，已使用的码不能再次提交。重新下载不会重置评价码。',a['note'])
    b.set_row(2,44);b.write_row(3,0,['序号','一次性评价码','个人填写链接 · 只发给本人'],a['head'])
    for j,code in enumerate(codes,4):
        b.write_number(j,0,j-3,a['field']);b.write_string(j,1,code,a['text'])
        b.write_string(j,2,entry+'.'+code,a['id']);b.set_row(j,40)
    w.close();return f.getvalue()

def report_excel(s):
    if s.get('scale')==likert.SCALE:return likert_exports.excel(s,brief(s))
    f,w,a=exports.workbook();b=exports.sheet(w,'独立汇总',[13,66,13,14,15]);b.hide_gridlines(2)
    b.merge_range('A1:E1',('【模拟】' if db.DEMO else '')+s['title']+' · '+s['kind_name']+'（单列）',a['title']);b.set_row(0,36)
    b.merge_range('A2:E2',brief(s),a['sub'])
    for j,x in enumerate([f"发起人 {s['owner']}　{s['opened']}　｜　结束人 {s['closer']}　{s['closed']}",
        f"发放 {s['capacity']} 个评价码　｜　收到 {s['received']} 份有效评价　｜　仅作单列分析，不改变总评、达成度和签批记录。"],2):
        b.merge_range(j,0,j,4,x,a['note']);b.set_row(j,39)
    b.write_row(5,0,['项目','评价内容','有效份数','分数合计','均分 / 100'],a['head'])
    for j,q in enumerate(s['questions']):
        i=j+6;u=i+1;b.set_row(i,68)
        b.write(i,0,q['label'],a['sub']);b.write_string(i,1,q['title'],a['note']);b.write(i,2,s['received'],a['field'])
        if s['received']:
            b.write_number(i,3,s['sums'][j],a['score'])
            b.write_formula(i,4,f'=ROUND(D{u}/C{u},2)',a['total'],s['means'][j])
        else:b.write(i,4,'无数据',a['field'])
    w.close();return f.getvalue()

def report_pdf(s):
    if s.get('scale')==likert.SCALE:return likert_exports.pdf(s,brief(s))
    if not exports.FONT:raise ValueError('未配置可用中文字体')
    f=BytesIO();c=exports.Canvas(f,pagesize=exports.A4);W,H=exports.A4
    def box(x,y,w,h,fill):
        c.setFillColor(exports.HexColor(fill));c.rect(x,H-y-h,w,h,fill=1,stroke=0)
    def txt(x,y,t,sz=11,col=exports.INK,cap=515):
        t=str(t);c.setFillColor(exports.HexColor(col))
        c.setFont(exports.FONT,min(sz,sz*cap/max(1,exports.pdfmetrics.stringWidth(t,exports.FONT,sz))))
        c.drawString(x,H-y,t)
    c.setTitle(s['title']+' · '+s['kind_name']+'汇总')
    box(0,0,W,117,'#154C42')
    txt(34,32,'体育教育（师范）    /    管理员组织的学生评价    /    S'+str(s['id']),10,'#EDDCAE')
    txt(34,67,s['title']+'  ·  '+s['kind_name']+'汇总',18,'#FFFFFF',440)
    if db.DEMO:txt(485,66,'模拟数据',12,'#F0D59B')
    txt(34,96,brief(s),10,'#F0F7F1')
    txt(34,144,f"发放 {s['capacity']} 个评价码　　　　收到 {s['received']} 份　　　　回收率 {s['received']/s['capacity']:.1%}",12,exports.GREEN)
    txt(34,168,f"发起人 {s['owner']}　{s['opened']}　　结束人 {s['closer']}　{s['closed']}",10,exports.GRAY)
    box(34,188,W-68,32,exports.GREEN)
    for x,label in [(46,'项目'),(96,'评价内容'),(411,'有效份数'),(483,'均分 / 100')]:txt(x,209,label,10,'#FFFFFF')
    for j,q in enumerate(s['questions']):
        y=220+j*61
        if j%2==0:box(34,y,W-68,61,exports.PALE)
        txt(46,y+35,q['label'],11,exports.GREEN)
        text=q['title'];lines=[text[k:k+29] for k in range(0,len(text),29)]
        for k,line in enumerate(lines):txt(96,y+34+13*(k-(len(lines)-1)/2),line,10,cap=302)
        txt(425,y+35,s['received']);txt(486,y+35,f"{s['means'][j]:.2f}" if s['received'] else '无数据',12,exports.GREEN)
    box(34,729,W-68,65,exports.MINT)
    txt(45,753,'本表按有效答卷逐项汇总。学生评价单独保存，不改动学生总评、课程目标达成度及签名归档。',10,cap=W-92)
    txt(45,776,'每个评价码仅可使用一次。系统不保存逐份作答或学生身份与分数的对应关系。',10,exports.GRAY)
    txt(34,818,'体育科学学院   ·   独立评价汇总   /   '+s['uid'],9,exports.GRAY)
    c.showPage();c.save();return f.getvalue()
