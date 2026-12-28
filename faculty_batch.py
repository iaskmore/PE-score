"""按学年汇总实际授课记录。空白成绩表和管理员凭证表分开生成。"""
from collections import defaultdict
from datetime import datetime
from io import BytesIO
from typing import Literal
from zipfile import ZipFile, ZIP_DEFLATED
import json, re

from fastapi import HTTPException, Request
from pydantic import Field, StrictInt
import xlsxwriter

import database as db
import faculty_access as auth
from course_books import personal_blank, safe_name
from scoring import dump, require

BASE='/api/admin/teacher-exports'

class Scope(auth.Strict):
    key:str=Field(min_length=1,max_length=240)
    revision:str=Field(min_length=64,max_length=64)

class TemplateScope(Scope):
    teacher:StrictInt|None=None

class Batch(Scope):
    year:StrictInt
    mode:Literal['issue','resend']
    ids:list[StrictInt]=Field(min_length=1,max_length=500)
    confirmed:Literal[True]

def term_year(term):
    start=re.match(r'^\s*((?:19|20)\d{2})(?!\d)',term)
    return int(start[1]) if start else None

def status(row,year):
    if row['key_year'] is None:return 'issue','首次签发'
    if not row['enabled']:return 'skip','已撤销'
    if row['failures']>=auth.LIMIT:return 'skip','已冻结'
    if row['key_year']!=year:return 'issue','续发年度码'
    if not row['has_tag']:return 'issue','旧版待换码'
    return 'resend','已发年度码'
def load(c):
    # 不查询姓名学号名册、成绩、签名图或凭证明文。多角色人员只按实际授课关系计入。
    sql=f"""SELECT t.id,t.uid,t.version,t.state,t.teacher,t.code,t.term,t.class_name,t.rule,
        m.course AS run,m.grade,m.expected,u.name AS teacher_name,u.username,
        k.year AS key_year,k.pin IS NOT NULL AS enabled,k.code_tag IS NOT NULL AS has_tag,
        k.failures,k.card_box IS NOT NULL AS has_card,(SELECT max(id) FROM staff_log WHERE uid=u.id AND action!='登录') AS seq
        FROM tasks t JOIN course_members m ON m.task=t.id JOIN users u ON t.teacher=u.id
        JOIN user_roles r ON r.user_id=u.id AND r.role='teacher'
        LEFT JOIN staff_keys k ON k.uid=u.id
        WHERE u.active=1 AND t.state!='survey' AND (? OR t.code IN ({','.join('?'*len(auth.SIX))}))
        ORDER BY t.term,t.teacher,t.id"""
    groups=defaultdict(list)
    for row in c.execute(sql,(not db.DEMO,*auth.SIX)):
        t=dict(row)
        t['rule']=json.loads(t['rule'])
        t['title']=t['rule']['short']
        t['course']=dict(grade=t.pop('grade'),expected=t.pop('expected'))
        groups['term-'+t['term']].append(t)
        year=term_year(t['term'])
        if year:groups['year-'+str(year)].append(t)
    return groups

def describe(key,rows):
    year=term_year(rows[0]['term'])
    label=f'{year}–{year+1} 学年 · 全学年' if key.startswith('year-') else rows[0]['term']
    current=auth.school_year()
    people={}; lessons={}; records=[]; live=set()
    for t in rows:
        uid=t['teacher']
        if t['state'] not in ('filed','archived'):live.add(uid)
        if uid not in people:
            mode,state=status(t,current)
            eligible=year in (None,current) and mode=='resend' and bool(t['has_card'])
            if mode=='resend' and not t['has_card']:state='旧授权待补卡'
            people[uid]=dict(card_ready=eligible,id=uid,name=t['teacher_name'],number=t['username'],courses=[],
                             mode=mode,state=state,temporary=bool(re.fullmatch(r'pe26t\d+',t['username'])))
        p=people[uid]
        pair=(uid,t['run'])
        if pair not in lessons:
            lessons[pair]=dict(term=t['term'],title=t['title'],classes=[])
            p['courses'].append(lessons[pair])
        group=t['course']['grade']
        lessons[pair]['classes'].append(' '.join(filter(None,[group,t['class_name']])))
        records.append((t['id'],t['run'],t['version'],t['state'],t['seq'],t['course']['expected']))
    members=list(people.values())
    for p in members:
        if p['id'] not in live:p.update(mode='skip',state='已归档')
    info=dict(key=key,label=label,year=year,people=members,files=len(lessons),
              courses=len({t['code'] for t in rows}),terms=len({t['term'] for t in rows}),
              allow_issue=year in (None,current) and bool(live))
    info['revision']=db.digest(dump([current,info,records,db.PUBLIC_URL]))
    return info

def resolve(c,req):
    rows=load(c).get(req.key)
    if not rows:raise HTTPException(409,'本期排课已改变，请刷新后重选。')
    group=describe(req.key,rows)
    if req.revision!=group['revision']:
        raise HTTPException(409,'排课或授权状态已更新，请刷新后重新核对。')
    return group,rows

def templates(group,rows,teacher=None):
    batches=defaultdict(list)
    for t in rows:
        if teacher is None or t['teacher']==teacher:batches[t['teacher'],t['run']].append(t)
    require(batches,'该教师在所选学年或学期没有授课班级。')
    if teacher is not None and len(batches)==1:
        return personal_blank(next(iter(batches.values())))
    stream=BytesIO()
    used=set()
    with ZipFile(stream,'w',ZIP_DEFLATED) as z:
        for tasks in batches.values():
            raw,name=personal_blank(tasks)
            if group['terms']>1:
                term=safe_name(tasks[0]['term']) or '学期'
                name=term+'/'+name
            stem=name[:-5]
            index=1
            while name.casefold() in used:
                index+=1
                name=stem+f'-{index}.xlsx'
            used.add(name.casefold())
            z.writestr(name,raw)
    recipient=next(iter(batches.values()))[0]['teacher_name'] if teacher is not None else f"{len(group['people'])}人"
    return stream.getvalue(),safe_name(group['label']+'_教师成绩模板_'+recipient)+'.zip'

def key_book(group,issued):
    """校园 Python 服务在内存中生成单次响应。所有凭证、工号均用原始文本写入。"""
    buf=BytesIO()
    with xlsxwriter.Workbook(buf,{'in_memory':True,'strings_to_urls':False,'strings_to_formulas':False}) as book:
        sheet=book.add_worksheet('教师授权')
        sheet.hide_gridlines(2)
        sheet.freeze_panes(4,2)
        sheet.set_landscape();sheet.set_paper(9);sheet.fit_to_pages(1,0)
        sheet.set_margins(.25,.25,.45,.4);sheet.repeat_rows(0,3)
        sheet.set_footer('&L管理员专用，请逐人发送个人凭证&R&P / &N')
        def fmt(bg,fg,bold=False,size=11,align='left',**kw):
            return book.add_format(dict(font_name='Microsoft YaHei',font_size=size,font_color=fg,bg_color=bg,
                bold=bold,valign='vcenter',align=align,indent=int(align=='left'),**kw))
        for j,width in enumerate([15,16,24,33,16,22,15]):
            sheet.set_column(j,j,width)
        head='模拟练习' if db.DEMO else '管理员专用'
        sheet.merge_range('A1:G1',head+'    /    教师年度码',fmt('#113B4B','#FFFFFF',True,16))
        sheet.set_row(0,35)
        temp='    ·    pe26t 开头为临时工号' if any(p['temporary'] for p,k in issued) else ''
        sheet.merge_range('A2:G2',f"{group['label']}    ·    本次 {len(issued)} 人    ·    签发于 {db.now()}（北京时间）"+temp,
                          fmt('#E7F3F1','#0B544F',True,10,text_wrap=True))
        sheet.set_row(1,30)
        sheet.merge_range('A3:G3','请单独发送本人四位年度码。首次及换设备登录均只需年度码，换发后原码立即失效。请勿转发整表。',
                          fmt('#FFF2D9','#854800',False,10,text_wrap=True))
        sheet.set_row(2,27)
        headers=['教师姓名','工号','任教课程','教学班','四位年度码','有效期至（北京时间）','发放记录']
        sheet.write_row(3,0,headers,fmt('#087466','#FFFFFF',True,11,'center'))
        sheet.set_row(3,29)
        sheet.autofilter(3,0,3+len(issued),6)
        basic=[fmt(bg,'#183C50',num_format='@',text_wrap=True) for bg in ('#FFFFFF','#EFF6FA')]
        pin=fmt('#FFF3D5','#743C00',True,14,'center',num_format='@')
        token=book.add_format({
            'font_name':'Consolas','font_size':11,'font_color':'#0A5546','bg_color':'#E8F6F1',
            'align':'center','valign':'vcenter','num_format':'@'})
        for i,(p,k) in enumerate(issued,4):
            titles=[];classes=[];lines=0
            for course in p['courses']:
                titles.append(course['title'])
                names=course['classes']
                matches=[re.fullmatch(r'(.*?)体育教育\s*(\d+)\s*班',name) for name in names]
                if all(matches) and len({m[1] for m in matches})==1:
                    text=matches[0][1]+'、'.join(str(n) for n in sorted(int(m[2]) for m in matches))+'班'
                else:text='、'.join(names)
                if group['terms']>1:text=course['term']+'\n'+text
                classes.append(text)
                lines+=sum(1+len(line)//14 for line in text.splitlines())
            until=datetime.fromtimestamp(auth.end(k['year'])-1,auth.TZ).strftime('%Y-%m-%d %H:%M:%S')
            vals=[p['name'],p['number'],'\n'.join(titles),'\n'.join(classes),k['pin'],until,'待发放']
            sheet.set_row(i,min(405,max(30,lines*16+8)))
            for j,v in enumerate(vals):
                sheet.write_string(i,j,v,pin if j==4 else token if j==5 else basic[i%2])
        sheet.data_validation(4,6,3+len(issued),6,dict(validate='list',source=['待发放','已发放','已确认']))
    return buf.getvalue()

def card_url():
    # 只采用部署配置，禁止将来访请求头当作登录卡地址。
    from urllib.parse import urlsplit
    url=db.PUBLIC_URL
    parts=urlsplit(url)
    if (parts.scheme!='https' or not parts.hostname or parts.hostname in ('localhost','127.0.0.1','::1')
            or parts.username or parts.password or parts.query or parts.fragment or parts.path not in ('','/')):
        return ''
    return url.rstrip('/')+'/'


def register(app,download):
    from login_cards import export_cards

    @app.post(BASE+'/cards')
    def cards(request:Request,x:TemplateScope):
        return export_cards(request,x,download)

    @app.get(BASE)
    def overview(request:Request):
        with db.connect() as c:
            db.current(c,request,['admin'])
            groups=[describe(key,rows) for key,rows in load(c).items()]
        groups.sort(key=lambda g:(g['year']==auth.school_year(),g['year'] or 0,
                                  '学年码试用' in g['label'],g['key'].startswith('year-'),g['label']),reverse=True)
        return dict(year=auth.school_year(),groups=groups,card_url=card_url())

    @app.post(BASE+'/templates')
    def export_templates(request:Request,x:TemplateScope):
        with db.connect() as c:
            db.current(c,request,['admin'])
            group,rows=resolve(c,x)
        return download(*templates(group,rows,x.teacher))

    @app.post(BASE+'/keys')
    def export_keys(request:Request,x:Batch):
        with db.connect(True) as c:
            u=db.current(c,request,['admin'])
            group,_=resolve(c,x)
            require(x.year==auth.school_year() and group['allow_issue'],'请在当前学年的有效开课记录中签发。')
            allowed={p['id']:p for p in group['people'] if p['mode']==x.mode}
            require(len(set(x.ids))==len(x.ids) and set(x.ids)<=allowed.keys(),'请选择本期可签发的任课教师。')
            issued=[];used=set()
            for uid in x.ids:
                key=auth.issue(c,uid,u,'issue',used=used)
                require(key['year']==x.year,'学年已变化，请刷新。')
                issued.append((allowed[uid],key))
            # 导出失败时回滚全部签发，避免凭证已经失效却没有新表。
            raw=key_book(group,issued)
            return download(raw,f'管理员专用_教师授权_{x.year}学年_{len(issued)}人.xlsx')
