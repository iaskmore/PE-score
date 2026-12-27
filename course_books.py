"""一门课、一个学期、一个工作簿。班级的规则和签批状态由服务器确定。"""
from io import BytesIO
from functools import lru_cache
from hashlib import sha256
from zipfile import ZipFile,ZIP_DEFLATED
import re
from fastapi import Form,Request,UploadFile,HTTPException
from pydantic import BaseModel,Field,StrictInt
import xlsxwriter
import database as db
import registry
import reports
from faculty_access import SIX
from scoring import CAT,HOME,LIMIT,compute,dump,require,validated_excel,read_scores

TAG='PE-COURSE-02'
PREVIOUS='PE-COURSE-01'
GENERIC='OFFLINE'
PLACEHOLDERS=('班级 1','班级 2')
ACTIVE=('empty','draft','returned')
MAX_BYTES=5*1024*1024

def safe_name(v):
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]','_',v).strip('. ') or '课程'

def tab_name(name,used):
    name=re.sub(r"[\[\]\\/*?:\x00-\x1f]","·",name).strip(" '") or '教学班'
    suffix=''
    while True:
        title=name[:31-len(suffix)].rstrip("'")+suffix
        if title.casefold() not in used and title.casefold()!='history':
            used.add(title.casefold())
            return title
        suffix=f' ({int(suffix.strip(" ()") or 1)+1})'

def fields_for(rule,items):
    if items and rule.get('breakdown'):
        return [item for group in rule['breakdown'] for item in group]
    return list(zip(rule['fields'],rule['grade']))

def weighting(specs):
    return ['学号用文本','每人一行']+[f'总评 {v:g}%' if v else '仅用于课程目标' for _,v in specs]

def heading(r):
    return f"{r['short']}    ·    {r['code']}     /     百分制成绩"

def banner_text(t):
    grade=(t.get('course') or {}).get('grade','')
    title='   ·   '.join(z for z in [t['rule']['short'],grade,t['class_name']] if z)
    return title+'\nA7 起粘贴学号、姓名，黄格填 0–100 分。'+('仅用模拟数据。' if t.get('demo') else '')

def make_book(tasks,items=False,simple=False):
    stream=BytesIO()
    w=xlsxwriter.Workbook(stream,dict(strings_to_urls=False,strings_to_formulas=False))
    w.set_properties({'title':tasks[0]['rule']['short']+' · 班级成绩录入','author':'体育教育（师范）专业'})
    def fmt(fg,bg,size=11,b=False,align='center',**kw):
        return w.add_format(dict(font_name='PingFang SC',font_color=fg,bg_color=bg,font_size=size,
         bold=b,align=align,indent=int(align=='left'),valign='vcenter',text_wrap=True,**kw))
    banner=fmt('#FFFFFF','#123A4B',15,True,'left')
    label=fmt('#175B60','#DFF2ED',11,True)
    text=fmt('#244D5E','#F1F6F7',10,False,'left')
    term=fmt('#1C4952','#EEF6F6',10,True,'left')
    entry=fmt('#1557A2','#E4F2FF',11,True)
    caution=fmt('#824111','#FFF3DE',10,False,'left')
    head=fmt('#FFFFFF','#006B62',11,True)
    unit=fmt('#19615A','#E6F3F0',10,True)
    inp=[fmt('#104F98',bg,11,False,bottom=1,bottom_color='#DBE6EC',num_format=n) for n,bg in [('@','#F0F7FC'),('General','#FFF9E6')]]
    bad=w.add_format({'bg_color':'#FFE9DE','font_color':'#933100'})
    used=set()
    for t in tasks:
        r=t['rule'];offline=t.get('uid') is None
        people=t.get('prefill') or (t.get('data') or {}).get('rows') or []
        detailed=bool(r.get('breakdown') and (items or people and people[0].get('subscores')))
        specs=fields_for(r,detailed)
        tab=tab_name(t.get('sheet') or t.get('class_name','班级名称'),used)
        s=w.add_worksheet(tab);s.hide_gridlines(2);s.freeze_panes(6,2)
        s.set_tab_color('#D2873C' if r.get('pending') else '#006D61')
        n=len(specs)+2;end=n-1
        s.set_zoom(92);s.set_landscape();s.set_paper(9);s.fit_to_pages(1,0);s.repeat_rows(1,5)
        s.set_margins(.32,.32,.38,.45);s.set_footer('&L&A    /    请妥善保管学生成绩&R&P / &N')
        if simple:
            s.freeze_panes(1,2);s.repeat_rows(0,0);s.set_default_row(23)
            s.write_row(0,0,['学号','姓名'],fmt('#FFFFFF','#173C4F',11,True))
            s.write_row(0,2,r['fields'],head);s.set_row(0,34)
            s.set_column(0,0,22,inp[0]);s.set_column(1,1,17,inp[0])
            for j,field in enumerate(r['fields'],2):
                s.set_column(j,j,max(17,2.45*len(field)+4),inp[1])
            count=(t.get('course') or {}).get('expected') or 30
            for i in range(1,count+1):
                for j in range(n):s.write_blank(i,j,None,inp[int(j>1)])
            s.data_validation(1,2,LIMIT,end,dict(validate='decimal',criteria='between',minimum=0,maximum=100,
                error_title='请核对成绩',error_message='请输入 0 至 100 的分数，例如 85 或 92.5。'))
            last=count+1
            s.conditional_format(1,0,count,0,dict(type='formula',criteria=f'=AND(A2<>"",COUNTIF($A$2:$A${last},A2)>1)',format=bad))
            s.conditional_format(1,0,count,end,dict(type='formula',criteria=f'=AND(COUNTA($A2:${chr(65+end)}2)>0,A2="")',format=bad))
            s.conditional_format(1,2,count,end,dict(type='formula',criteria='=AND(C2<>"",OR(NOT(ISNUMBER(C2)),C2<0,C2>100))',format=bad))
            continue
        # 仅隐藏版本信息。所有可见页都是教学班，不要求教师维护附表。
        s.write_row(0,0,[TAG,r['code'],r['version'],GENERIC if offline else t['uid'],
                          -1 if offline else t['version'],'' if offline else tab,
                          '分项' if detailed else '汇总'])
        s.set_row(0,0,None,{'hidden':True})
        s.merge_range(1,0,1,end,heading(r),banner);s.set_row(1,40)
        s.write(2,0,'教学班',label)
        if offline:s.write_blank(2,1,None,entry)
        else:s.write_string(2,1,t['class_name'],label)
        s.write_comment(2,1,'请填写系统中的完整班名。多个班可复制此工作表，每班填一次。此格空白时以工作表名称匹配。' if offline else '教学班由系统匹配。请保留班名和工作表名称。')
        caption='学期以上传页面为准' if offline else t['term']+'　·　'+t['teacher_name']
        if n==3:s.write(2,2,caption,term)
        else:s.merge_range(2,2,2,end,caption,term)
        s.set_row(2,72 if len(t.get('class_name',''))>33 else 51 if offline or len(t.get('class_name',''))>12 or len(caption)>23 else 33)
        flags=[]
        if offline:flags.append('B3填班名，多班可复制，未用页留空。')
        else:flags.append('一班一页，保留班名与表头。')
        flags.append('从第7行填0至100的原始分，不乘权重，不填公式。')
        if r.get('pending'):flags.append('部分目标待核，先算已明确项目。')
        elif not r.get('decision') and r.get('review',{}).get('group')=='考核口径':flags.append('按现行规则试算。')
        if r.get('no_total'):flags.append('暂不折算个人总评。')
        if r.get('stations'):flags.append('四站均须达到70分。')
        if r.get('eligibility'):flags.append('先核对考核资格。')
        if t.get('demo'):flags.append('模拟试用，请勿录入真实信息。')
        if offline:
            s.merge_range(3,0,3,end,''.join(flags),caution if len(flags)>2 else text)
            s.set_row(3,53 if n<=4 or len(flags)>=4 else 39)
        else:
            title=banner_text(t)
            s.merge_range(3,0,3,end,title,fmt('#FFFFFF','#123A4B',11,True,'left'))
            s.set_row(3,52 if len(title.splitlines()[0])<=36 else 76)
            for ri in [1,2]:s.set_row(ri,0,None,{'hidden':True})
        s.write_row(4,0,['学号','姓名']+[f for f,v in specs],head);s.set_row(4,40)
        s.write_row(5,0,weighting(specs),unit);s.set_row(5,25 if offline else 0,None,{'hidden':not offline})
        s.set_default_row(23)
        s.set_column(0,0,21,inp[0]);s.set_column(1,1,26,inp[0])
        for j,(field,v) in enumerate(specs,2):
            width=max(18,46/len(specs),min(30,len(field)*1.65+5))
            s.set_column(j,j,width,inp[1])
            comment=f'{field}按百分制填写。'+('占总评'+f'{v:g}%。' if v else '只用于课程目标。')
            if r.get('detail'):comment+=r['detail']
            s.write_comment(4,j,comment,{'width':330,'height':145})
            floor=70 if j-2 in r.get('stations',[]) else 0
            s.data_validation(6,j,LIMIT+5,j,dict(validate='decimal',criteria='between',minimum=floor,maximum=100,
              error_title='请检查成绩',error_message=f'原始分应在{floor}至100之间，不填百分号。',input_title=field[:30],input_message='例如 90 分直接填 90。'))
        s.conditional_format(6,0,5+LIMIT,0,dict(type='formula',criteria=f'=AND(A7<>"",COUNTIF($A$7:$A${6+LIMIT},A7)>1)',format=bad))
        for j in range(6,6+max(len(people),50)):
            for i in range(n):s.write_blank(j,i,None,inp[int(i>1)])
        for j,p in enumerate(people,6):
            s.write_string(j,0,p['sid'],inp[0]);s.write_string(j,1,p['name'],inp[0])
            vals=p.get('subscores' if detailed else 'values')
            if vals:s.write_row(j,2,vals,inp[1])
        if len(people)>LIMIT:raise ValueError('请检查班级人数')
    w.close()
    raw=stream.getvalue()
    require(len(raw)<=MAX_BYTES,'工作簿过大，请减少同次选取的班级')
    with ZipFile(BytesIO(raw)) as z:
        require(sum(info.file_size for info in z.infolist())<18*1024**2,'内容过大，请分组选班下载')
    return raw

@lru_cache(maxsize=1)
def blank_pack():
    buf=BytesIO()
    with ZipFile(buf,'w',ZIP_DEFLATED) as z:
        for code,b in CAT.items():
            r=registry.build(b)
            if r['available']:
                z.writestr(safe_name(r['short'].replace(' · ','')+'_'+code)+'.xlsx',make_book([{'rule':r,'sheet':tab} for tab in PLACEHOLDERS]))
        z.writestr('使用说明.txt',('一门课一份 Excel，每个班一张工作表。\n'
           '1. 先由管理员按学期建班，指定任课教师。建议直接从“我的课程”下载自动匹配教学班的最新模板。\n'
           '2. 离线空白模板适用初始规则。每门预留两页。在蓝色 B3 填完整班名，未用页保持空白。超过两班先复制空白工作表，每页分别填写班名。也可留空 B3 并把工作表改成完整班名。\n'
           '3. 第 7 行起逐人填写学号、姓名、百分制成绩。分数 90 直接填 90，保留学号前导零，粘贴为值。不填自评、合计、公式或签名。\n'
           '4. 教师登录，确认学期和课程，选择“上传成绩”，上传后先核对班级及计算结果，确认后分班保存。不要跨学期、跨课程混用。规则、课程或学生名单发生变化时，改用网站最新模板。\n'
           '5. 个人总评和目标依据课程大纲计算。两门教育研习默认不折算个人总评，部分目标待核时先显示可计算结果。学生目标自评由管理员独立发布，第五部分由各任课教师按本人所教班级汇总填写并签批。\n'
           '6. 同网及本机试用只用模拟数据。已保存过的班级请从网站重新下载，避免覆盖旧成绩。\n').encode('utf-8-sig'))
    return buf.getvalue()

def scope(c,u,tid):
    root=db.get_task(c,u,tid)
    peers=c.execute('SELECT id,class_name FROM tasks WHERE teacher=? AND code=? AND term=? ORDER BY id',
                    (u['id'],root['code'],root['term']))
    return root,{r['class_name']:r['id'] for r in peers}

def ready(t):
    require(t['state'] in ACTIVE and t['rule'].get('available'),t['class_name']+' 当前不能改分，请核对签批状态')

def first_import(t):
    return (t['code'] in SIX or not db.DEMO) and t['state']=='empty' and t['version']==0 and t['data'] is None

def plain_tabs(tasks):
    used=set()
    return all(first_import(t) and tab_name(t['class_name'],used)==t['class_name'] for t in tasks)

def personal_name(tasks):
    t=tasks[0]
    grades={r['course']['grade'] for r in tasks}
    numbers=[re.fullmatch(r'体育教育\s*([0-9]+)\s*班',r['class_name']) for r in tasks]
    group=(next(iter(grades)) or '') if len(grades)==1 else ''
    if all(numbers) and len(numbers)<=10:
        group+='、'.join(m[1] for m in numbers)+'班'
    else:
        group+=f"{len(tasks)}个班"
    name=safe_name(f"{t['teacher_name']}-{t['title']}-{group}")
    return name.encode()[:219].decode(errors='ignore')+'-成绩模板.xlsx'

def personal_blank(tasks):
    """管理员和任课教师共用。只将生成空表所需的排课字段传给制表器。"""
    require(1<=len(tasks)<=100,'请核对授课班数，每份文件支持 1 至 100 个班')
    selected=[]
    for t in tasks:
        require(t['rule'].get('available'),'请先完成课程的计分规则配置')
        blank={k:t[k] for k in ('uid','version','code','term','title','class_name','teacher_name','state','rule')}
        blank.update(data=None,demo=db.DEMO,course={k:t['course'][k] for k in ('expected','grade')})
        selected.append(blank)
    if all(re.fullmatch(r'体育教育\s*[0-9]+\s*班',t['class_name']) for t in selected):
        selected.sort(key=lambda t:int(re.search(r'[0-9]+',t['class_name'])[0]))
    return make_book(selected,simple=plain_tabs(selected)),personal_name(selected)

def read_book(raw,root,tasks):
    issues=[];valid=[];seen=set();simple=None
    with validated_excel(raw,extra_rows=6,max_parts=560) as wb:
        require(1<=len(wb.worksheets)<=100 and len(wb.worksheets)==len(wb.sheetnames),'每次请上传 1 至 100 张班级工作表')
        for s in wb.worksheets:
            try:
                require(s.sheet_state=='visible','请勿隐藏班级工作表')
                s.reset_dimensions()
                top=list(s.iter_rows(min_row=1,max_row=6,max_col=20,values_only=True))
                plain=bool((root['code'] in SIX or not db.DEMO) and top and top[0][0]=='学号')
                if simple is None:simple=plain
                require(plain==simple,'请勿混用极简表和原版模板')
                if plain:
                    labels=['学号','姓名',*root['rule']['fields']]
                    require(list(top[0][:len(labels)])==labels and not any(v is not None for v in top[0][len(labels):]),
                            '成绩列与所选课程不符，请核对课程和第一行表头')
                    # 课程共用的空表含全体班级。只处理当前教师填过的工作表。
                    if not any(cell.value is not None for row in s.iter_rows(min_row=2) for cell in row):continue
                    require(s.title in tasks,'请只填写本人所教的班级，并保留原工作表名称')
                    t=tasks[s.title];ready(t)
                    require(first_import(t),'本班已有记录，请从网站下载最新模板后修改')
                    require(t['id'] not in seen,'教学班重复，请保留一张表')
                    result=compute(read_scores(s,t,allow_items=False),t['rule'])
                    result['teaching']={}
                    valid.append((t,result))
                    seen.add(t['id'])
                    continue
                require(len(top)==6 and top[0][0] in (TAG,PREVIOUS),'请在“我的课程”中重新下载对应课程的 Excel 模板')
                tag,code,ver,uid,version,tab,kind=top[0][:7]
                require(code==root['code'],'课程代码与所选课程不符')
                offline=uid==GENERIC
                # 离线版只跳过原样保留且没有任何录入内容的预留页。
                if offline and not top[2][1] and s.title in PLACEHOLDERS:
                    empty=not any(c.value is not None for row in s.iter_rows(min_row=7) for c in row)
                    if empty:continue
                    require(s.title in tasks,'请在 B3 填写本班全名')
                cls=top[2][1] or (s.title if offline else None)
                require(isinstance(cls,(str,int)),'请在 B3 填写教学班名称')
                cls=str(cls).strip()
                require(cls in tasks,'找不到本学期本人所教的班级，请核对 B3 中的完整班名')
                if offline:require(s.title in PLACEHOLDERS or s.title not in tasks or cls==s.title,'B3 班名与工作表名称指向不同班级，请核对')
                t=tasks[cls];ready(t);r=t['rule']
                require(t['id'] not in seen,'教学班重复，请保留一张表')
                require(ver==r['version'],'课程规则已更新，请重新下载本班模板')
                require(top[1][0]==heading(r) and top[2][0]=='教学班','请保留原始课程与表头')
                if offline:
                    require(t['state']=='empty' and t['version']==0,'该班已有记录，请下载网站最新班级模板')
                    require(top[2][2]=='学期以上传页面为准' and kind=='汇总','请核对离线模板')
                else:
                    require(uid==t['uid'] and tab==s.title and top[2][2]==t['term']+'　·　'+t['teacher_name'],'班级、学期或工作表名称不匹配，请重新下载')
                    if tag==TAG:require(top[3][0]==banner_text(t),'年级、班名或提示行有变化，请重新下载本课程模板')
                    require(t['version']==version,'该班成绩已更新，请重新下载')
                require(kind=='汇总' or kind=='分项' and r.get('breakdown'),'本班无法识别该类模板')
                specs=fields_for(r,kind=='分项')
                labels=['学号','姓名']+[f for f,v in specs]
                require(list(top[4][:len(labels)])==labels and list(top[5][:len(labels)])==weighting(specs),'请保留第5、6行的原始项目和比例')
                for i,width in enumerate([7,1,3,1,len(labels),len(labels)]):
                    require(not any(z is not None for z in top[i][width:]),f'第 {i+1} 行含额外内容')
                if not offline and len(wb.worksheets)>1 and not any(cell.value is not None for row in s.iter_rows(min_row=7) for cell in row):
                    continue
                students=read_scores(s,t,5,1,kind=='分项')
                result=compute(students,r)
                result['teaching']=(t.get('data') or {}).get('teaching',{})
                valid.append((t,result))
                seen.add(t['id'])
            except ValueError as exc:
                issues.append(f'【{s.title}】{exc}')
        require(not issues,'\n'.join(issues[:8])+(f'\n共 {len(issues)} 张表需要修改。' if len(issues)>8 else '')+'\n本次未保存任何班级。')
    require(valid,'尚未填写成绩，请从 '+('A2' if simple else 'A7')+' 粘贴学号、姓名和成绩。')
    return valid

def crosscheck(c,valid):
    """同一课程同一学期按学号去重。跨教师只提示上传人本班的行，避免透露他班名单。"""
    if not valid[0][0].get('course'):return
    key=valid[0][0]['course']['id']
    incoming={t['id'] for t,_ in valid}
    seen={}
    import json
    for row in c.execute("SELECT t.id,t.data FROM course_members m JOIN tasks t ON t.id=m.task WHERE m.course=? AND t.data IS NOT NULL",(key,)):
        if row['id'] not in incoming:
            for item in json.loads(row['data'])['rows']:seen[item['sid']]='其他已保存的班级'
    for t,result in valid:
        expected=t['course']['expected']
        if expected and result['count']!=expected:
            raise ValueError(f"【{t['class_name']}】应交 {expected} 人，实际 {result['count']} 人。请检查是否漏贴或多贴，人数有变化请联系管理员。本次未保存。")
        require(t['course']['id']==key,'班级所属课程不一致')
        for item in result['rows']:
            sid=item['sid']
            if sid in seen:
                raise ValueError('【'+t['class_name']+'】学号 '+sid+' 与'+seen[sid]+'重复。请核对学生所属班级，本次未保存。')
            seen[sid]='【'+t['class_name']+'】'

def guard(raw,valid):
    stamps=[[t['id'],t['uid'],t['version'],t['rule']['version'],t['state'],t['report']['token'],t.get('course')] for t,res in valid]
    return sha256(raw+dump(stamps).encode()).hexdigest()

def summary(t,res,version):
    avg=res['avg'];pub=t['report'].get('publication')
    over=bool(pub and pub.get('scope')!='course' and t.get('course') and pub['received']>res['count'])
    fusion=reports.combine(avg['goals'],t['rule']['goals'],pub) if pub and not over and avg['overall'] is not None else None
    return dict(id=t['id'],name=t['class_name'],count=res['count'],version=version,
      total=avg['total'],goals=avg['goals'],overall=avg['overall'],lowest=res['minimum'],
      mix=fusion['overall'] if fusion else None,minimum=fusion['minimum'] if fusion else None,
      pending=bool(t['rule'].get('pending')),existing=bool(t['data']),changed=res!=t['data'],
      count_issue=over,notice=t['rule'].get('notice') or '',eligibility=t['rule'].get('eligibility') or '')

class Selection(BaseModel):
    ids:list[StrictInt]=Field(min_length=1,max_length=100)
    items:bool=False
    blank:bool=False
    sample:bool=False
    simple:bool=False

def register(app,download):
    @app.get('/api/admin/meeting')
    def meeting(request:Request):
        with db.connect() as c:db.current(c,request,['admin'])
        return download((HOME/'meeting.xlsx').read_bytes(),'体育教育_两轮复核28门课程学院会审表.xlsx')

    @app.get('/api/admin/course-templates')
    def templates(request:Request):
        with db.connect() as c:db.current(c,request,['admin'])
        return download(blank_pack(),f'体育教育_{len(CAT)}门课程简版Excel模板.zip')

    @app.post('/api/teacher/course-book/{tid}/mine')
    def mine(tid:int,request:Request):
        # 以登录身份和最新排课为准，课程卡片不传入教师或班级清单。
        with db.connect() as c:
            u=db.current(c,request,['teacher'])
            root=db.get_task(c,u,tid)
            require((root['code'] in SIX or u.get('by_code')) and root.get('course'),'请选择本人所教的课程')
            ids=c.execute("""SELECT t.id FROM tasks t JOIN course_members m ON m.task=t.id
                WHERE m.course=? AND t.teacher=? AND t.code=? AND t.term=? ORDER BY t.id""",
                (root['course']['id'],u['id'],root['code'],root['term'])).fetchall()
            require(1<=len(ids)<=100,'请从教学班分别下载模板')
            selected=[db.get_task(c,u,row['id']) for row in ids]
        return download(*personal_blank(selected))

    @app.post('/api/teacher/course-book/{tid}/template')
    def template(tid:int,request:Request,selection:Selection):
        with db.connect() as c:
            u=db.current(c,request,['teacher'])
            root,peers=scope(c,u,tid)
            require(len(selection.ids)==len(set(selection.ids)) and set(selection.ids)<=set(peers.values()),'请选择本人同一课程、同一学期的教学班')
            selected=[]
            for key in selection.ids:
                t=db.get_task(c,u,key);ready(t)
                if selection.sample:
                    require(db.DEMO and t['uid'].startswith('ANNUAL-') and not selection.items,'仅试用学期可下载练习表。')
                    idx=int(t['uid'].split('-')[-1])
                    t['prefill']=[dict(sid=f'2026{(idx-1)*20+i:04}',name=f'模拟学生{(idx-1)*20+i:03}',
                        values=[68+(i*5+j*7+idx*2)%31 for j in range(len(t['rule']['fields']))])
                        for i in range(1,(t['course']['expected'] or 20)+1)]
                if selection.blank:t['data']=None
                elif t['carried']:t['prefill']=registry.carried(c,t)
                selected.append(t)
        name=safe_name(root['title']+'_'+root['term']+f"_{len(selected)}个班")+'.xlsx'
        simple=selection.simple and selection.blank and not selection.items and not selection.sample and plain_tabs(selected)
        return download(make_book(selected,selection.items,simple),('练习用_'+name if selection.sample else name))

    @app.post('/api/teacher/course-book/{tid}/preview')
    @app.post('/api/teacher/course-book/{tid}/save')
    def process(tid:int,request:Request,file:UploadFile,stamp:str=Form(''),single:bool=Form(False)):
        saving=request.url.path.endswith('/save')
        with db.connect() as c:
            user=db.current(c,request,['teacher'])
            root,peers=scope(c,user,tid)
            tasks={k:db.get_task(c,user,v) for k,v in peers.items()}
        require((file.filename or '').lower().endswith('.xlsx'),'请选择一份 .xlsx 课程工作簿')
        raw=file.file.read(MAX_BYTES+1)
        valid=read_book(raw,root,tasks)
        if single:require(len(valid)==1 and valid[0][0]['id']==tid,'请选择本教学班的单班模板，整门课的文件请从课程卡片上传。')
        with db.connect() as c:crosscheck(c,valid)
        signature=guard(raw,valid)
        classes=[summary(t,res,t['version']) for t,res in valid]
        if saving:
            if not stamp or signature!=stamp:raise HTTPException(409,'文件或班级记录已变化，请重新预览后保存')
            with db.connect(True) as c:
                u=db.current(c,request,['teacher'])
                live=[(db.get_task(c,u,t['id']),res) for t,res in valid]
                crosscheck(c,live)
                if guard(raw,live)!=signature:raise HTTPException(409,'成绩、学生评价或签批状态已更新，请重新预览')
                for item,(t,res) in zip(classes,live):
                    ready(t)
                    if not item['changed']:continue
                    encoded=dump(res);v=t['version']+1
                    c.execute("UPDATE tasks SET version=?,data=?,state='draft',updated=? WHERE id=?",(v,encoded,db.now(),t['id']))
                    c.execute('INSERT INTO revisions VALUES(?,?,?)',(t['id'],v,encoded))
                    db.record(c,t['id'],v,u,'upload','按课程上传成绩',f"{res['count']} 人，分班保存")
                    item['version']=v
        submitted={t['id'] for t,_ in valid}
        others=[cls for cls,t in tasks.items() if t['state']=='empty' and t['id'] not in submitted]
        return dict(stamp=signature,classes=classes,term=root['term'],code=root['code'],saved=saving,remaining=others)

