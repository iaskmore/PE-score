from io import BytesIO
from pathlib import Path
import os
import xlsxwriter
from xlsxwriter.utility import xl_col_to_name as col
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.pagesizes import A4,landscape
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from scoring import display4, COMMENT_FIELDS,peer_guidance,low_text
from scoring import ROLES, STATES, LIMIT, STEPS, sheet_id, status_text

INK='#153640'; GREEN='#006B5B'; MINT='#DFF2EC'; GRAY='#526970'; PALE='#F1F6F5'
def workbook():
    f=BytesIO();w=xlsxwriter.Workbook(f,{'in_memory':True,'strings_to_urls':False,'strings_to_formulas':False})
    w.set_properties({'title':'体育教育（师范）课程评价','author':'体育科学学院'})
    def fmt(**kw):
        return w.add_format({'font_name':'PingFang SC','font_size':11,'font_color':INK,'valign':'vcenter','align':'center',**kw})
    styles={
        'title':fmt(bg_color=INK,bold=True,font_color='white',font_size=15,align='left',indent=1),
        'head':fmt(bg_color=GREEN,bold=True,font_color='white',text_wrap=True),
        'sub':fmt(bg_color=MINT,bold=True,font_color=GREEN,text_wrap=True),
        'field':fmt(bg_color=PALE,bold=True,text_wrap=True),
        'note':fmt(text_wrap=True,align='left',indent=1,bottom=1,bottom_color=PALE),
        'text':fmt(num_format='@',font_color='#1659A4'),
        'input':fmt(font_color='#1659A4',num_format='0.00'),
        'id':fmt(num_format='@',text_wrap=True),
        'score':fmt(num_format='0.00'),
        'total':fmt(num_format='0.00',bold=True,font_color=GREEN,bg_color=MINT),
        'goal':fmt(num_format='0.0000'),
        'overall':fmt(num_format='0.0000',bold=True,font_color=GREEN,bg_color=MINT),
        'percent':fmt(num_format='0%'),
    }
    return f,w,styles

def sheet(w,name,widths):
    s=w.add_worksheet(name);s.set_default_row(25);s.set_landscape();s.set_paper(9)
    s.fit_to_pages(1,0);s.set_margins(.28,.28,.42,.42);s.set_footer('&C&9&A    /    &P',{'margin':.18})
    s.center_horizontally()
    for j,width in enumerate(widths):s.set_column(j,j,width)
    return s

def template(t,samples=None,items=False):
    f,w,a=workbook();r=t['rule']
    if items:
        cols=[pair for group in r['breakdown'] for pair in group]
        r=dict(r,fields=[name for name,wgt in cols],grade=[wgt for name,wgt in cols])
    n=len(r['fields'])
    s=sheet(w,'成绩录入',[21,19]+[max(19,3+2.4*len(x)) for x in r['fields']])
    s.freeze_panes(1,2);s.repeat_rows(0);s.set_row(0,39);s.set_tab_color(GREEN)
    s.set_column(0,1,21,a['text'])
    for j,h in enumerate(['学号','姓名']+r['fields']):
        s.write_string(0,j,h,a['head'])
        if j>=2:
            s.set_column(j,j,max(19,4+len(h)*2.3),a['input'])
            s.write_comment(0,j,(f'占总评 {r["grade"][j-2]}%。' if r["grade"][j-2] else "仅用于目标考核。")+"填满分 100 的原始成绩，切勿先乘权重。")
    s.write_comment(0,0,t['term']+' · '+t['class_name']+' · '+r['title']+'。学号按文本录入。')
    s.data_validation(1,2,LIMIT,n+1,{'validate':'decimal','criteria':'between','minimum':0,'maximum':100,
       'error_title':'请检查分数','error_message':'填写 0 至 100 之间的数值。','input_title':'百分制成绩','input_message':'例如 90 分填 90，不填 90%。'})
    for i,(sid,name) in enumerate(t['roster'],1):
        s.write_string(i,0,sid,a['text']);s.write_string(i,1,name,a['text'])
    if samples:
        for i,p in enumerate(samples,1):
            s.write_string(i,0,p['sid'],a['text']);s.write_string(i,1,p['name'],a['text']);s.write_row(i,2,p['values'],a['input'])
    teaching_sheet(w,a,{})
    intro=sheet(w,'填写说明',[24,85]);intro.hide_gridlines(2)
    intro.merge_range('A1:B1','体育教育（师范）  /  '+r['short']+'  ·  百分制成绩',a['title']);intro.set_row(0,39)
    notes=[('课程与班级',t['term']+'   '+t['class_name']+'   '+t['code']+'   '+t['teacher_name']),
        ('总评构成','仅分析目标，不折算个人课程总评。' if r.get('no_total') else '、'.join(f'{k} {v}%' for k,v in zip(r['fields'],r['grade']) if v)),
        ('填写方法','在“成绩录入”逐行填写学号、姓名和每项的百分制得分。比如 18 / 20 分先换成 90。不要修改工作表名、表头或列顺序。'),
        ('有效名单','请先审核缺考、缓考及特殊成绩。不要用零代替缺失分。如有预置名单请完整填写，不要更改学号或姓名。'),
        ('数值要求','只接收 0 至 100 的数字。请先粘贴为数值，保留学号前导零，不填公式、合计行或百分比格式。'),
        ('教学记录 · 选填','仅供备忘。报告第五部分在网站填写。学生自评由管理员组织并发布汇总。'),
        ('课堂互评',peer_guidance(t['code'])),
        ('评分依据',r['detail'] or '参见该课程教学大纲第七节。'),
        ('大纲版本','体育教育（师范）2026 版 · 目录第 '+str(r['page'])+' 页起 · 规则 '+r['version']),
        ('使用范围','仅供本机模拟测试，请勿填写真实学生资料。' if t['demo'] else '本表只用于指定课程、学期与教学班。')]
    if r.get('review'):
        notes.append(('指标与目标','下列目标保留原始编号。报告采用本班核对后的指标点。'))
    notes.extend((f'L{j+1} 目标原文' if r.get('review') else f'L{j+1} 目标说明',text)
                  for j,text in enumerate(r['texts'][:len(r['goals'])]))
    if r.get('audit'):
        notes.insert(2,('目标考核', '、'.join(k for k,v in zip(r['fields'],r['grade']) if not v)+' 不计入个人总评。' if 0 in r['grade'] else r['audit']['source']))
        if r.get('stations'):notes.insert(3,('四站考核','四站须分别达到 70 分。某站未达标应先补考，合格后取各站平均分。'))
    if r.get('review'):
        v=r['review']
        notes.insert(1,('分项模板' if items else '录入方式',
            '分项成绩全部填百分制，系统先按各自占比合成环节成绩，再计算各目标。' if items else
            '本表填环节汇总分。也可另下载分项模板，两种模板任选一份。' if r.get('breakdown') else '填写各项原始百分制成绩。'))
        notes.append(('依据位置',v['ref']))
        if r.get('linknote'):notes.append(('指标对照',r['linknote']))
    if r['notice']:notes.append(('学院核定' if r.get('decision') else '核对说明',r['notice']))
    for i,(h,v) in enumerate(notes,1):
        intro.write(i,0,h,a['field']);intro.write(i,1,v,a['note']);intro.set_row(i,max(42,18*(len(v)//32+1)+12))
    meta=w.add_worksheet('课程标识');meta.write_row(0,0,sheet_id(t));meta.very_hidden()
    w.close();return f.getvalue()

def excel(t):
    """Store formula caches from the same server calculation as the signed PDF."""
    f,w,a=workbook();r=t['rule'];d=t['data'];avg=d['avg'];n=len(r['fields']);m=len(r['goals'])
    pre='【模拟】' if t['demo'] else ''
    summary=sheet(w,'班级汇总',[20,20,20,20,20,20]);summary.hide_gridlines(2);summary.fit_to_pages(1,1)
    summary.merge_range('A1:F1',pre+r['short']+'  /  课程成绩与目标达成度',a['title']);summary.set_row(0,40)
    summary.merge_range('A2:F2',f'{t["term"]}   ·   {t["class_name"]}   ·   {t["code"]}   ·   {t["teacher_name"]}   ·   V{t["version"]}   ·   {STATES[t["state"]]}',a['sub']);summary.set_row(1,33)
    summary.write_row(3,0,['有效人数','总评均分','大纲加权值','评价','规则版本','大纲起页'],a['head'])
    summary.write_row(4,0,[d['count'],None,None,'待学院核定' if r.get('pending') else status_text(r,avg['overall']),r['version'],r['page']],a['field'])
    if r.get('pending'):
        summary.write('C4','考核加权值',a['head'])
        summary.merge_range('A3:F3','部分目标待核。空缺不计零分，暂不合成课程值。已发布的自评见“规则核对”。',a['sub'])
        summary.write('C5','待核',a['field'])
    have_items=bool(r.get('breakdown') and d['rows'][0].get('subscores'))
    if have_items:
        specs=[pair for group in r['breakdown'] for pair in group]
        src=sheet(w,'分项原始分',[21,18]+[max(18,len(f)*2.5+3) for f,_ in specs])
        src.freeze_panes(2,2);src.repeat_rows(0,1)
        src.write_row(0,0,['学号','姓名']+[f for f,v in specs],a['head']);src.set_row(0,38)
        src.write_row(1,0,['占课程总评','百分制'],a['field'])
        src.write_row(1,2,[v/100 for f,v in specs],w.add_format({'num_format':'0.0%','align':'center','valign':'vcenter','bg_color':MINT}))
    raw=sheet(w,'学生明细',[20,17]+[max(17,2.1*len(x)+3) for x in r['fields']]*2+[15]+[14]*m+[17])
    raw.freeze_panes(2,2);raw.repeat_rows(0,1)
    raw.merge_range(0,0,0,3+2*n+m,pre+t['class_name']+'   /   '+r['short']+'   ·   个人目标值仅作诊断',a['title']);raw.set_row(0,35)
    raw.write_row(1,0,['学号','姓名']+r['fields']+[s+('折算分' if v else '（不折算）') for s,v in zip(r['fields'],r['grade'])]+['总评']+[f'L{k+1} 诊断' for k in range(m)]+['综合诊断'],a['head']);raw.set_row(1,43)
    raw.autofilter(1,0,d['count']+1,3+2*n+m)
    matrix=sheet(w,'计分权重',[18]+[max(16,len(x)*2.2+3) for x in r['fields']]+[16])
    matrix.freeze_panes(1,1);matrix.set_row(0,39);matrix.write_row(0,0,['项目']+r['fields']+['目标权重'],a['head'])
    if any(x%1 for row0 in r['mat'] if row0 for x in row0 if x):
        a['percent']=w.add_format({'num_format':'0.0%','align':'center','valign':'vcenter'})
    ratefmt=w.add_format({'num_format':'0.0000%','align':'center','valign':'vcenter'}) if r.get('units') or r.get('mapping') else a['percent']
    for j,row in enumerate([r['grade']]+r['mat'],1):
        matrix.write(j,0,'总评' if j==1 else f'L{j-1}',a['sub'])
        if row is None or (j==1 and r.get('no_total')):
            matrix.write(j,1,'待核' if j>1 else '不折算',a['field'])
        else:matrix.write_row(j,1,[(p or 0)/100 for p in row],ratefmt)
        if j>1 and r['goals'][j-2] is not None:matrix.write(j,n+1,r['goals'][j-2]/100,a['percent'])
    for i,p in enumerate(d['rows'],2):
        u=i+1;raw.write_string(i,0,p['sid'],a['id']);raw.write_string(i,1,p['name'],a['id'])
        if have_items:
            src.write_row(i,0,[p['sid'],p['name']],a['id'])
            src.write_row(i,2,p['subscores'],a['score'])
            k=2
            for j,parts in enumerate(r['breakdown']):
                l,rgt=col(k),col(k+len(parts)-1)
                expr=f"=SUMPRODUCT('分项原始分'!{l}{u}:{rgt}{u},'分项原始分'!{l}$2:{rgt}$2)/SUM('分项原始分'!{l}$2:{rgt}$2)"
                raw.write_formula(i,2+j,expr,a['score'],p['values'][j]);k+=len(parts)
        else:raw.write_row(i,2,p['values'],a['score'])
        for j,v in enumerate(p['parts']):
            if v is None:continue
            raw.write_formula(i,2+n+j,f"={col(2+j)}{u}*'计分权重'!{col(j+1)}$2",a['score'],v)
        if p['total'] is not None:raw.write_formula(i,2+2*n,f'=SUM({col(n+2)}{u}:{col(n*2+1)}{u})',a['total'],p['total'])
        for k,v in enumerate(p['goals']):
            if v is None:continue
            raw.write_formula(i,3+n*2+k,f"=SUMPRODUCT(C{u}:{col(n+1)}{u},'计分权重'!B${k+3}:{col(n)}${k+3})/100".replace('\\',''),a['goal'],v)
        expr='+'.join(f"{col(3+2*n+k)}{u}*'计分权重'!{col(n+1)}${k+3}".replace('\\','') for k in range(m))
        if p['overall'] is not None:raw.write_formula(i,3+2*n+m,'='+expr,a['overall'],p['overall'])
    last=d['count']+2
    def avgcell(j):return f"=AVERAGE('学生明细'!{col(j)}3:{col(j)}{last})"
    if avg['total'] is None:summary.write('B5','不折算',a['field'])
    else:summary.write_formula('B5',avgcell(2*n+2),a['total'],avg['total'])
    summary.write_row(6,0,['考核环节','总评占比','班级均分','计入总评','最高分','最低分'],a['head'])
    for j,h in enumerate(r['fields']):
        row=7+j;u=row+1;summary.set_row(row,max(30,18*(len(h)//8+1)))
        summary.write(row,0,h,a['field'])
        if not r['grade'][j]:summary.write(row,1,'仅用于目标',a['field'])
        else:summary.write_formula(row,1,f"='计分权重'!{col(j+1)}2",a['percent'],r['grade'][j]/100)
        summary.write_formula(row,2,avgcell(j+2),a['score'],avg['values'][j])
        if avg["parts"][j] is not None:summary.write_formula(row,3,f'=B{u}*C{u}',a['total'],avg['parts'][j])
        for ix,fx,fn in [(4,'MAX',max),(5,'MIN',min)]:
            summary.write_formula(row,ix,avgcell(j+2).replace('AVERAGE',fx),a['score'],fn(z['values'][j] for z in d['rows']))
    row=8+n
    summary.write_row(row,0,['目标','目标权重','分目标达成度','加权贡献','评价',''],a['head'])
    for k,g in enumerate(r['goals']):
        rr=row+1+k; u=rr+1
        summary.write(rr,0,f'L{k+1}',a['field'])
        if g is not None:summary.write_formula(rr,1,f"='计分权重'!{col(n+1)}{k+3}",a['percent'],g/100)
        if avg['goals'][k] is None:
            summary.merge_range(rr,2,rr,5,'待学院核定',a['field'])
            continue
        summary.write_formula(rr,2,avgcell(3+n*2+k),a['goal'],avg['goals'][k])
        summary.write_formula(rr,3,f'=B{u}*C{u}',a['overall'],avg['contributions'][k])
        summary.merge_range(rr,4,rr,5,status_text(r,avg['goals'][k]),a['field'])
    if avg['overall'] is not None:summary.write_formula('C5',f'=SUM(D{row+2}:D{row+1+m})',a['overall'],avg['overall'])
    summary.write('D6','分目标最低值',a['sub'])
    if avg['overall'] is not None:summary.write_formula('E6',f'=MIN(C{row+2}:C{row+1+m})',a['overall'],min(avg['goals']))
    summary.write('F6','目标对照',a['field'])
    for j,note in enumerate(['各目标按相同有效学生的环节平均得分率加权，再按目标权重汇总。显示值取舍不影响原始计算。',
                             r['thresholdText'],'本表用于核对。系统归档以带三个环节签名的 PDF 为准。',r['notice']]):
        if note:
            rr=row+m+2+j;summary.merge_range(rr,0,rr,5,note,a['note']);summary.set_row(rr,max(42,18*(len(note)//48+1)+6))
    teaching_sheet(w,a,d.get('teaching',{}))
    log=sheet(w,'签批记录',[18,18,19,15,26,56,22]);log.write_row(0,0,['版本','角色','操作人','操作','北京时间','意见','本班兼任身份'],a['head'])
    for j,e in enumerate(t['events'],1):
        shared=t.get('shared_roles',[])
        if e['role'] in shared:log.write(j,6,'、'.join(ROLES[r] for r in shared if r!=e['role']),a['id'])
        log.write_row(j,0,[e['version'],ROLES[e['role']],e['name'],e['label'],e['time']],a['id'])
        log.write(j,5,e['note'],a['note']);log.set_row(j,max(27,18*(len(e['note'])//23+1)))
    rep=t.get('report')
    if r.get('audit') or r.get('review'):
        au=r.get('audit') or r['review'];pub=None if (rep or {}).get('count_issue') else (rep or {}).get('publication')
        partial=(rep or {}).get('partial')
        audit=sheet(w,'规则核对',[19,19,20,24,40]);audit.hide_gridlines(2);audit.fit_to_pages(1,1)
        audit.merge_range('A1:E1',r['short']+'   /   '+au['ref']+'   ·   '+r['version'],a['title']);audit.set_row(0,40 if len(r['short']+au['ref'])<38 else 62)
        audit.write_row(1,0,['目标','考核值','已发布自评','单目标综合试算','计算状态'],a['head'])
        for i,val in enumerate(avg['goals']):
            audit.write(i+2,0,f'L{i+1}',a['field'])
            if val is not None:audit.write_formula(i+2,1,f"='班级汇总'!C{row+i+2}",a['goal'],val)
            if pub:
                val_self=pub['values'][i] if 'values' in pub else pub['means'][i]/100
                if 'units' in pub:audit.write_formula(i+2,2,f"={pub['units'][i]}/(5*{pub['received']})",a['goal'],val_self)
                else:audit.write(i+2,2,val_self,a['goal'])
            if val is not None and pub and 'student_percent' in pub:
                combined=partial or rep['automatic']['fusion']
                audit.write_formula(i+2,3,f"=B{i+3}*{pub['assessment_percent']}%+C{i+3}*{pub['student_percent']}%" if partial else f"='认证综合达成度'!F{i+5}",a['goal'],combined['goals'][i])
            audit.write(i+2,4,'待核定' if val is None else '已按本班规则计算',a['note'])
        details=[('原文依据',au['source']),('原表疑点',au['issue']),('本班采用',r['notice'])]
        if r.get('review'):
            details[-1]=('本班采用',r['notice'] or au['change'])
            if r['detail']:details.append(('本班说明',r['detail']))
            details.append(('对照说明',au['point']))
            if r.get('linknote'):details.append(('指标核对',r['linknote']))
            if not r.get('decision'):details.append(('修改建议',au['advice']))
            if have_items:details.append(('分项记录','本班分项原始分已保留。学生明细按各环节内的权重自动汇总，五级学生自评另算。'))
            from report_content import POINTS
            for n1,groups in enumerate(r['links'],1):
                entries=[]
                for ids,levels in groups:
                    entries.append('、'.join(k+' '+POINTS.get(k,'') for k in ids)+('（'+'/'.join(levels)+'）' if levels else ''))
                details.append((f'L{n1} 支撑','　'.join(entries)))
        if au.get('alignment'):details.append(('培养方案',au['alignment']))
        if r.get('decision'):
            how=r['decision'];details.append(('登记信息',how['name']+' · '+how['at']))
            if r.get('mapping'):
                for label,weights in zip(au['targets'],r['mapping']):
                    details.append((label,' ＋ '.join(f'{field} × {wt:g}%' for field,wt in zip(r['fields'],weights) if wt)))
        if pub:details.append(('自评汇总',f"管理员于 {pub['at']} 发布，有效问卷 {pub['received']} 份。自评不改个人成绩。"))
        if pub and 'student_percent' in pub:details.append(('试算比例',f"考核 {pub['assessment_percent']:g}% ＋ 自评 {pub['student_percent']:g}%。缺少考核值的目标不合成，全课值和最低值须等所有目标可算。"))
        for j,(label,txt) in enumerate(details,m+3):
            audit.write(j,0,label,a['field']);audit.merge_range(j,1,j,4,txt,a['note']);audit.set_row(j,max(42,18*(len(txt)//39+1)+10))
    if rep and rep['automatic']:
        auto=rep['automatic'];p=rep['publication']
        mix=auto.get('fusion')
        detail='该版本的学生自评仅供对照。'
        if mix:
            detail=f"认证试算按考核 {mix['assessment_percent']:g}% ＋ 自评 {mix['student_percent']:g}%，综合值 {display4(mix['overall'])}。详见“认证综合达成度”表。"
            blend=sheet(w,'认证综合达成度',[25,16,16,15,15,16,15,16])
            blend.hide_gridlines(2);blend.fit_to_pages(1,1);blend.freeze_panes(4,1)
            pct=w.add_format({'num_format':'0.00%','font_name':'PingFang SC','align':'center','valign':'vcenter','font_color':INK})
            blend.merge_range('A1:H1',pre+t['title']+'   /   '+t['class_name']+'   ·   认证综合达成度试算',a['title'])
            blend.set_row(0,36)
            blend.merge_range('A2:H2',f"管理员发布 {'全课' if p.get('scope')=='course' else 'S'}{p['sid']}    有效问卷 {p['received']} / {p['capacity']}    发布于 {p['at']}    教师 {t['teacher_name']}    V{t['version']}",a['sub'])
            blend.merge_range('A3:H3','每个目标先合成考核值和自评值，再按大纲目标权重加总。自评值源于有效答卷，保留计算精度。学生个人成绩不受影响。',a['note'])
            blend.set_row(2,38)
            blend.write_row(3,0,['课程目标','考核值','自评值','考核占比','自评占比','综合值','目标权重','综合贡献'],a['head'])
            for k,item in enumerate(auto['goals']):
                rr=4+k;u=rr+1;source=row+2+k
                blend.write(rr,0,item['label'],a['field']);blend.set_row(rr,34)
                blend.write_formula(rr,1,f"='班级汇总'!C{source}",a['goal'],avg['goals'][k])
                if 'units' in p:
                    blend.write_formula(rr,2,f"={p['units'][k]}/(5*{p['received']})",a['goal'],mix['student'][k])
                else:blend.write_number(rr,2,mix['student'][k],a['goal'])
                blend.write_formula(rr,3,f'=1-E{u}',pct,mix['assessment_percent']/100)
                if k:blend.write_formula(rr,4,'=$E$5',pct,mix['student_percent']/100)
                else:blend.write_number(rr,4,mix['student_percent']/100,pct)
                blend.write_formula(rr,5,f'=B{u}*D{u}+C{u}*E{u}',a['overall'],mix['goals'][k])
                blend.write_formula(rr,6,f"='班级汇总'!B{source}",pct,item['weight']/100)
                blend.write_formula(rr,7,f'=F{u}*G{u}',a['goal'],mix['contributions'][k])
            end=4+m
            blend.write(end,0,'大纲加权',a['head'])
            for c,key,val in [(1,'B',avg['overall']),(2,'C',mix['student_overall'])]:
                blend.write_formula(end,c,f'=SUMPRODUCT({key}5:{key}{end},G5:G{end})',a['overall'],val)
            blend.merge_range(end,3,end,4,'认证综合值',a['sub'])
            blend.write_formula(end,5,f'=SUM(H5:H{end})',a['overall'],mix['overall'])
            blend.write_formula(end,6,f'=SUM(G5:G{end})',pct,1)
            blend.write_formula(end,7,f'=F{end+1}',a['overall'],mix['overall'])
            blend.write(end+1,0,'综合最低值',a['sub'])
            blend.write_formula(end+1,1,f'=MIN(F5:F{end})',a['overall'],mix['minimum'])
            blend.merge_range(end+1,2,end+1,7,'归档核对时的最低目标　'+mix['lowest']+'　　比例调整请由管理员在教师签名前操作。',a['note'])
            summary.write('A3','认证综合值',a['sub'])
            summary.write_formula('B3',f"='认证综合达成度'!F{end+1}",a['overall'],mix['overall'])
            summary.write('C3','综合最低值',a['sub'])
            summary.write_formula('D3',f"='认证综合达成度'!B{end+2}",a['overall'],mix['minimum'])
            summary.merge_range('E3:F3',f"考核 {mix['assessment_percent']:g}% ＋ 自评 {mix['student_percent']:g}% · 试算",a['sub'])
            summary.write('C4','考核加权值',a['head']);summary.write('D4','考核评价',a['head'])
            summary.write('D6','考核最低值',a['sub']);summary.write(row,2,'考核达成度',a['head'])
        review=sheet(w,'分析报告',[23,36,26,15,15,15]+([15] if mix else []))
        final_col=6 if mix else 5
        review.set_portrait();review.fit_to_pages(1,1);review.hide_gridlines(2)
        review.merge_range(0,0,0,final_col,t['title']+('   ·   班级核对表    /    ' if t.get('course') else '   ·   课程目标达成度分析报告    /    ')+t['class_name']+f"    V{t['version']}",a['title'])
        review.merge_range(1,0,1,final_col,f"管理员发布 {'全课' if p.get('scope')=='course' else 'S'}{p['sid']}    有效问卷 {p['received']} / {p['capacity']}    {detail}",a['note'])
        review.set_row(1,40)
        if p.get('scale')=='likert5-v1':
            review.merge_range(8+len(auto['goals']),0,8+len(auto['goals']),final_col,'五级自评值 = A占比 × 1 ＋ B占比 × 0.8 ＋ C占比 × 0.6 ＋ D占比 × 0.4 ＋ E占比 × 0.2。按每题有效答卷计算。',a['note'])
            review.set_row(8+len(auto['goals']),40)
        review.write_row(2,0,['课程目标','指标点','毕业要求','考核达成度','自评值','目标权重'],a['head'])
        if mix:review.write(2,6,'综合值',a['head'])
        for i,item in enumerate(auto['goals']):
            rr=i+3
            review.write_row(rr,0,[item['label'],item['indicators'],item['majors']],a['field'])
            review.write_row(rr,3,[avg['goals'][i],item['self_score']],a['goal'])
            review.write(rr,5,item['weight']/100,a['percent']);review.set_row(rr,70)
            if mix:review.write_formula(rr,6,f"='认证综合达成度'!F{i+5}",a['overall'],mix['goals'][i])
        for rr,(heading,note) in enumerate([('数据提示',auto['finding']),*( [('全课分析','第五部分与签批见本学期课程总报告。')] if t.get('course') else zip(rep['sections'],rep['answers']))],3+len(auto['goals'])):
            review.write(rr,0,heading,a['sub'])
            review.merge_range(rr,1,rr,final_col,note or '待教师填写',a['note']);review.set_row(rr,38+18*(len(note)//40))
    w.close()
    return f.getvalue()

def pdf_font():
    user=os.environ.get('PE_FONT')
    for f,idx in [(user,int(os.environ.get('PE_FONT_INDEX','0'))),('/System/Library/Fonts/STHeiti Light.ttc',1),
                  ('/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc',0),('C:/Windows/Fonts/simsun.ttc',0)]:
        if f and Path(f).is_file():
            pdfmetrics.registerFont(TTFont('GradeCN',f,subfontIndex=idx))
            return 'GradeCN'
    return None
FONT=pdf_font()

def pdf(t):
    if not FONT: raise ValueError('请配置可嵌入的中文字体 PE_FONT 后重新确认，数据已保留')
    r=t['rule'];d=t['data'];avg=d['avg'];n=len(r['fields']);m=len(r['goals'])
    signatures={e['role']:e for e in t['events'] if e['version']==t['version'] and e['action'] in ('submit','approve','confirm') and e['signature']}
    if not all(role in signatures for role in STEPS):raise ValueError('本版三个环节签名不全，不能归档')
    f=BytesIO();width,height=landscape(A4);can=Canvas(f,pagesize=(width,height),pageCompression=1)
    can.setTitle(r['title']+' · '+t['class_name']+' · 课程成绩与目标达成度')
    can.setAuthor('体育教育（师范）课程评价系统')
    L=34;W=width-2*L;R=L+W;per=16;pages=1+(d['count']+per-1)//per+bool(d.get('teaching'))
    def box(x,y,w,h,color):
        can.setFillColor(HexColor(color));can.rect(x,height-y-h,w,h,fill=1,stroke=0)
    def text(x,y,s,size=10,c=INK,align='left',cap=None):
        s=str(s); can.setFillColor(HexColor(c))
        if cap:size=min(size,cap*size/max(pdfmetrics.stringWidth(s,FONT,size),1))
        can.setFont(FONT,size)
        {'left':can.drawString,'right':can.drawRightString,'center':can.drawCentredString}[align](x,height-y,s)
    def header(p,title):
        box(L,23,4,13,GREEN)
        text(L+11,34,'体育科学学院    /    体育教育（师范）    /    课程评价',10,GREEN)
        flag='模拟数据 · 测试签名    |    ' if t['demo'] else ''
        if t.get('course_ref'):flag+='课程签批 '+t['course_ref']+'  ·  成绩附件   /   '
        text(R,34,flag+'归档编号  '+t['uid']+'-V'+str(t['version']),9,GRAY,'right')
        text(L,66,r['title']+'   /   '+title,19,INK,cap=W-155)
        text(R,65,t['code'],12,GREEN,'right')
        text(L,88,'    ·    '.join([t['term'],t['class_name'],'任课教师 '+t['teacher_name'],str(d['count'])+' 人']),10,GRAY,cap=W-170)
        text(R,88,'确认于  '+signatures['dept']['time'],9,GRAY,'right')
        box(L,560,W,.7,'#BDD4CE')
        text(L,577,f'规则 {r["version"]}    ·    教学大纲第 {r["page"]} 页起    ·    达成度满值为 1    ·    显示值经四舍五入，计算使用原始分数',8.5,GRAY)
        text(R,577,f'{p}   /   {pages}',9,GRAY,'right')
    def line(y,items,sizes,h=23,head=False,odd=False,highlight=(),font=10):
        x=L
        box(L,y,W,h,GREEN if head else PALE if odd else '#FFFFFF')
        for j,(v,w) in enumerate(zip(items,sizes)):
            if not head and j in highlight:box(x,y,w,h,MINT)
            text(x+w/2,y+h/2+font*.34,v,font,'#ffffff' if head else GREEN if j in highlight else INK,'center',w-7)
            x+=w
        box(L,y+h-.45,W,.45,'#D9E6E2')
        return y+h
    header(1,'课程目标达成度评价表')
    mix=((t.get('report') or {}).get('automatic') or {}).get('fusion')
    def mark(x):return '—' if x is None else f'{x:.2f}'
    compact=n>6
    metrics=[('班级总评均分','不折算' if r.get('no_total') else mark(avg['total'])),('考核加权值',f'{display4(avg["overall"])}'),
             ('考核最低值  ·  '+low_text(avg),f'{display4(min(avg["goals"]))}')]
    if mix:
        metrics[2]=(f"认证综合值 · 试算    考核 {mix['assessment_percent']:g}% ＋ 自评 {mix['student_percent']:g}%",
                    f"{display4(mix['overall'])}     /     综合最低值  {mix['lowest']}   {display4(mix['minimum'])}")
    for i,(label,v) in enumerate(metrics):
        x=L+[0,188,390][i]; w=[180,194,W-390][i]
        box(x,103,w,43,MINT if i==1 else PALE)
        text(x+11,119,label,9,GRAY);text(x+11,138,v,14 if i!=2 else 10,GREEN if i<2 else GRAY,cap=w-20)
    text(L,170,'01    各考核环节得分与总评',11,GREEN)
    widths=[W*.23]+[W*.77/n]*n
    y=line(181,['考核环节']+r['fields'],widths,22,True)
    for j,(label,vals) in enumerate([('总评权重',[f'{v:g}%' if v else '—' for v in r['grade']]),('原始均分',[f'{x:.2f}' for x in avg['values']]),('加权后均分',[mark(x) for x in avg['parts']])]):
        y=line(y,[label]+vals,widths,21,odd=j%2)
    text(L,291,'02    各目标考核值',11,GREEN)
    text(R,291,'考核值 = 各环节均分 ÷ 100 后按本行权重求和     /     考核加权值 = 各目标考核贡献之和',9,GRAY,'right')
    ws=[63]+[(W-63-255)/n]*n+[85]*3
    y=line(302,['目标']+r['fields']+['目标权重','考核值','考核贡献'],ws,23,True)
    for k,mat in enumerate(r['mat']):
        y=line(y,[f'L{k+1}']+[f'{v or 0:g}%' for v in mat]+[f'{r["goals"][k]:g}%',f'{display4(avg["goals"][k])}',f'{display4(avg["contributions"][k])}'],ws,22,odd=k%2,highlight=(n+2,))
    if r.get('eligibility'):
        text(L,451,'资格核验  '+r['eligibility']+' 此表仅列加权分。',8,GRAY,cap=W)
    elif r['notice']:text(L,451,'核对提示  '+r['notice'],8,GRAY,cap=W)
    for j,role in enumerate(STEPS):
        e=signatures[role];w=(W-20)/3;x=L+j*(w+10)
        box(x,466,w,82,PALE);box(x,466,w,1,GREEN)
        caption=('任课教师' if role=='teacher' and t.get('teaching_ref') else '课程负责人' if role=='teacher' and t.get('course_ref') else ROLES[role])+('（兼任）' if role in t.get('shared_roles',[]) else '')
        text(x+9,483,caption+'  ·  '+e['label'],9.5,GREEN,cap=w-105)
        text(x+w-9,483,e['time'],8.5,GRAY,'right')
        text(x+9,512,e['name'],10,INK,cap=82)
        can.setStrokeColor(HexColor('#183847'));can.setLineWidth(1.25);can.setLineJoin(1);can.setLineCap(1)
        for path in e['signature']:
            pen=can.beginPath()
            for m1,(px,py) in enumerate(path):
                (pen.lineTo if m1 else pen.moveTo)(x+w-142+px*126,height-486-py*42)
            can.drawPath(pen)
        text(x+9,540,e['note'] or '已签名',8,GRAY,cap=w-17)
    can.showPage()
    for off in range(0,d['count'],per):
        header(2+off//per,'学生得分明细表')
        text(L,115,'按首页考核环节顺序列出原始分，各项折算见 Excel 学生明细。' if compact else '每个考核环节列出原始分 / 折算分。L1 等为个人目标诊断值，班级评价见首页。',10,GREEN)
        text(R,115,'仅分析课程目标' if r.get('no_total') else '总评满分 100 分',9,GRAY,'right')
        weights=[88,66]+[(W-88-66-62-49*m)/n]*n+[62]+[49]*m
        y=line(130,['学号','姓名']+[f'项{i+1}' if compact else f'{k} {v:g}%' if v else k for i,(k,v) in enumerate(zip(r['fields'],r['grade']))]+['总评']+[f'L{k+1}' for k in range(m)],weights,26,True,font=9)
        for z,p in enumerate(d['rows'][off:off+per]):
            y=line(y,[p['sid'],p['name']]+[mark(a) if compact or b is None else f'{a:.2f} / {b:.2f}' for a,b in zip(p['values'],p['parts'])]+[mark(p['total'])]+[f'{display4(v)}' for v in p['goals']],weights,23,odd=z%2==1,highlight=(2+n,),font=9)
        if off+per>=d['count']:
            line(y,['全班均值',str(d['count'])+' 人']+[mark(a) if compact or b is None else f'{a:.2f} / {b:.2f}' for a,b in zip(avg['values'],avg['parts'])]+[mark(avg['total'])]+[f'{display4(v)}' for v in avg['goals']],weights,24,odd=True,highlight=tuple(range(3+n+m)),font=9)
        can.showPage()
    if d.get('teaching'):
        header(pages,'教师反思与改进记录')
        for j,key in enumerate(COMMENT_FIELDS):
            y=128+j*160
            text(L,y,key,13,GREEN)
            box(L,y+15,W,100,PALE)
            v=d['teaching'].get(key,'未填写')
            for n1,k in enumerate(range(0,len(v),60)):
                text(L+14,y+42+24*n1,v[k:k+60],11,INK,cap=W-28)
        text(L,486,'此页为任课教师的教学记录。学生独立评价另行汇总。',10,GRAY)
        can.showPage()
    can.save()
    return f.getvalue()

def teaching_sheet(w,a,comments):
    tab=sheet(w,'教学记录',[20,88]);tab.hide_gridlines(2)
    tab.write_row(0,0,['项目','教师选填，每项 150 字以内。学生评价由管理端另行组织。'],a['head'])
    tab.set_row(0,38)
    for i,k in enumerate(COMMENT_FIELDS,1):
        tab.write(i,0,k,a['field']);tab.write(i,1,comments.get(k,''),a['note'])
        tab.set_row(i,95)
