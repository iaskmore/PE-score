"""签批校验和版式分发。保留升级前已冻结、尚在流转的旧版报告渲染器。"""
from io import BytesIO
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
import exports
from exports import INK, GREEN, MINT, GRAY, PALE
from scoring import display4, STEPS, ROLES, require

W,H=A4
L=36
R=W-L
B=R-L
BLUE='#4A6AAA'
GOLD='#925519'
LINE='#CFDFE1'

def render(t):
    from decimal import Decimal,ROUND_HALF_UP
    def two(val):return str(Decimal(str(val)).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)) if val is not None else '—'
    whole=t.get('is_course')
    teaching=t.get('is_teaching')
    summary=t.get('is_summary')
    owner='课程负责人' if whole and not teaching else '任课教师'
    pooled_label='所教班级合计' if teaching else '课程整体'
    font=exports.FONT
    require(font,'缺少可嵌入的中文字体，请先配置 PE_FONT')
    rep=t['report']
    require(rep and rep['frozen'] and rep['ready'],'未找到完整的签批报告')
    v=t['version'];r=t['rule'];d=t['data'];a=d['avg'];p=rep['publication'];auto=rep['automatic']
    signs={e['role']:e for e in t['events'] if e['version']==v and e['action'] in ('submit','approve','confirm') and e['signature']}
    if summary:
        require(t['faculty'] and all(q['state']=='archived' and [s['role'] for s in q['approvals']]==list(STEPS)
                for q in t['faculty']),'各教师报告尚未全部完成签批。')
    else:require(all(k in signs for k in STEPS),'签名不全，无法归档')
    archived_at=t['updated'] if summary else signs['dept']['time']
    # 全院统一按冻结的模板版本分发，与教师登录、匿名问卷的课程范围无关。
    # 历史 PDF 下载直接读库，不经这里。无模板标识的在途旧签批沿用原逻辑。
    if rep.get('template_version'):
        from reports import TEMPLATE_VERSION
        from pilot_pdf import render as course_report
        require(rep['template_version']==TEMPLATE_VERSION,'找不到此签批版本对应的报告模板')
        require(not r.get('pending') and auto and auto.get('fusion') and auto['fusion']['overall'] is not None,
                '尚未核定完整的目标达成规则，不能归档')
        if whole:
            require(p.get('counts') and len(p['counts'])==len(r['goals'])
                    and all(len(row)==5 and sum(row)==p['received'] for row in p['counts']),
                    '各目标的五级自评人数与已发布问卷不一致')
        return course_report(t,signs,archived_at)
    goals=auto['goals']
    out=BytesIO()
    c=Canvas(out,pagesize=A4,pageCompression=1)
    c.setTitle(t['title']+' · 课程目标达成度分析报告');c.setAuthor('体育科学学院')
    def rect(x,y,w,h,fill,radius=0):
        c.setFillColor(HexColor(fill))
        c.roundRect(x,H-y-h,w,h,radius,stroke=0,fill=1)
    def line(y,x=L,end=R,color=LINE):
        rect(x,y,end-x,.65,color)
    def length(s,size):return pdfmetrics.stringWidth(s,font,size)
    def text(x,y,s,size=10,color=INK,cap=None,align='left',bold=False):
        s=str(s)
        if cap:size=min(size,size*cap/max(length(s,size),1))
        c.setFillColor(HexColor(color));c.setFont(font,size)
        put={'left':c.drawString,'center':c.drawCentredString,'right':c.drawRightString}[align]
        put(x,H-y,s)
        if bold:put(x+.23,H-y,s)
    def lines(s,cap,size):
        out=[]; current=''
        for ch in s:
            if current and length(current+ch,size)>cap:
                out.append(current);current=''
            current+=ch
        if current:out.append(current)
        for i in range(len(out)-1,0,-1):
            prev,tail=out[i-1],out[i]
            if len(tail)<5 and len(prev)>12:
                # 避免孤字成行，短末行尽量从附近分句开始。
                split=next((j+1 for j in range(len(prev)-5,len(prev)//2,-1) if prev[j] in '，。！？、'),len(prev)-6)
                tail=prev[split:]+tail
                prev=prev[:split]
            if tail and tail[0] in '，。！？、）”》％%':
                if length(prev+tail[0],size)<cap+size*.9:
                    prev+=tail[0];tail=tail[1:]
                else:
                    tail=prev[-1]+tail;prev=prev[:-1]
            out[i-1],out[i]=prev,tail
        return [v for v in out if v]
    def block(x,y,strings,size=9.3,color=GRAY,leading=14):
        for i,s in enumerate(strings):text(x,y+i*leading,s,size,color)
    def page():
        n=c.getPageNumber()
        text(L,39,'体育科学学院   /   体育教育（师范）专业',10,GREEN,bold=True)
        text(R,39,('模拟数据   ·   练习签批    /    ' if t['demo'] else '')+'签批归档    V'+str(v),9,GRAY,align='right')
        line(50,color=GREEN)
        title=t['title'];size=min(20,20*265/max(1,length(title,20)))
        text(L,80,title,size,bold=True)
        x=L+length(title,size)+16;rect(x,65,1,16,LINE)
        suffix=' · 任课教师' if teaching else ' · 全课' if whole else ''
        text(x+14,79,'课程目标达成度分析报告'+suffix,15,INK,R-x-14,bold=True)
        text(L,102,f"{t['term']}     {t['class_name']}     {owner}   {t['teacher_name']}",9.4,GRAY,B-72)
        text(R,102,t['code'],9.6,GRAY,align='right')
        line(788)
        ref=f"课程 C{t['id']}    /    {len(t['classes'])} 个教学班" if whole else f"班号 {t['uid']}    /    自评 S{p['sid']}"
        if teaching:ref=f"课程 C{t['course_id']}    /    教师报告 {t['id'].upper()}    /    {len(t['classes'])} 个教学班"
        text(L,805,f"大纲 {r.get('version','')}  ·  目录第 {r['page']} 页起     /     {ref}    /    归档 {archived_at}",8.2,GRAY,B-65)
        text(R,805,f'第 {n} 页',8.8,GRAY,align='right')
    def heading(y,number,title,aside=''):
        rect(L,y,20,20,GREEN,4)
        text(L+10,y+14,number,11,'#FFFFFF',align='center',bold=True)
        text(L+27,y+14,title,13,INK,bold=True)
        left=L+37+length(title,13)
        cap=max(R-left-15,1)
        line(y+10,left,R-min(length(aside,9),cap)-9)
        text(R,y+13,aside,9,GRAY,cap,align='right')
        return y+27
    def head(y,cols):
        rect(L,y,B,23,PALE,4)
        for x,s,cap,align in cols:text(x,y+15,s,9,GRAY,cap,align,True)
        return y+23
    def note(y,s):
        ls=lines(s,B,8.9)
        block(L,y+13,ls,8.9,GRAY,12)
        return y+12*len(ls)+5
    page()
    rect(L,118,B,57,'#EAF5F4',9)
    stats=[('班级总评分','不折算' if a['total'] is None else two(a['total'])+' 分' ,INK),('课程目标加权值',f"{display4(a['overall'])}",GREEN),
           ('分目标最低值',f"{display4(auto['minimum'])}",GOLD),('有效成绩人数',str(d['count'])+' 人',INK)]
    mix=auto.get('fusion')
    if mix:
        stats=[('总评均分','不折算' if a['total'] is None else two(a['total'])+' 分' ,INK),('考核加权值',f"{display4(a['overall'])}",INK),
               ('所教班达成度' if teaching else '课程整体达成度' if whole else '认证综合值',f"{display4(mix['overall'])}",GREEN),('综合最低值',f"{display4(mix['minimum'])}",GOLD),
               ('有效成绩人数',str(d['count'])+' 人',INK)]
    for i,(label,value,col) in enumerate(stats):
        x=L+B/len(stats)*i
        if i:rect(x,127,.7,39,'#BCDCD9')
        text(x+13,137,label,9.4,GRAY)
        text(x+13,163,value,19,col,bold=True)
    # 先测量涉及多行文字的内容，密集课程自动压缩留白并保持表格完整。
    def basis():
        y=heading(191,'一','课程目标与毕业要求','目标简述')
        y=head(y,[(L+6,'课程目标',195,'left'),(L+212,'毕业要求指标点',170,'left'),(L+397,'毕业要求',111,'left')])
        for item in goals:
            def groups(s,sep,width):
                result=[]
                for part in s.split(sep):
                    if result and length(result[-1]+sep+part,9)<=width:
                        result[-1]+=sep+part
                    else:
                        result.extend(lines(part,width,9))
                return result
            a1=lines(item['text'],198,8.6)
            a2=groups(item['indicators'],'　',176)
            a3=groups(item['majors'],'、',120)
            h=max(28,23+12*len(a1),12+12*max(len(a2),len(a3)))
            text(L+6,y+15,item['label'],10,INK,197,bold=True)
            block(L+6,y+28,a1,8.6,GRAY,12)
            for x,ls in [(L+212,a2),(L+397,a3)]:block(x,y+h/2+3-6*(len(ls)-1),ls,9,INK,12)
            y+=h;line(y)
        if r.get('linknote'):y=note(y,r['linknote'])
        y=heading(y+14,'二','考核依据与总评构成','各项按百分制录入')
        y=head(y,[(L+6,'考核环节与评分依据',240,'left'),(R-166,'总评权重',65,'right'),(R-86,'原始均分',65,'right'),(R-7,'折算均分',65,'right')])
        for i,field in enumerate(r['fields']):
            evidence=auto['evidence'][i]
            h=37 if evidence else 25
            text(L+6,y+15,field,10,INK,260,bold=True)
            if evidence:text(L+6,y+29,evidence,8.8,GRAY,265)
            for val,x in [(f"{r['grade'][i]:g}%" if r["grade"][i] else "仅目标",R-166),(two(a['values'][i]),R-86),(two(a['parts'][i]) if a["parts"][i] is not None else "—",R-7)]:
                text(x,y+h/2+3.5,val,10.5,GREEN if x==R-7 else INK,68,'right',x==R-7)
            y+=h;line(y)
        y=note(y,'本表仅分析课程目标，不推算个人总评。' if r.get('no_total') else '个人总评由教务核定，独立录入。' if r.get('recorded') else '总评为各环节折算均分之和。显示值按位数四舍五入，计算使用原始成绩。')
        if not any(auto['evidence']) and r.get('detail') and not r.get('no_total'):y=note(y,r['detail'])
        if r.get('notice') and r['notice']!=r.get('linknote'):y=note(y,r['notice'])
        y=heading(y+13,'三','各项目在课程目标中的权重','按行读取')
        cols_used=[i for i in range(len(r['fields'])) if any(row[i] for row in r['mat'])]
        w=(B-125)/(len(cols_used)+1)
        cols=[(L+6,'课程目标',114,'left')]+[(L+125+w*(i+.5),s,w-5,'center') for i,s in enumerate([r['fields'][j] for j in cols_used]+['目标权重'])]
        y=head(y,cols)
        for i,item in enumerate(goals):
            rect(R-w,y,w,26,'#EDF8F6')
            text(L+6,y+17,item['label'],9.6,INK,114,bold=True)
            row=[r['mat'][i][j] or 0 for j in cols_used]
            for (x,_,cap,_),val in zip(cols[1:],[*row,r['goals'][i]]):
                text(x,y+17,f'{val:.5g}%',9 if len(cols_used)>6 else 10,GREEN if x>R-w else INK,cap,'center',val==max(row) or x>R-w)
            y+=26;line(y)
        return note(y,'每行考核项目的权重合计为 100%。最右列用于汇总课程目标加权值。')
    # 用独立的内存画布测量，实际页面只绘制一次。
    real=c;c=Canvas(BytesIO(),pagesize=A4)
    end=basis()
    c=real;c.saveState()
    scale=min(1,584/(end-191))
    c.translate(0,(H-191)*(1-scale));c.scale(1,scale)
    basis();c.restoreState();c.showPage()
    page()
    y=heading(122,'四','认证综合达成度' if mix else '目标达成与学生自评','按目标合成 · 试算' if mix else '按目标对照')
    posted=f"管理员已发布全部 {len(t['classes'])} 个班的自评汇总" if whole else f"管理员于 {p['at']} 发布 S{p['sid']}"
    common=p.get('scope')=='course'
    if common:posted='管理员已发布全课共用自评（不按任课教师分组）'
    text(L,y+10,f"{posted}     计划回收 {p['capacity']} 份，有效问卷 {p['received']} 份（{auto['rate']:.1f}%）",9.2,GREEN,B)
    if mix:
        exam=mix['assessment_percent']
        share=mix['student_percent']
        right=[L+171,L+256,L+344,R-7]
        labels=['目标权重',f'考核 {exam:g}%',f'自评 {share:g}%','综合达成度']
        y=head(y+20,[(L+6,'课程目标',115,'left')]+[(x,name,76,'right') for x,name in zip(right,labels)])
        def row(y,label,weight,values,total=False):
            if total:rect(L,y,B,23,MINT,3)
            text(L+6,y+15,label,9.6,INK,119,bold=True)
            text(right[0],y+15,f'{weight:g}%',9.5,GRAY,43,'right')
            for j,(x,score) in enumerate(zip(right[1:],values)):
                if j==2 and not total:
                    rect(x-142,y+9,86,5,'#E5F0EE',2.5)
                    rect(x-142,y+9,86*score,5,GREEN,min(2.5,43*score))
                text(x,y+15,f'{display4(score)}',10.5,[INK,BLUE,GREEN][j],54,'right',total or j==2)
            y+=23;line(y)
            return y
        for i,item in enumerate(goals):
            y=row(y,item['label'],item['weight'],[a['goals'][i],mix['student'][i],mix['goals'][i]])
        y=row(y,'大纲加权',100,[a['overall'],mix['student_overall'],mix['overall']],True)
        rule=('五级自评按 A 至 E 的有效占比分别乘以 1、0.8、0.6、0.4、0.2 后相加。'
              if p.get('scale')=='likert5-v1' else '学生自评值为本目标的问卷均分除以 100。')
        y=note(y,rule+'综合值仅用于认证分析，个人成绩保持不变。')
    else:
        y=head(y+20,[(L+6,'课程目标',123,'left'),(L+138,'考核达成度',120,'left'),(L+343,'学生自评值',115,'left')])
        for i,item in enumerate(goals):
            text(L+6,y+18,item['label'],10,INK,122,bold=True)
            for x,score,clr in [(L+138,a['goals'][i],GREEN),(L+343,item['self_score'],BLUE)]:
                rect(x,y+12,111,6,'#E6EFF2',3)
                if score:rect(x,y+12,111*score,6,clr,min(3,55*score))
                text(x+167,y+18,f'{display4(score)}',10.6,clr,50,'right',True)
            y+=28;line(y)
        if p.get('scale')=='likert5-v1':
            y=note(y,'五级自评按 A 至 E 的有效占比分别乘以 1、0.8、0.6、0.4、0.2 后相加。自评单列，不计入课程成绩与达成度。')
        else:
            y=note(y,'学生自评值为该目标的问卷均分除以 100，单独列示，不计入总评和课程目标达成度。')
    ls=lines(auto['finding'],B-25,10)
    desc=('考核值判定　' if mix and r.get('threshold') else '')+r['thresholdText']
    if r.get('threshold'):desc+='   '+'   '.join(f"L{i+1} {g['level']}" for i,g in enumerate(goals))
    ll=lines(desc,B-25,9)
    h=20+15*len(ls)+12*len(ll)
    y+=6;rect(L,y,B,h,'#FCF6ED',6);rect(L,y,2.5,h,'#D69A4F')
    block(L+12,y+16,ls,10,'#54391F',15)
    block(L+12,y+18+15*len(ls),ll,9,GOLD,12)
    y+=h+5
    for i,formula in enumerate(auto['formulas']):
        if mix and i==1:continue
        text(L,y+12,formula,9.2,INK,B);y+=15
    if whole:
        def advance():
            c.showPage();page()
            return 122
        def tab(y,title,labels,widths,rows,aside):
            centers=[];x=L
            height=20 if teaching else 24
            for width in widths:
                w=B*width/sum(widths);centers.append((x+w/2,w-6));x+=w
            def top(y,cont=False):
                y=heading(y,'四',title+('（续）' if cont else ''),aside)
                return head(y,[(x,name,cap,'center') for name,(x,cap) in zip(labels,centers)])
            # 短表尽量完整呈现，超长表按页重复列头。
            required=50+len(rows)*height
            if y+(required if required<=643 else 110)>765:y=advance()
            y=top(y)
            for values,em in rows:
                if y+26>770:y=top(advance(),True)
                if em:rect(L,y,B,height,MINT,3)
                for j,((x,cap),val) in enumerate(zip(centers,values)):
                    text(x,y+height/2+4,val,9.6,GREEN if em or j==len(values)-1 else INK,cap,'center',em or j==len(values)-1)
                y+=height;line(y)
            return y
        y=tab(y+18,'学生匿名自评选项分布',['课程目标','A 完全实现','B 较好实现','C 基本实现','D 较差实现','E 完全没实现'],
            [100,72,72,72,72,80],[([it['label'],*counts],False) for it,counts in zip(goals,p['counts'])],('全课共用' if common else pooled_label)+' · 份')
        y=note(y,f"每个目标按 {p['received']} 份有效问卷计算。考核值按 {d['count']} 名学生的原始成绩计算。先合成各目标，再按大纲权重汇总。")
        y=note(y,('所教班级' if teaching else '本课程')+f"综合达成度为 {display4(mix['overall'])}，最低目标为 {mix['lowest']}（{display4(mix['minimum'])}）。班级结果用于教学比较。")
        cls=t['classes']
        rows=[([(' '.join(filter(None,[q['grade'],q['name']]))),q['teacher'],q['count'],'全课共用' if common else str(q['received'])+'/'+str(q['capacity']),
                 two(q['avg']['total']),display4(q['avg']['overall']),display4(q['mix']['student_overall']),display4(q['mix']['overall'])],False) for q in cls]
        rows.append(([pooled_label,str(t.get('teachers',len(set(q['teacher'] for q in cls))))+' 名教师',d['count'],str(p['received'])+'/'+str(p['capacity']),two(a['total']),
             display4(a['overall']),display4(mix['student_overall']),display4(mix['overall'])],True))
        y=tab(advance(),'教学班对比',['年级与教学班','任课教师','学生','有效 / 计划','均分','考核','自评','综合'],
              [121,76,36,66,46,55,55,55],rows,'全课问卷仅计一次' if common else '按全部成绩和有效问卷汇总')
        rows=[([q['name'],f"V{q['version']}  /  {'' if common else 'S'}{q['survey']}" ,*map(display4,q['mix']['goals'])],False) for q in cls]
        rows.extend([([pooled_label,'综合值',*map(display4,mix['goals'])],True),(['班间极差','最高减最低',*[display4(g['spread']) for g in goals]],False)])
        y=tab(y+17,'各班分目标达成度',['教学班','成绩版 / 问卷',*[f'L{j+1}' for j in range(len(goals))]],
            [120,94]+[68]*len(goals),rows,'按相同口径计算')
        y=note(y,auto['comparison'])
        if summary:
            rows=[([q['leader_name'],q['class_count'],q['count'],'共用' if common else q['received'],two(q['average']),display4(q['direct']),
                    display4(q['student']),display4(q['overall'])],False) for q in t['faculty']]
            rows.append((['课程整体',len(cls),d['count'],p['received'],two(a['total']),display4(a['overall']),
                    display4(mix['student_overall']),display4(mix['overall'])],True))
            y=tab(y+14,'任课教师汇总',['教师','班数','学生','问卷','均分','考核','自评','综合'],
                  [98,38,48,48,55,58,58,62],rows,'全课按原始成绩和有效答卷重新计算')
            for q in t['faculty']:
                classes='教学班　'+q['class_names']
                # 尽量让同一人的反思和签批记录出现在同一页。
                size=39+17*len(lines(classes,B,8.9))+38+sum(36+15*len(lines(ans,B-4,10.2)) for ans in q['comments'])
                if y+(size if size<=652 else 165)>766:y=advance()-12
                ref=q['id'].upper()+' · V'+str(q['version'])
                y=heading(y+12,'五','任课教师分析与持续改进',ref+' · '+q['leader_name'])
                for row in lines(classes,B,8.9):
                    if y+18>768:y=heading(advance(),'五','任课教师分析与持续改进（续）',ref+' · '+q['leader_name'])
                    y=note(y,row)
                for label,answer in zip(rep['sections'],q['comments']):
                    ls=lines(answer,B-4,10.2);h=30+15*len(ls)
                    if y+h>767:y=heading(advance(),'五','任课教师分析与持续改进（续）',ref+' · '+q['leader_name'])
                    text(L,y+13,label,10.5,GREEN,bold=True)
                    block(L+1,y+32,ls,10.2,INK,15)
                    y+=h;line(y);y+=6
                if y+52>770:y=advance()
                text(L,y+15,'签批记录　'+'　·　'.join(f"{ROLES[s['role']]} {s['name']}  {s['time']}" for s in q['approvals']),9,INK,B)
                y=note(y+21,'本节摘自已归档教师报告 '+ref+'，签名原件随该报告保存。')
            c.showPage();c.save()
            return out.getvalue()
        if y+101>770:y=advance()-12
    w=(B-20)/3
    ns=[lines(signs[k]['note'],w-12,8.5) for k in STEPS]
    sign_height=101+max(len(n) for n in ns)*12
    need=39+sum(31+15*len(lines(answer,B-4,10.2)) for answer in rep['answers'])+sign_height
    if teaching and y+need>778 and need<648:y=advance()-12
    y=heading(y+12,'五','学习表现分析与持续改进',owner+'填写')
    for label,answer in zip(rep['sections'],rep['answers']):
        ls=lines(answer,B-4,10.2);h=27+15*len(ls)
        if y+h>770:
            c.showPage();page();y=heading(122,'五','学习表现分析与持续改进（续）',owner+'填写')
        text(L,y+13,label,10.5,GREEN,bold=True)
        block(L+1,y+30,ls,10.2,INK,15)
        y+=h;line(y);y+=4
    h=sign_height
    if y+h>780:
        c.showPage();page();y=123
    y=max(y,773-h) if y>180 else y
    for i,role in enumerate(STEPS):
        x=L+i*(w+10);s=signs[role]
        rect(x,y+5,w,h-6,PALE,5)
        label=(owner if not i else ROLES[role])+('（兼任）' if role in t['shared_roles'] else '')
        text(x+7,y+21,label,9.5,GREEN,w-60,bold=True)
        text(x+w-7,y+21,s['label'],8.8,GRAY,49,'right')
        text(x+7,y+46,s['name'],9.5,INK,61)
        c.setStrokeColor(HexColor(INK));c.setLineWidth(1.18);c.setLineJoin(1);c.setLineCap(1)
        for path in s['signature']:
            pen=c.beginPath()
            for m,(px,py) in enumerate(path):
                (pen.lineTo if m else pen.moveTo)(x+68+px*(w-75),H-y-26-py*42)
            c.drawPath(pen)
        line(y+70,x+7,x+w-7)
        text(x+7,y+87,s['time'],8.5,GRAY)
        block(x+7,y+101,ns[i],8.5,INK,12)
    c.showPage();c.save()
    return out.getvalue()

