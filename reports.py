"""以教学班、成绩版本和管理员明确发布的课程目标自评为单位生成报告。"""
import json
from fastapi import HTTPException, Request
from pydantic import BaseModel, Field
import database as db
import surveys
import likert
from scoring import display4, clean_text, dump, require, status_text, low_text, dec, rounded, weighted
from decimal import Decimal
from report_content import POINTS, REQUIREMENTS, LABELS, GUIDES, BRIEFS

# 模板版本与大纲、成绩和签批修订号互相独立，随报告快照冻结。
TEMPLATE_VERSION = 'V1.0'
SECTIONS = ['学习表现与原因', '上次改进的效果', '下一步措施与验证']
PROMPTS = ['结合一份作业、练习记录或课堂观察，说明学生的表现及可能原因。',
           '上次改变了哪些做法？效果如何？首次开课可直接注明。',
           '准备调整哪项教学活动？下次何时、用什么材料验证效果？']

def init(c):
    c.execute("""CREATE TABLE IF NOT EXISTS report_publications(
        id INTEGER PRIMARY KEY, task INTEGER NOT NULL REFERENCES tasks(id),
        survey INTEGER NOT NULL REFERENCES surveys(id), summary TEXT NOT NULL,
        publisher INTEGER NOT NULL REFERENCES users(id), at TEXT NOT NULL)""")
    c.execute("CREATE INDEX IF NOT EXISTS report_pub_task ON report_publications(task,id)")
    c.execute("""CREATE TABLE IF NOT EXISTS report_edits(
        task INTEGER NOT NULL REFERENCES tasks(id), version INTEGER NOT NULL,
        rev INTEGER NOT NULL, answers TEXT NOT NULL, updated TEXT NOT NULL,
        author INTEGER NOT NULL REFERENCES users(id), frozen TEXT, pdf BLOB,
        PRIMARY KEY(task,version))""")

def latest(c,tid):
    import shared_poll
    combined=shared_poll.latest(c,tid)
    if combined:return combined
    row=c.execute('SELECT id,summary FROM report_publications WHERE task=? ORDER BY id DESC LIMIT 1',(tid,)).fetchone()
    return dict(json.loads(row['summary']),id=row['id']) if row else None

def publication_state(c,s):
    if s['kind']=='goals':
        p=latest(c,s['task'])
        state=c.execute('SELECT state FROM tasks WHERE id=?',(s['task'],)).fetchone()[0]
        s['survey_only']=state=='survey'
        s['awaiting_rule']=bool(c.execute("SELECT json_extract(rule,'$.pending') FROM tasks WHERE id=?",(s['task'],)).fetchone()[0])
        s['current_id']=p['id'] if p else None
        s['has_ratio']=bool(p and 'student_percent' in p)
        s['student_percent']=p['student_percent'] if p and p['sid']==s['id'] and 'student_percent' in p else s.get('planned_percent',p.get('student_percent',20) if p else 20)
        s.update(current_sid=p['sid'] if p else None,published=p['at'] if p and p['sid']==s['id'] else None,
                 locked=state not in ('empty','draft','returned','survey'))
    return s

def combine(direct,weights,p):
    """先在各目标内合成，再依大纲目标权重汇总。旧版未设置比例的签批记录保持原样。"""
    if not direct or not p or 'student_percent' not in p:return None
    f=dec(p['student_percent'])/100
    if 'units' in p:
        # 直接使用档位计数的加权合计，不能用已四舍五入的自评显示值反推。
        student=[Decimal(v)/(5*p['received']) for v in p['units']]
    else:student=[dec(v)/100 for v in p['means']]
    require(len(direct)==len(student)==len(weights),'本次自评目标与成绩不对应')
    vals=[None if x is None else dec(x)*(1-f)+v*f for x,v in zip(direct,student)]
    if any(x is None for x in vals):
        return dict(goals=[rounded(x,12) if x is not None else None for x in vals],
                    student=[rounded(v,12) for v in student],overall=None,minimum=None)

    low=min(vals)
    return dict(assessment_percent=p['assessment_percent'],student_percent=p['student_percent'],
                student=[rounded(v,12) for v in student],student_overall=rounded(weighted(student,weights),12),
                goals=[rounded(v,12) for v in vals],overall=rounded(weighted(vals,weights),12),
                minimum=rounded(low,12),lowest='、'.join(f'L{i+1}' for i,x in enumerate(vals) if x==low),
                contributions=[rounded(v*dec(w)/100,12) for v,w in zip(vals,weights)])

def goal_descriptions(r,p):
    """空白样张和签批件共用大纲的目标简述、毕业要求及问卷术语。"""
    g=r['goals']; values=r['fields']
    guide=GUIDES.get(r['code'],{})
    labels=LABELS.get(r['code'],[])
    if r.get('audit'):
        content=likert.questions(r)
        labels=[q['topic'] for q in content]
        briefs=[q['title'].removeprefix('我能').rstrip('。') for q in content]
    if guide and (len(guide['goalsShort'])!=len(g) or len(guide['evidence'])!=len(values)):guide={}
    if not r.get('audit'):briefs=guide.get('goalsShort') or BRIEFS.get(r['code'],[])
    if p.get('scope')=='course':labels=p['topics']
    goals=[]
    for i,weight in enumerate(r['goals']):
        groups=r['links'][i] if i<len(r['links']) else []
        ids=list(dict.fromkeys(k for ks,levels in groups for k in ks))
        indicators='　'.join(k+' '+POINTS.get(k,'细项待核') for k in ids)
        nums=list(dict.fromkeys(k.split('.')[0] for k in ids))
        majors='、'.join(REQUIREMENTS[int(k)-1] for k in nums if k.isdigit() and 0<int(k)<=len(REQUIREMENTS))
        short=labels[i] if len(labels)==len(g) else f'课程目标 {i+1}'
        goals.append(dict(label=f'L{i+1}  {short}',text=briefs[i] if len(briefs)==len(g) else '',
            indicators=indicators or '待核',majors=majors or '待核',weight=weight))
    return goals,guide

def automatic(t,p):
    r=t['rule']; a=t['data']['avg']; values=a['values']; g=a['goals']
    goals,guide=goal_descriptions(r,p)
    for i,item in enumerate(goals):
        item.update(level=status_text(r,g[i]),minimum=g[i]==min(g),
                    self_score=p['values'][i] if p.get('scale')==likert.SCALE else p['means'][i]/100)
    fusion=combine(g,r['goals'],p)
    final=fusion['goals'] if fusion else g
    if fusion:
        for i,item in enumerate(goals):
            item.update(combined=final[i],minimum=final[i]==min(final))
    j=final.index(min(final)); weights=[v or 0 for v in r['mat'][j]]
    k=max(range(len(values)),key=lambda n:(100-values[n])*weights[n])
    group=fusion['lowest'] if fusion else low_text(a)
    label=group if '、' in group else goals[j]['label']
    finding=f"{label}的达成度最低（{display4(g[j])}）。"
    if fusion:
        finding=(f"{label}的综合值最低（{display4(final[j])}）。"
                 f"L{j+1} 考核 {display4(g[j])}，自评 {display4(goals[j]['self_score'])}。")
    if min(g)<1 and g[j]<1:
        finding+=(f"{r['fields'][k]}均分为 {values[k]:.2f} 分，在 L{j+1} 考核中占 {weights[k]:g}%。"
                  +"可先"+(guide['checks'][k] if guide else '核对该项的原始评分记录。'))
    elif min(final)==1:
        finding="各目标均为 1.0000，可结合原始评分记录复核。"
    goal_formula=' ＋ '.join(f'{x:.2f} × {w:.6g}%' for x,w in zip(values,weights) if w or len(weights)<=6)
    overall=' ＋ '.join(f'{display4(x)} × {w:g}%' for x,w in zip(g,r['goals']))
    formulas=[f'L{j+1} 考核值  （{goal_formula}）÷ 100 ≈ {display4(g[j])}',
              f"考核加权值   {overall} ≈ {display4(a['overall'])}"]
    if fusion:
        all_goals=' ＋ '.join(f'{display4(x)} × {w:g}%' for x,w in zip(final,r['goals']))
        formulas.extend([
          f"L{j+1} 综合值   {display4(g[j])} × {p['assessment_percent']:g}% ＋ {display4(goals[j]['self_score'])} × {p['student_percent']:g}% ≈ {display4(final[j])}",
          f"认证综合达成度   {all_goals} ≈ {display4(fusion['overall'])}"])
    return dict(goals=goals,evidence=guide.get('evidence',['']*len(values)),fusion=fusion,
                finding=finding,formulas=formulas,lowest=group,minimum=min(final),
                rate=100*p['received']/p['capacity'])

def describe(c,t):
    row=c.execute('SELECT rev,answers,updated,frozen FROM report_edits WHERE task=? AND version=?',
                  (t['id'],t['version'])).fetchone()
    if row and row['frozen']:
        return dict(json.loads(row['frozen']),frozen=True)
    if t['state'] in ('office','dept','archived'):
        return None   # 历史签批表永不补造报告或改写签名
    p=latest(c,t['id'])
    count_issue=bool(t.get('course') and t['data'] and p and p.get('scope')!='course' and p['received']>t['data']['count'])
    active=p if not count_issue else None
    answers=json.loads(row['answers']) if row else ['']*3
    auto=automatic(t,active) if t['data'] and active and not t['rule'].get('pending') else None
    rev=row['rev'] if row else 0
    partial=combine(t['data']['avg']['goals'],t['rule']['goals'],active) if t['data'] and t['rule'].get('pending') and active else None
    return dict(template_version=TEMPLATE_VERSION if auto and auto.get('fusion') and not t.get('course') else None,
                rev=rev,partial=partial,answers=answers,sections=SECTIONS,updated=row['updated'] if row else None,
                prompts=GUIDES.get(t['code'],{}).get('prompts',PROMPTS),publication=p,count_issue=count_issue,
                automatic=auto,ready=bool(auto and all(answers)),frozen=False,
                token=f"{t['id']}.{t['version']}.{rev}.{p['id'] if p else 0}")

def lock(c,t,action,token):
    if action=='return':return
    r=t['report']
    require(r,'旧版待签记录缺少分析报告，请退回任课教师补齐后重签')
    require(not t['rule'].get('pending'),'学院尚未核定本课的达成规则，不能签批')
    require(r['automatic'],'请等待管理员发布本班课程目标自评汇总')
    require(r['ready'],'请完整填写并保存第五部分的三项内容')
    if token!=r['token']:raise HTTPException(409,'成绩、汇总或报告已更新，请刷新核对后重新签名')
    if action=='submit':
        changed=c.execute('UPDATE report_edits SET frozen=? WHERE task=? AND version=? AND frozen IS NULL',
                          (dump(r),t['id'],t['version'])).rowcount
        require(changed==1,'报告已锁定，请刷新后核对')
    else:require(r['frozen'],'缺少教师签名时的报告记录，请退回重签')

class Analysis(BaseModel):
    version:int
    rev:int
    answers:list[str]=Field(min_length=3,max_length=3)

class Revision(BaseModel):
    version:int

class Publication(BaseModel):
    current_sid:int|None=None
    current_id:int|None=None
    student_percent:float=Field(default=20,gt=0,lt=100,strict=True)

def publish_one(c,u,sid,x):
    s=surveys.describe(surveys.one(c,sid),True)
    require(s['kind']=='goals','仅课程目标自评可发布至课程报告')
    require(s['closed'] and s['received'],'请先结束评价，至少需要一份有效问卷')
    t=db.get_task(c,u,s['task'])
    require(t['state'] in ('empty','draft','returned','survey'),'已签批的报告不可更换汇总，请先退回未归档的报告')
    if t.get('course'):
        size=t['count'] or t['course']['expected']
        require(not size or s['received']<=size,'有效问卷超过班级人数，请核对后再发布')
        fixed=c.execute("""SELECT json_extract(frozen,'$.report.publication.student_percent') FROM teaching_reports
               WHERE course=? AND frozen IS NOT NULL LIMIT 1""",(t['course']['id'],)).fetchone()
        require(not fixed or fixed[0]==x.student_percent,'本课程已有教师签批，请沿用已签报告的自评占比。')
    require([q['label'] for q in s['questions']]==[f'L{i+1}' for i in range(len(t['rule']['goals']))]
            and len(s['means'])==len(t['rule']['goals']),'问卷与本班课程目标不对应')
    old=latest(c,s['task'])
    share=dec(x.student_percent)
    require(share==share.quantize(Decimal('0.01')),'自评占比最多保留两位小数')
    if old and old['sid']==sid:
        if t['state']=='survey' or old.get('student_percent')==x.student_percent:return old
        if x.current_id!=old['id']:raise HTTPException(409,'比例已更新，请刷新核对后再发布')
    if x.current_id is not None and (not old or old['id']!=x.current_id):
        raise HTTPException(409,'自评汇总已更新，请刷新后再发布')
    if (old and old['sid'])!=x.current_sid:raise HTTPException(409,'已发布的汇总有变化，请刷新后确认')
    at=db.now()
    p=dict(sid=sid,capacity=s['capacity'],received=s['received'],means=s['means'],at=at)
    if t['state']!='survey':
        p.update(student_percent=float(share),assessment_percent=float(100-share))
    if s.get('scale')==likert.SCALE:
        # 发布后仍只向任课教师和审批人提供班级结果，明细分布由管理员保管。
        p.update(scale=s['scale'],values=s['values'],
                 units=[sum(n*w for n,w in zip(row,likert.UNITS)) for row in s['counts']])
    c.execute('INSERT INTO report_publications(task,survey,summary,publisher,at) VALUES(?,?,?,?,?)',
              (s['task'],sid,dump(p),u['id'],at))
    return latest(c,s['task'])

def register(app):
    @app.get('/api/tasks/{tid}/report-status')
    def status(request:Request,tid:int):
        with db.connect() as c:
            u=db.current(c,request,['teacher'])
            row=c.execute("""SELECT t.state,t.version,COALESCE(e.rev,0) rev,
                 COALESCE((SELECT MAX(id) FROM report_publications WHERE task=t.id),0) pub
                 FROM tasks t LEFT JOIN report_edits e ON t.id=e.task AND t.version=e.version
                 WHERE t.id=? AND t.teacher=?""",(tid,u['id'])).fetchone()
            if not row:raise HTTPException(404,'未找到可访问的教学班')
            import shared_poll
            p=shared_poll.latest(c,tid)
            pub=p['id'] if p else row['pub']
            return dict(state=row['state'],token=f"{tid}.{row['version']}.{row['rev']}.{pub}")

    @app.post('/api/admin/surveys/{sid}/publish')
    def publish(request:Request,sid:int,x:Publication=Publication()):
        with db.connect(True) as c:
            u=db.current(c,request,['admin'])
            return publish_one(c,u,sid,x)

    @app.post('/api/tasks/{tid}/analysis')
    def save(request:Request,tid:int,x:Analysis):
        with db.connect(True) as c:
            u=db.current(c,request,['teacher']);t=db.get_task(c,u,tid)
            import course_runs
            course_runs.no_single(c,tid)
            require(not t['rule'].get('pending'),'请先核定目标规则')
            if t['state']!='draft' or x.version!=t['version'] or x.rev!=t['report']['rev']:
                raise HTTPException(409,'报告已更新或已签名，请先复制未保存的文字，再刷新核对')
            answers=[clean_text(' '.join(v.splitlines()),field,400,True) for field,v in zip(SECTIONS,x.answers)]
            c.execute("""INSERT INTO report_edits(task,version,rev,answers,updated,author) VALUES(?,?,?,?,?,?)
                     ON CONFLICT(task,version) DO UPDATE SET rev=excluded.rev,answers=excluded.answers,
                     updated=excluded.updated,author=excluded.author WHERE frozen IS NULL""",
                     (tid,x.version,x.rev+1,dump(answers),db.now(),u['id']))
            return describe(c,t)

    @app.post('/api/tasks/{tid}/revise')
    def revise(request:Request,tid:int,x:Revision):
        with db.connect(True) as c:
            u=db.current(c,request,['teacher']);t=db.get_task(c,u,tid)
            import course_runs
            course_runs.no_single(c,tid)
            if t['state']!='returned' or t['version']!=x.version:raise HTTPException(409,'只有退回的当前版本可以修改')
            v=x.version+1
            c.execute("UPDATE tasks SET version=?,state='draft',updated=? WHERE id=?",(v,db.now(),tid))
            c.execute('INSERT INTO revisions VALUES(?,?,?)',(tid,v,dump(t['data'])))
            if t['report'] and any(t['report']['answers']):
                c.execute("INSERT INTO report_edits(task,version,rev,answers,updated,author) VALUES(?,?,1,?,?,?)",
                          (tid,v,dump(t['report']['answers']),db.now(),u['id']))
            db.record(c,tid,v,u,'revise','修订报告',f'沿用 V{x.version} 的成绩，三个环节重新签名')
            return db.get_task(c,u,tid)

