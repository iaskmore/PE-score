"""管理员按课程预设问卷、按班发放、整课发布。问卷与成绩只按教学班汇合。"""
from decimal import Decimal
from io import BytesIO
import json
import re
from typing import Literal
from zipfile import ZipFile, ZIP_DEFLATED

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StrictInt

import course_runs
import database as db
import likert
import reports
import surveys
from access import qr_png
from scoring import LIMIT, dec, dump, require


class Approval(BaseModel):
    model_config=ConfigDict(extra='forbid')
    stamp:str
    student_percent:float=Field(gt=0,lt=100,strict=True)

class Start(Approval):
    sharing:Literal['individual','class']
    counts:dict[int,StrictInt]

class Publish(Approval):
    confirm_partial:bool=False
    confirm_replace:bool=False

def plan(c,admin,key,request):
    a=course_runs.lookup(c,admin,key)
    from faculty_access import SIX
    require(db.DEMO and a['code'] not in SIX,'请从全课匿名问卷管理本课。')
    require(a['state'] in course_runs.DRAFT,'签批已开始，不能更改全课问卷。请在学生评价中查阅原汇总。')
    classes=[];versions=set();ratios=set();questions=None;issues=[]
    # 只取人数和教学安排。预设问卷无需学生名册或个人成绩。
    rows=c.execute("""SELECT t.id,t.class_name,t.version,t.rule,t.state,u.name teacher,m.grade,m.expected,
        json_array_length(t.roster) preset,json_extract(t.data,'$.count') graded
        FROM tasks t JOIN course_members m ON t.id=m.task JOIN users u ON t.teacher=u.id
        WHERE m.course=? ORDER BY t.class_name,t.id""",(key,))
    for t in rows:
        tid=t['id']
        rule=json.loads(t['rule'])
        versions.add(rule['version'])
        outline=likert.questions(rule)
        if questions is None:questions=outline
        if outline!=questions:issues.append(t['class_name']+' 的目标与其他班不同，请核对大纲。')
        prev=reports.latest(c,tid)
        s=c.execute("""SELECT * FROM surveys WHERE task=? AND kind='goals' ORDER BY id DESC LIMIT 1""",
                    (tid,)).fetchone()
        # 结束但未回收的轮次永远不作零分。原已发布的问卷仍有效。
        if s and s['closed'] and not s['received']:
            s=surveys.one(c,prev['sid']) if prev else None
        limit=t['preset'] or t['graded'] or t['expected']
        row=dict(task=tid,name=t['class_name'],grade=t['grade'],teacher=t['teacher'],graded=t['graded'],
            limit=limit,capacity=limit,version=t['version'],status='new',received=0,
            current_id=prev['id'] if prev else None,current_sid=prev['sid'] if prev else None)
        if s:
            info=json.loads(s['info'])
            same=bool(prev and s['id']==prev['sid'])
            state='open' if not s['closed'] else 'published' if same else 'closed'
            share=(prev.get('student_percent') if same else None) or info.get('planned_percent') or (prev or {}).get('student_percent',20)
            ratios.add(share)
            row.update(sid=s['id'],sharing=info.get('sharing','individual'),capacity=s['capacity'],
                       received=s['received'],status=state,student_percent=share,replace=bool(prev and not same))
            if not s['closed']:
                if info.get('batch'):row['batch']=info['batch']
                else:row['url']=surveys.url(request,s)
            if info.get('scale')!=likert.SCALE or info['questions']!=outline:
                issues.append(t['class_name']+' 的问卷与当前目标不符，请在学生评价中单独核对。')
            if limit and s['received']>limit:
                issues.append(t['class_name']+' 的有效问卷超过班级人数，请核对。')
        row['locked']=t['state'] in ('included','filed')
        classes.append(row)
    require(classes,'请先配置教学班')
    require(not all(r['locked'] for r in classes),'所有教师均已进入签批或归档，请到学生评价查看已发布的汇总。')
    if len(versions)!=1:issues.append('各班规则版本不同，请先在课程核对中统一版本。')
    data=dict(id=key,title=rule['short'],term=a['term'],code=a['code'],classes=classes,
              questions=questions,issues=issues,pending=bool(rule.get('pending')),
              student_percent=next(iter(ratios)) if len(ratios)==1 else 20,different=len(ratios)>1)
    data['stamp']=db.digest(dump([admin['id'],a['rev'],sorted(versions),data]))
    return data

def checked(c,admin,key,request,x):
    p=plan(c,admin,key,request)
    if x.stamp!=p['stamp']:raise HTTPException(409,'班级配置或回收进度已更新，请刷新后重新核对。')
    require(not p['issues'],'请先处理问卷与课程配置的差异。')
    share=dec(x.student_percent)
    require(share==share.quantize(Decimal('0.01')),'自评比例最多保留两位小数。')
    return p

def register(app,download):
    path='/api/admin/course-surveys/{key}'

    @app.get(path)
    def inspect(key:int,request:Request):
        with db.connect() as c:
            return plan(c,db.current(c,request,['admin']),key,request)

    @app.post(path+'/start')
    def start(key:int,x:Start,request:Request):
        with db.connect(True) as c:
            admin=db.current(c,request,['admin'])
            p=checked(c,admin,key,request,x)
            todo={r['task']:r for r in p['classes'] if r['status']=='new'}
            require(todo and x.counts.keys()==todo.keys(),'请为所有待发班级确认参与人数。已有问卷无需重复发起。')
            for tid,r in todo.items():
                count=x.counts[tid]
                require(1<=count<=(r['limit'] or LIMIT),r['name']+' 的参与人数应在 1 至 '+str(r['limit'] or LIMIT)+' 之间。')
                surveys.launch(c,admin,surveys.Launch(task_id=tid,kind='goals',count=count),
                               sharing=x.sharing,planned_percent=x.student_percent)
            return plan(c,admin,key,request)

    @app.post(path+'/publish')
    def publish(key:int,x:Publish,request:Request):
        with db.connect(True) as c:
            admin=db.current(c,request,['admin'])
            p=checked(c,admin,key,request,x)
            rows=p['classes']
            require(not any(r.get('batch') for r in rows),'有班级在填写学期自评，请先到“一班一码”统一结束。')
            require(all(r['received']>0 for r in rows),'每个教学班至少需有一份有效问卷。请勿将缺失问卷记为零。')
            require(x.confirm_partial or not any(r['status']=='open' and r['received']<r['capacity'] for r in rows),
                    '仍有问卷未收齐，请核对回收数后确认提前结束。')
            require(x.confirm_replace or not any(r.get('replace') or r['status']=='published' and
                    r['student_percent']!=x.student_percent for r in rows),'请确认本次将更新已发布的自评汇总或比例。')
            for r in rows:
                if r['locked']:
                    require(r['status']=='published' and r['student_percent']==x.student_percent,'已有教师报告进入签批，须沿用其已发布的比例。')
                    continue
                if r['status']=='open':surveys.close_one(c,admin,r['sid'])
                reports.publish_one(c,admin,r['sid'],reports.Publication(current_sid=r['current_sid'],
                    current_id=r['current_id'],student_percent=x.student_percent))
            return plan(c,admin,key,request)

    @app.get(path+'/pack')
    def pack(key:int,request:Request):
        with db.connect() as c:
            admin=db.current(c,request,['admin'])
            p=plan(c,admin,key,request)
            entries=[]
            for r in p['classes']:
                if r['status']!='open' or r.get('batch'):continue
                codes=[]
                if r['sharing']=='individual':
                    codes=[z[0] for z in c.execute('SELECT code FROM survey_passes WHERE survey=? ORDER BY rowid',(r['sid'],))]
                entries.append((r,surveys.describe(surveys.one(c,r['sid'])),codes))
        require(entries,'当前没有收集中的问卷。')
        out=BytesIO()
        clean=lambda s:re.sub(r'[\\/:*?"<>|\x00-\x1f]','_',s).strip('. ')
        with ZipFile(out,'w',ZIP_DEFLATED) as z:
            for r,s,codes in entries:
                prefix=clean(p['title']+'_'+r['name'])+'_S'+str(s['id'])+'/'
                if r['sharing']=='class':
                    z.writestr(prefix+'班级二维码.png',qr_png(r['url']))
                    text=(p['term']+'《'+p['title']+'》'+r['name']+' · 课程目标匿名自评\n'
                          '请本班同学各填写一次，无需登录或填写姓名、学号。请勿转发到班外。\n'+r['url'])
                    z.writestr(prefix+'班级邀请.txt',text.encode('utf-8-sig'))
                else:
                    z.writestr(prefix+'个人链接_逐人发送请勿群发.xlsx',surveys.codebook(s,codes,r['url']))
        return download(out.getvalue(),clean(p['title'])+'_匿名自评分发材料_仅管理员.zip')
