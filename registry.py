"""把学院的核定记录与原大纲分开存放。每个教学班固定一份可追溯的规则。"""
from copy import deepcopy
from decimal import Decimal
import json
from fastapi import HTTPException,Request
from pydantic import BaseModel,ConfigDict,Field,StrictBool,StrictFloat
from scoring import CAT,STEPS,require,clean_text,dump,dec,compute

STATIONS=['站1 包扎','站2 心率','站3 心肺复苏','站4 柔韧性']
OPTIONS={
 'basket_core':{'rows':'核对必修篮球 L4 的三项权重'},
 'basket':{'rows':'按核定的 L1、L5 权重计算，四项采用各环节得分率'},
 'wushu':{'rows':'补入 L5 四项权重','extra':'另采 L5 组织与执裁百分制考核分'},
 'gym':{'names':'按列名，第二列为运动技能，第三列为教学技能','points':'按分值，第二列为教学技能，第三列为运动技能'},
 'visit':{'class_meeting':'采用班会课观察量表（班主任工作见习）','lesson':'采用学科课堂观察量表（课堂教学见习）'},
 'law':{'exam':'达成表第三列使用闭卷考试分','paper':'达成表第三列另录课程论文分，个人总评仍使用闭卷考试'},
 'practice1':{'converted':'按学院已核定的两项层级换算分计算，保留换算依据'},
 'practice2':{'record':'另录教务已核定的个人百分制总评，不参与目标计算'},
 'health':{'rates':'按行分值确定目标权重，各目标共用环节得分率','separate':'按行分值确定目标权重，另录按 25、10、6、42、17 分分项批阅后的目标得分率'},
 'volley':{'extra':'按达成表另录四项独立成绩','map':'采用学院核定的六项转四项换算表'},
 'swim':{'extra':'按达成表另录三项独立成绩','map':'采用学院核定的四项转三项换算表'}
}

class Resolution(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
    revision:int=Field(ge=0,strict=True)
    mode:str
    reference:str=Field(max_length=180)
    rows:list[list[StrictFloat]]=Field(default_factory=list,max_length=4)
    record:StrictBool=False
    approved:StrictBool=False
    strengths:list[str]=Field(default_factory=list,max_length=3)

class ApplyRule(BaseModel):
    model_config=ConfigDict(extra='forbid')
    revision:int
    version:int
    old_rule:str

def init(c):
    c.execute("""CREATE TABLE IF NOT EXISTS course_decisions(
      id INTEGER PRIMARY KEY,code TEXT NOT NULL,decision TEXT NOT NULL,
      author INTEGER NOT NULL REFERENCES users(id),name TEXT NOT NULL,at TEXT NOT NULL)""")
    c.execute("CREATE INDEX IF NOT EXISTS decision_code ON course_decisions(code,id)")
    c.execute("""CREATE TABLE IF NOT EXISTS class_rules(
      task INTEGER NOT NULL REFERENCES tasks(id),version INTEGER NOT NULL,
      previous_rule TEXT NOT NULL,previous_data TEXT,author INTEGER NOT NULL REFERENCES users(id),
      at TEXT NOT NULL,PRIMARY KEY(task,version))""")

def latest(c,code):
    row=c.execute("SELECT * FROM course_decisions WHERE code=? ORDER BY id DESC LIMIT 1",(code,)).fetchone()
    return unpack(row) if row else None

def unpack(row):
    return dict(json.loads(row['decision']),rev=row['id'],name=row['name'],at=row['at'])

def checkrow(row,n):
    require(len(row)==n and all(0<=v<=100 and dec(v)==dec(v).quantize(Decimal('.01')) for v in row)
            and sum(map(dec,row))==100,'每行必须填齐 0 至 100 的权重，最多两位小数，合计 100%')
    return list(row)

def separate(r,fields,rows):
    n=len(r['fields'])
    r['fields'].extend(fields)
    r['grade'].extend([0]*len(fields))
    r['mat']=[[0]*n+list(v) for v in rows]

def identity(n):
    return [[100 if i==j else 0 for i in range(n)] for j in range(n)]

def more(r,name):
    r['fields'].append(name);r['grade'].append(0)
    for row in r['mat']:
        if row is not None:row.append(0)

REVIEW_OPTIONS={
    'school':{'l3':'4.2 教学技能归 L3','l2':'4.2 教学技能归 L2'},
    'psych':{'reflection':'L2、L4 均用 10.1 反思能力','professional':'L2、L4 均用 10.2 专业发展',
             'l2':'L2 用 10.1，L4 用 10.2','l4':'L2 用 10.2，L4 用 10.1'},
    'track':{'levels':'补充 L5 的 11.1 支撑强度'},
    'football1':{'by_major':'按毕业要求分组，2 和 11 均为 M','levels':'分别登记 L1 的三个支撑强度'},
    'football2':{'matrix':'L4 采用第四节的 5.1、8.2','text':'L4 仅采用第三节的 4.1','both':'L4 同时保留 4.1、5.1、8.2'},
    'ping4':{'single':'L3 仅列 9.2 交流借鉴','double':'L3 同时列 9.2、10.3'},
    'basket123':{'shared':'按本课达成表共用四项环节得分率','independent':'按分目标评分表另录 L1 至 L5 考核分，满分各 100'},
    'training':{'matrix':'四个目标均按第七节（三）原矩阵计算','reweight':'遵循（一）的对应关系，核定 L2、L3、L4 各行比例'},
    'swim4':{'formula':'课堂、理论、数字化、技术采用 10%、25%、10%、55%','items':'课堂、理论、数字化、技术采用 10%、20%、10%、60%'},
    'fitness':{'merged':'L2、L3、L5 均取实验综合得分率',
               'equipment':'L2、L3 取设备操作，L5 取救护',
               'mixed':'L2 取设备操作，L3 取实验综合得分率，L5 取救护',
               'data':'L2 取设备操作，L3 另录数据采集与质控成绩，L5 取救护'}
}
TRAINING_ZEROS=[0,1,1]
# 归属变化时，原行的支撑强度未必能沿用。只接受与新归属相符的书面补录。
INDICATOR_LEVELS={
    'school':{'l3':['L3 · 4.2 教学技能']},
    'psych':{'reflection':['L2 · 10.1 反思能力','L4 · 10.1 反思能力'],
             'l2':['L2 · 10.1 反思能力'],'l4':['L4 · 10.1 反思能力']},
    'football2':{'text':['L4 · 4.1 基本技能'],'both':['L4 · 4.1 基本技能']},
}

def review_rule(base,decision):
    """只应用明确登记的决议。大纲中的原始列、指标与待核说明可追溯。"""
    r=deepcopy(base);v=r['review'];kind=v['kind']
    if not decision:return r
    d=decision;mode=d['mode'];rows=d.get('rows',[]);strengths=d.get('strengths',[])
    options=REVIEW_OPTIONS.get(kind,{})
    r.update(revision=d.get('rev',0),version='2026.3.'+str(d.get('rev',0)))
    require(not d.get('record') and options,'该课无需登记此项')
    require(not rows or mode=='reweight','本办法不能另填权重')
    additions=INDICATOR_LEVELS.get(kind,{}).get(mode,[])
    if additions:
        require(not strengths or (len(strengths)==len(additions) and all(h in ('','H','M','L') for h in strengths)),
                '请对照变更后的每个指标选择强度，无依据请留空')
    else:require(not strengths or mode=='levels','本办法无需填写支撑强度')
    if mode=='base':return r
    require(mode in options,'不适用于此课程的核定办法')
    detail=options[mode]
    if mode=='levels':
        require(len(strengths)==len(v['levels']) and all(k in ['H','M','L'] for k in strengths),'请逐项核对 H、M、L')
        ids=['11.1'] if kind=='track' else ['2.1','2.3','11.2']
        r['links'][4 if kind=='track' else 0]=[[[k],[h]] for k,h in zip(ids,strengths)]
        detail+='（'+'、'.join(f'{k} {h}' for k,h in zip(ids,strengths))+'）'
    elif kind=='school' and mode=='l3':
        r['links'][1]=[[['3.1'],['M']]]
        r['links'][2].insert(0,[['4.2'],[]])
    elif kind=='psych':
        for n in (2,4):
            if mode in ('reflection','l'+str(n)):
                r['links'][n-1][-1]=[['10.1'],[]]
    elif kind=='football2':
        if mode=='text':r['links'][3]=[[['4.1'],[]]]
        if mode=='both':r['links'][3].insert(0,[['4.1'],[]])
    elif kind=='ping4' and mode=='single':
        r['links'][2]=[[['9.2'],['M']]]
    elif kind=='basket123' and mode=='independent':
        separate(r,[f'L{j+1} 分项考核分' for j in range(5)],identity(5))
        r['detail']+=' L1 至 L5 由获核准的题组评分表提供，各项满分 100，不含学生五级自评。'
    elif kind=='training' and mode=='reweight':
        require(len(rows)==3,'请完整填写 L2 至 L4')
        for i,(row,zero) in enumerate(zip(rows,TRAINING_ZEROS),1):
            checkrow(row,4)
            require(row[zero]==0 and all(v>0 for j,v in enumerate(row) if j!=zero),
                    '按（一）L2 平时、L3 和 L4 期中为 0，其余支撑项应大于 0')
            r['mat'][i]=list(row)
    elif kind=='swim4' and mode=='items':
        r['grade']=[10,20,10,60]
        r['fields'][3]='运动技术考核（30＋20＋10）'
        r['detail']+=' 技术模块按主项 30、200 米个人混合泳 20、教学展示 10 计分。'
        r['breakdown']=[[[f,w]] for f,w in zip(r['fields'][:3],r['grade'][:3])]+[
                [['主项',30],['200米个人混合泳',20],['游泳教学技能展示',10]]]
    elif kind=='fitness' and mode!='merged':
        r['mat'][1][1:3]=[60,0];r['mat'][4][1:3]=[0,60]
        if mode=='equipment':r['mat'][2][1:3]=[40,0]
        if mode=='data':
            more(r,'数据采集与质量控制')
            r['mat'][2][1:3]=[0,0];r['mat'][2][-1]=40
    if v['group'] in ('指标归属','支撑强度'):r['linknote']=''
    if additions:
        parts=[]
        for label,h in zip(additions,strengths or ['']*len(additions)):
            target,_,key,_=label.split()
            new_row=r['links'][int(target[1:])-1]
            link=next(entry for entry in new_row if entry[0]==[key])
            link[1]=[h] if h else []
            parts.append(f"{target} 的 {key} "+(h or '暂缺'))
        detail+='。支撑强度为'+'、'.join(parts)
    r['notice']=detail+'。核定依据为'+d['reference']+'。'
    r['decision']={**d,'description':detail}
    require(len(r['fields'])==len(r['grade']) and sum(r['grade'])==100,'总评权重异常')
    require(len(r['mat'])==len(r['goals'])==len(r['links']) and all(
        len(w)==len(r['fields']) and sum(map(dec,w))==100 for w in r['mat']),'达成表权重异常')
    return r

def applicable(code):
    base=CAT.get(code,{})
    return bool(base.get('audit') or base.get('review'))

def needs_check(r):
    if r.get('review'):
        return r['review']['group'] in ('考核口径','指标归属') and not r.get('decision')
    return bool(r.get('notice') and not r.get('audit'))



def build(base,decision=None):
    if base.get('review'):return review_rule(base,decision)
    require(not (decision or {}).get('strengths'),'请勿附加支撑强度')
    if not base.get('audit'):return base
    r=deepcopy(base)
    a=r['audit'];kind=a['kind'];m=len(r['goals'])
    d=decision or {}
    mode=d.get('mode','base');rows=d.get('rows',[])
    r.update(available=True,revision=d.get('rev',0),source_version=base['version'],
             version='2026.2.'+str(d.get('rev',0)),no_total=kind.startswith('practice'),
             pending=mode=='base' and kind!='practice2')
    if kind=='health':
        r['fields']=r['fields'][:3]+STATIONS+r['fields'][4:]
        r['grade']=[5,10,15,5,5,5,5,50]
        r['stations']=[3,4,5,6]
    if kind=='practice1' and mode=='base':
        r.update(fields=r['fields'][:1],mat=[[100],None])
    if r['no_total']:r['grade']=[0]*len(r['fields'])
    if mode=='base':
        if r['pending']:
            r['mat']=[r['mat'][i] if i+1 in a['ready'] else None for i in range(m)]
        r['notice']=a['issue']
    else:
        require(mode in OPTIONS[kind],'该选项不适用于本课程')
        needed=0
        if mode=='rows':needed=2 if kind=='basket' else 1
        if mode=='map':needed=len(a['targets'])
        require(len(rows)==needed,'请按本课程的要求提交完整的核定矩阵')
        for row in rows:checkrow(row,len(r['fields']))
        if kind=='basket_core':
            require(rows[0][-1]==0,'必修篮球的技术考核仅对应 L1 和 L3，L4 的技术列应为 0')
            r['mat'][3]=rows[0]
        elif kind=='basket':
            r['mat'][0],r['mat'][4]=rows
        elif kind=='wushu':
            if mode=='rows':r['mat'].append(rows[0])
            else:
                more(r,'L5 组织与执裁');r['mat'].append([0,0,0,0,100])
        elif kind=='gym' and mode=='names':
            for row in r['mat']:row[1],row[2]=row[2],row[1]
        elif kind=='law' and mode=='paper':
            more(r,'达成·课程论文')
            for row in r['mat']:row[2],row[3]=0,row[2]
        elif kind=='visit':
            r['mat'][2]=identity(5)[3 if mode=='class_meeting' else 2]
        elif kind in ('swim','volley'):
            if mode=='extra':
                separate(r,['达成·'+s for s in a['targets']],r['mat'])
            else:
                r['mat']=[[float(sum(dec(v)*dec(row[j]) for v,row in zip(goal,rows))/100)
                    for j in range(len(r['fields']))] for goal in r['mat']]
                r['mapping']=rows
        elif kind=='health':
            r['goals']=[25,10,6,42,17]
            if mode=='rates':
                raw=[[x or 0 for x in row] for row in r['mat']]
                units=[row[:3]+[row[3]/4]*4+row[4:] for row in raw]
                r['units']=units
                r['mat']=[[float(dec(x)*100/dec(w)) for x in row] for row,w in zip(units,r['goals'])]
            else:separate(r,['L'+str(i+1)+' 考核得分率' for i in range(m)],identity(m))
        require(not d.get('record') or kind=='practice1','本课程无此总评选项')
        if kind=='practice2' or d.get('record'):
            more(r,'已核准个人总评');r['grade'][-1]=100
            r.update(no_total=False,recorded=True)
        description=OPTIONS[kind][mode]+('。另录教务核定个人总评' if d.get('record') else '')
        if kind=='basket_core':
            description='必修篮球 L4 按课堂、理论、技术分别取 '+'、'.join(f'{v:g}%' for v in rows[0])
        r['decision']={**d,'description':description}
        r['notice']=description+'。核定依据为'+d['reference']+'。'
        if kind=='basket_core' and d['reference'].startswith('联测试算'):
            r['notice']=description+'。只用于联测试算。大纲原行合计 90%，正式权重待学院核定。'
    if r['no_total']:r['detail']+=' 本版仅分析目标，不推算个人课程总评。'
    if kind=='health' and r['pending']:r['goals']=[None]*m
    if r['pending']:r['notice']+=' 待核项不按零分处理，暂不生成全课综合值或提交签批。'
    n=len(r['fields'])
    require(len(r['grade'])==n and (r['no_total'] or sum(r['grade'])==100),'总评权重异常')
    require(len(r['mat'])==m and all(row is None and r['pending'] or
            row is not None and len(row)==n and abs(sum(dec(x) for x in row)-100)<Decimal('1e-10') for row in r['mat']),'目标权重异常')
    if not r['pending']:require(sum(r['goals'])==100,'课程目标权重不完整')
    return r

def current(c,code):
    base=CAT.get(code)
    require(base,'未找到课程')
    return build(base,latest(c,code)) if applicable(code) else base

def catalog(c):
    result=[]
    for code,base in CAT.items():
        r=current(c,code)
        data={k:r.get(k) for k in ('code','title','short','available','notice','page','fields','grade','goals','mat','linknote','pending','no_total','revision','decision','audit','review','detail')}
        if r.get('audit'):
            data.update(options=OPTIONS[r['audit']['kind']],raw_mat=base['mat'],raw_fields=base['fields'],
                        raw_grade=base['grade'],raw_goals=base['goals'],links=base['links'])
        if r.get('review'):
            v=r['review']
            data.update(options=REVIEW_OPTIONS.get(v['kind'],{}),raw_mat=v.get('original_mat',base['mat']),
                        raw_fields=v.get('original_fields',base['fields']),raw_grade=v.get('original_grade',base['grade']),
                        raw_goals=base['goals'],links=r['links'],needs_check=needs_check(r),
                        indicator_levels=INDICATOR_LEVELS.get(v['kind'],{}))
        result.append(data)
    return result

def carried(c,t):
    if t['state']!='empty' or not t['version']:return None
    rec=c.execute('SELECT previous_data,previous_rule FROM class_rules WHERE task=? AND version=?',(t['id'],t['version'])).fetchone()
    if not rec or not rec[0]:return None
    old=json.loads(rec[1])['fields']
    return [dict(sid=s['sid'],name=s['name'],values=[s['values'][old.index(f)] if f in old else None
             for f in t['rule']['fields']]) for s in json.loads(rec[0])['rows']]

def register(app):
    import database as db
    @app.get('/api/admin/rules/{code}')
    def history(request:Request,code:str):
        with db.connect() as c:
            db.current(c,request,['admin'])
            return [unpack(row) for row in c.execute('SELECT * FROM course_decisions WHERE code=? ORDER BY id DESC',(code,))]

    @app.post('/api/admin/rules/{code}')
    def decide(request:Request,code:str,x:Resolution):
        with db.connect(True) as c:
            u=db.current(c,request,['admin']);base=CAT.get(code)
            require(applicable(code),'该课程不在待核清单中')
            old=latest(c,code)
            if x.revision!=(old or {}).get('rev',0):raise HTTPException(409,'已有更新，请刷新后再核定')
            require(x.approved,'请核对学院依据后再登记')
            ref=clean_text(x.reference,'学院依据',180)
            require(len(ref)>=4,'请输入可追溯的学院文件或会议记录')
            if x.mode=='base':require(old and not x.rows and not x.record,'请核对原有核定记录')
            d=dict(mode=x.mode,reference=ref,record=x.record,rows=x.rows,strengths=x.strengths)
            build(base,d)
            c.execute('INSERT INTO course_decisions(code,decision,author,name,at) VALUES(?,?,?,?,?)',
                      (code,dump(d),u['id'],u['name'],db.now()))
            return latest(c,code)

    @app.post('/api/admin/tasks/{tid}/apply-rule')
    def apply(request:Request,tid:int,x:ApplyRule):
        with db.connect(True) as c:
            u=db.current(c,request,['admin']);t=db.get_task(c,u,tid)
            if (t['state'] not in ('empty','draft') or t['version']!=x.version
                    or t['rule']['version']!=x.old_rule):
                raise HTTPException(409,'本班已签批或有更新，请刷新核对')
            require(applicable(t['code']) and not t['report']['frozen'],'该任务不能更新规则')
            r=current(c,t['code'])
            require(r.get('revision')==x.revision and r['version']!=x.old_rule,'请重新核对当前生效的规则版本')
            require(not r.get('pending') or (not t['data'] and not carried(c,t)),'已有成绩的班级不能切回待核状态')

            prior=t['data'];previous=t['rule']
            if not prior:
                cache=c.execute('SELECT previous_rule,previous_data FROM class_rules WHERE task=? AND version=?',(tid,t['version'])).fetchone()
                if cache and cache[1]:previous=json.loads(cache[0]);prior=json.loads(cache[1])
            data=None
            if prior and previous['fields']==r['fields']:
                data=compute(prior['rows'],r)
                data['teaching']=prior.get('teaching',{})
            v=t['version']+1
            c.execute('INSERT INTO class_rules VALUES(?,?,?,?,?,?)',(tid,v,dump(previous),dump(prior) if prior else None,u['id'],db.now()))
            c.execute('UPDATE tasks SET rule=?,version=?,state=?,data=?,updated=? WHERE id=?',
                      (dump(r),v,'draft' if data else 'empty',dump(data) if data else None,db.now(),tid))
            if data:c.execute('INSERT INTO revisions VALUES(?,?,?)',(tid,v,dump(data)))
            if t['report']['rev']:
                c.execute('''INSERT INTO report_edits(task,version,rev,answers,updated,author)
                    SELECT task,?,rev,answers,updated,author FROM report_edits WHERE task=? AND version=? AND frozen IS NULL''',
                    (v,tid,t['version']))
            db.record(c,tid,v,u,'rule','更新课程规则',r['version']+('，成绩已复算' if data else '，请下载本版模板'))
            from server import admin_view
            return admin_view(u,db.get_task(c,u,tid))

