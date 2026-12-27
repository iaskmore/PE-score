"""学院统一版课程报告。归档仅取签批快照，空白样张仅读课程大纲。"""
from decimal import Decimal, ROUND_HALF_UP
from datetime import datetime,timedelta,timezone
from io import BytesIO
from pathlib import Path
import os
import re

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from exports import FONT
from reports import TEMPLATE_VERSION
from scoring import STEPS, ROLES, display4 as val

W, H = A4
L, R = 38, W-38
B = R-L
END = 774
NAVY, INK, TEXT, SUB = '#102F43', '#153648', '#223F50', '#486474'
GREEN, TEAL, MINT = '#00695F', '#138C82', '#E6F5F1'
COPPER, ORANGE, SAND = '#90420E', '#D37731', '#FFF0DE'
WHITE, PALE, LINE = '#FFFFFF', '#F2F6F8', '#D6E1E5'
LEVELS = ('完全实现','较好实现','基本实现','较差实现','完全没有实现')
SCALE = ('#00695F','#42B3A5','#B9D9D8','#EAAC63','#A64828')
CN_BOLD = FONT
if not os.getenv('PE_FONT') and Path('/System/Library/Fonts/STHeiti Medium.ttc').is_file():
    pdfmetrics.registerFont(TTFont('CourseBold','/System/Library/Fonts/STHeiti Medium.ttc',subfontIndex=1))
    CN_BOLD = 'CourseBold'


def mark(v):
    return str(Decimal(str(v)).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)) if v is not None else '—'


def pct(v):
    return '待核' if v is None else f'{v:g}%'


def lines(value, width, size, font=FONT):
    """按字宽换行，避免标点独占行首、拆分小数或把一个字留到下一行。"""
    result = []
    for raw in str(value or '').splitlines():
        buf = ''
        for word in re.findall(r'[A-Za-z0-9.]+%?|.',raw):
            for tok in ([word] if pdfmetrics.stringWidth(word,font,size)<=width else word):
                if buf and pdfmetrics.stringWidth(buf+tok,font,size)>width:
                    pre = ''
                    if len(buf)>2 and (tok in '，。；、！？）”】》' or buf[-1] in '（“【《'):
                        pre, buf = buf[-1], buf[:-1]
                    result.append(buf.rstrip())
                    buf = pre
                buf = (buf+tok).lstrip()
        if buf:
            if len(buf)<4 and result and len(result[-1])>12:
                br = max(result[-1].rfind(ch) for ch in '。，、')
                if br>len(result[-1])*.55 and br<len(result[-1])-2:
                    result[-1],buf = result[-1][:br+1],result[-1][br+1:]+buf
            result.append(buf)
    return result


def concise(name):
    m = re.fullmatch(r'体育教育\s*(\d+)\s*班',name)
    return m[1]+' 班' if m else name


class Sheet:
    """A4 纸面坐标从左上角开始。数字同宽对齐，文字、图表均为矢量。"""
    def __init__(self,title):
        self.stream = BytesIO()
        self.c = Canvas(self.stream,pagesize=A4,pageCompression=1,invariant=1)
        # 冻结报告使用签批时刻，空白样张只记录导出日期，不写入 PDF 库的默认纪元。
        stamp = getattr(self,'when','')
        if re.fullmatch(r'\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}',stamp):
            date = 'D:'+re.sub('[^0-9]','',stamp)+"+08'00'"
        else:
            date = datetime.now(timezone(timedelta(hours=8))).strftime('D:%Y%m%d')
        self.c.setDateFormatter(lambda *_: date)
        self.c.setCreator('体育教育课程评价系统')
        self.c.setTitle(title)
        self.c.setAuthor('体育科学学院')
        self.c.setSubject('课程目标达成度分析报告 · 学院统一模板 '+TEMPLATE_VERSION)

    def box(self,x,y,w,h,color,r=0):
        self.c.setFillColor(HexColor(color))
        if r:
            self.c.roundRect(x,H-y-h,w,h,r,stroke=0,fill=1)
        else:
            self.c.rect(x,H-y-h,w,h,stroke=0,fill=1)

    def rule(self,y,x=L,end=R,color=LINE):
        self.box(x,y,end-x,.65,color)

    def text(self,x,y,content,size=10,color=TEXT,cap=None,align='left',bold=False,numeric=False):
        s = str(content)
        font = ('Helvetica-Bold' if bold else 'Helvetica') if numeric else CN_BOLD if bold else FONT
        if cap:
            size = min(size, size*cap/max(1,pdfmetrics.stringWidth(s,font,size)))
        self.c.setFillColor(HexColor(color))
        self.c.setFont(font,size)
        if bold and font==FONT:
            width = pdfmetrics.stringWidth(s,font,size)
            left = x-({'left':0,'center':.5,'right':1}[align]*width)
            self.c.saveState()
            self.c.setStrokeColor(HexColor(color))
            self.c.setLineWidth(.19)
            word = self.c.beginText(left,H-y)
            word.setTextRenderMode(2)
            word.textOut(s)
            self.c.drawText(word)
            self.c.restoreState()
        else:
            put = {'left':self.c.drawString,'center':self.c.drawCentredString,'right':self.c.drawRightString}[align]
            put(x,H-y,s)

    def para(self,x,y,words,size=10,color=TEXT,step=15):
        for s in words:
            self.text(x,y,s,size,color)
            y += step
        return y

    def right(self,y,s,size=9,color=SUB,cap=245,bold=False):
        self.text(R,y,s,size,color,cap,'right',bold)

    def brand(self,title,aside):
        for i,c in enumerate((NAVY,TEAL,'#8ACEBF')):
            self.c.setStrokeColor(HexColor(c))
            self.c.setLineWidth(3.5)
            self.c.line(L+1+i*6,H-40,L+6+i*6,H-29)
        self.text(L+27,38,title,10,INK,325,bold=True)
        self.right(38,aside,9.2,GREEN,175,True)
        self.rule(53)

    def head(self,y,title,aside=''):
        self.text(L,y+15,title,14,INK,266,bold=True)
        self.right(y+14,aside,8.9,SUB,244)
        return y+26

    def table(self,y,widths,cells,h=25,*,style='row',align=(),strong=(),size=9.8):
        """宽度用相对数，表头、明细和合计保持同一列轴。"""
        bg={'head':PALE,'low':SAND,'sum':MINT,'shade':'#F8FAFB'}.get(style)
        if bg:
            self.box(L,y,B,h,bg,2)
        x = L
        for i,(unit,s) in enumerate(zip(widths,cells)):
            w = B*unit/sum(widths)
            a = align[i] if i<len(align) else 'right'
            numeric = style!='head' and bool(re.fullmatch(r'([0-9L.]+%?)',str(s)))
            color = {'head':SUB,'low':COPPER,'sum':GREEN}.get(style,GREEN if i in strong else TEXT)
            words = s if isinstance(s,list) else [s]
            for j,word in enumerate(words):
                self.text(x+7 if a=='left' else x+w-7 if a=='right' else x+w/2,
                          y+h/2+size*.338+(j-(len(words)-1)/2)*12,word,size,color,w-11,a,
                          style in ('head','sum','low') or i in strong,numeric)
            x += w
        if style not in ('head','sum'):
            self.rule(y+h)
        return y+h

    def finish(self):
        self.c.showPage()
        self.c.save()
        return self.stream.getvalue()


class Report(Sheet):
    sample = False

    def __init__(self,t,signs,when):
        self.single = not t.get('is_course')
        self.teach, self.summary = bool(t.get('is_teaching')),bool(t.get('is_summary'))
        if self.single:
            # 兼容未纳入课程汇总的独立教学班。
            row = dict(name=t['class_name'],teacher=t['teacher_name'],teacher_id=None,
                       count=t['data']['count'],avg=t['data']['avg'])
            t = dict(t,classes=[row],leader_name=t['teacher_name'],leader=None,count=row['count'])
        self.t, self.signs, self.when = t,signs,when
        self.r, self.avg, self.rep = t['rule'],t['data']['avg'],t['report']
        self.p, self.auto = self.rep['publication'],self.rep['automatic']
        self.f, self.goals = self.auto['fusion'],self.auto['goals']
        self.n, self.cls = len(self.goals),t['classes']
        self.low = next(i for i,o in enumerate(self.goals) if o['minimum'])
        self.common = self.p.get('scope')=='course'
        self.scope = '本班' if self.single else '所教班级' if self.teach else '全课'
        self.owner = '任课教师' if self.teach or self.single else '课程负责人'
        self.result_label = '本班综合达成度' if self.single else '所教班级综合达成度' if self.teach else '课程整体达成度'
        self.label = '教学班报告' if self.single else ('教师分报告  /  '+t['leader_name']) if self.teach else '课程整体报告'
        self.trial = t['code']=='27D52580' and t.get('demo') and self.r['mat'][3]==[10,90,0]
        self.grade = '、'.join(dict.fromkeys(z['grade'] for z in self.cls if z.get('grade')))
        self.term = t['term'].removesuffix('（模拟）') if t.get('demo') else t['term']
        self.badge = '模拟数据   /   ' if t.get('demo') else ''
        self.pages = 0
        super().__init__(t['title']+' · 课程目标达成度分析报告 · '+self.label)

    def goal(self,j):
        return ' '.join(self.goals[j]['label'].split())

    def page(self,chapter):
        if self.pages:
            self.c.showPage()
        self.pages += 1
        tag = 'pg'+str(self.pages)
        self.c.bookmarkPage(tag)
        self.c.addOutlineEntry(chapter,tag)
        self.brand('体育科学学院    /    体育教育（师范）    /    '+(self.t['title'] if self.pages>1 else '课程评价'),
                   self.badge+self.label)
        self.rule(788)
        if self.sample:
            info = f"{self.r['code']}    /    大纲 {self.r['version']}    /    空白样张，不能用于签批"
        else:
            ref = f"班级 {self.t['id']}" if self.single else f"C{self.t.get('course_id',self.t['id'])}"
            if self.teach:
                ref += '  /  '+self.t['id'].upper()
            info = f"{self.t['code']}    /    {ref}    第 {self.t['version']} 版    /    归档 {self.when}"
        self.text(L,806,info,8.5,SUB,303)
        if self.t.get('demo'):
            self.text(R-151,806,'仅供试阅',8.5,COPPER,53,'right')
        self.text(R-63,806,'学院模板 '+TEMPLATE_VERSION,8.6,GREEN,80,'right',True)
        self.text(R-22,806,f'{self.pages:02d}  /',10,NAVY,43,'right',True,True)
        self.c.doForm('TotalPages')

    def finish(self):
        self.c.beginForm('TotalPages',0,0,W,H)
        self.text(R,806,f'{self.pages:02d}',10,SUB,20,'right',False,True)
        self.c.endForm()
        return super().finish()

    def overview(self):
        self.page('结果速览')
        t,f,a,p = self.t,self.f,self.avg,self.p
        j = self.low
        long_title = pdfmetrics.stringWidth(t['title'],CN_BOLD,21)>250
        self.text(L,94,t['title'],26,NAVY,320 if long_title else 265,bold=True)
        self.right(93,'课程目标达成度分析报告',18.5,INK,182 if long_title else 235,True)
        self.text(L,119,'    /    '.join(x for x in (self.term,self.grade) if x),10,SUB,262)
        if self.sample:
            self.right(119,'学院统一模板 '+TEMPLATE_VERSION+'    /    空白样张',10,GREEN,220)
            metrics = [('课程整体达成度',None),('考核加权值',None),('自评加权值',None)]
        else:
            who = t['class_name'] if self.single else f"{len(self.cls)} 个班"
            if self.summary:
                who = f"{len(t['faculty'])} 位教师   ·   "+who
            size_note = f"{who}  ·  {t['count']} 人"
            byline = f"{self.owner}  {t['leader_name']}  ·  {size_note}"
            if pdfmetrics.stringWidth(byline,FONT,8.5)>245:
                byline = f"{t['leader_name']}  ·  {size_note}"
            self.right(119,byline,10,INK,245)
            metrics = [(self.result_label,f['overall']),
                       ('考核加权值   '+pct(p['assessment_percent']),a['overall']),
                       ('自评加权值   '+pct(p['student_percent']),f['student_overall'])]
        self.box(L,140,B,86,NAVY,8)
        for i,(label,v) in enumerate(metrics):
            x = L+[18,214,378][i]
            if i:
                self.box(x-20,157,.65,51,'#426071')
            self.text(x,165,label,10,'#C8E3E6',139,bold=True)
            if self.sample:
                self.rule(203,x,x+94,'#7294A1')
            else:
                self.text(x,206,val(v),34 if not i else 24,'#9DF0D7' if not i else WHITE,bold=True,numeric=True)
        if self.sample:
            self.text(L,249,f"课程目标  {self.n} 项    /    考核环节  {len(self.r['fields'])} 项",10,TEXT,260)
            self.right(249,'大纲口径待核定' if self.r.get('pending') else '成绩与评价发布后自动计算',10,COPPER if self.r.get('pending') else GREEN)
        else:
            self.text(L,249,self.grade_label()+f"    /    有效成绩  {t['count']} 人",10,TEXT,248)
            self.right(249,('全课匿名自评' if self.common else '匿名自评')+f"  {p['received']} 份    /    回收率  {self.auto['rate']:.1f}%",10,TEXT,253)
        self.rule(264)
        self.head(280,'各目标达成情况','先按目标合成考核与自评，再按目标权重汇总')
        y = 311
        self.box(L,y,B,25,PALE,3)
        for x,s in [(L+10,'课程目标'),(L+140,'权重'),(L+194,'考核'),(L+251,'自评'),(L+315,'综合值'),(L+349,'0'),(R-12,'1')]:
            self.text(x,y+16,s,9.3,SUB,116,'left' if x==L+10 else 'right',True)
        self.rule(y+12,L+355,R-23,'#ABBDC7')
        y += 25
        h = min(80,220/self.n)
        for i,o in enumerate(self.goals):
            low = o.get('minimum',False)
            if low:
                self.box(L,y,B,h,SAND,2)
                self.box(L,y,2.5,h,ORANGE)
            color = COPPER if low else GREEN
            self.text(L+10,y+h/2+3.6,self.goal(i),10.2,COPPER if low else INK,99,bold=True)
            if self.sample:
                self.text(L+140,y+h/2+3,pct(o['weight']),10,TEXT,42,'right',True)
                for off in (194,251,315):
                    self.text(L+off,y+h/2+3,'—',10,SUB,44,'right')
                self.rule(y+h/2,L+347,R-12)
                y += h
                self.rule(y)
                continue
            for k,(end,n) in enumerate(((140,pct(o['weight'])),(194,val(a['goals'][i])),(251,val(f['student'][i])),(315,val(f['goals'][i])))):
                self.text(L+end,y+h/2+3.6,n,11.8 if k==3 else 10.6,color if k==3 else TEXT,49,'right',k==3,True)
            self.box(L+346,y+h/2-3,B-361,6,'#DFE8E9',3)
            width = (B-361)*f['goals'][i]
            if width:
                self.box(L+346,y+h/2-3,width,6,ORANGE if low else TEAL,min(width/2,3))
            y += h
            self.rule(y)
        if self.sample:
            self.sample_focus(y)
            return
        if self.r.get('threshold'):
            level = '    '.join(f"L{i+1} {o['level']}" for i,o in enumerate(self.goals))
            self.text(L,y+19,'按大纲判定考核值     '+level,9.1,SUB,B)
        else:
            self.text(L,y+19,'大纲未单列达成线，仅报告数值。橙色标出综合值最低的目标。',9.2,SUB,B)
        y = 600
        self.box(L,y,B,114,'#F3F7F7',6)
        heading = (self.goal(j) if '、' not in f['lowest'] else f['lowest']+' 并列')
        self.text(L+14,y+25,'最低目标    '+heading,12.1,COPPER,357,bold=True)
        self.text(R-14,y+26,val(f['minimum']),17,COPPER,110,'right',True,True)
        weights = self.r['mat'][j]
        k = max(range(len(weights)),key=lambda i:((100-a['values'][i])*(weights[i] or 0),weights[i] or 0))
        desc = (f"L{j+1} 考核中，{self.r['fields'][k]}占 {pct(weights[k])}，均分 {mark(a['values'][k])} 分。"
                f"可复核该项原始评分记录。")
        self.text(L+14,y+51,desc,10,TEXT,B-28)
        self.rule(y+65,L+14,R-14)
        i = max(range(self.n),key=lambda i:abs(f['student'][i]-a['goals'][i]))
        diff = f['student'][i]-a['goals'][i]
        gap = ('自评比考核'+('高 ' if diff>0 else '低 ')+val(abs(diff))) if val(abs(diff))!='0.0000' else '自评与考核接近'
        evidence = ('各目标的考核与自评数值一致。' if not diff else '考核与自评差距最大    '+self.goal(i)+'，'+gap+'。')
        self.text(L+14,y+90,evidence,10,TEXT,B-28)
        rule = ('所教班级按学生原始成绩合并。' if self.teach else '全课合并所有教学班的原始成绩，按学生人数汇总。')
        rule += ('全课匿名自评只计一次，不按教师或班级拆分。' if self.common else '自评按各班有效答卷合并。')
        if self.single:
            rule = '本班按学生原始成绩汇总考核。自评按管理员已发布的有效问卷计算。'
        self.text(L,738,rule,9.4,SUB,B)
        if self.trial:
            self.text(L,758,'试算说明    篮球 L4 暂按课堂 10%、理论 90%、技术 0% 计算，待学院核定。',9.5,COPPER,B,bold=True)
        else:
            self.text(L,758,'学生自评只用于课程目标分析，不改变个人总评成绩。',9.4,SUB,B)

    def grade_label(self):
        if self.r.get('no_total'):
            return '不折算个人总评'
        if self.r.get('recorded'):
            return '教务核定均分  '+mark(self.avg['total'])+' 分'
        if self.sample:
            return '按大纲权重折算'
        return '总评均分  '+mark(self.avg['total'])+' 分'

    def footnote(self,y,s,color=SUB):
        spans = lines(s,B,8.9)
        self.para(L,y+10,spans,8.9,color,12)
        return y+12*len(spans)+1

    def heading_page(self,title,sub=''):
        self.page(title)
        return self.head(69,title,sub)

    def basis(self):
        """按实际字宽测量指标点和考核项。计算依据与权重表整块换页。"""
        r = self.r
        wide = len(r['fields'])>6
        dense = self.n>=5 or len(r['fields'])>=5
        gap = 9 if dense else 17
        self.page('一至三  课程目标与考核依据')
        y = self.head(69,'一   课程目标与毕业要求',f"教学大纲 {r['version']}    /    目录第 {r['page']} 页起")
        for i,o in enumerate(self.goals):
            lhs = lines(o['text'],236,8.9)
            rhs = lines(o['indicators'].replace('　','   '),B-275,8.8)
            h = max(32 if dense else 40,(20 if dense else 22)+12*max(len(lhs),len(rhs)))
            if y+h>END-34:
                y = self.heading_page('一   课程目标与毕业要求（续）')
            self.rule(y)
            self.text(L,y+h/2+3,'L'+str(i+1),11,GREEN,26,bold=True,numeric=True)
            for x,label,body,cap in ((L+29,self.goal(i).split(' ',1)[-1],lhs,236),(L+275,o['majors'],rhs,B-275)):
                top = y+h/2+3-6*len(body)
                self.text(x,top,label,10.4 if x==L+29 else 9.6,INK,cap,bold=True)
                self.para(x,top+13,body,8.9 if x==L+29 else 8.8,SUB,12)
            y += h
        self.rule(y)
        if r.get('linknote'):
            y = self.footnote(y+4,r['linknote'])
        # 总评、另录的目标项及教育研习的无总评模式分别显示。
        widths = [234,96,96,93]
        rows=[]
        for i,name in enumerate(r['fields']):
            evidence = self.auto['evidence'][i]
            words = lines(name,215,9.8)
            weight = pct(r['grade'][i]) if r['grade'][i] else '仅目标'
            mean = '—' if self.sample else mark(self.avg['values'][i])
            part = '—' if self.sample else mark(self.avg['parts'][i])
            notes = lines(evidence,215,8.6)
            h = max(21 if dense else 24,10+12*(len(words)+len(notes)))
            rows.append(([words if not notes else '',weight,mean,part],h,words,notes))
        detail = r.get('detail') or ''
        if r.get('recorded'):
            detail = '个人总评由教务单独核定。'+detail
        title = '二   考核依据与总评构成'
        aside = self.grade_label()
        need = sum(item[1] for item in rows)+60+12*len(lines(detail,B,8.9))
        y = self.heading_page(title,aside) if y+gap+need>END else self.head(y+gap,title,aside)
        y = self.table(y,widths,['考核环节','总评权重','原始均分','折算均分'],23,style='head',align=['left'],size=9.3)
        for row,h,words,notes in rows:
            if notes:
                self.para(L+7,y+14,words,9.8,TEXT,12)
                self.para(L+7,y+14+12*len(words),notes,8.6,SUB,12)
            y = self.table(y,widths,row,h,align=['left'],strong=[3])
        if detail:
            y = self.footnote(y+4,detail)
        self.weights(y+gap,wide,dense)

    def weights(self,y,wide,dense):
        r = self.r
        title = '三   各考核环节对目标的权重'
        notes = []
        if self.trial:
            notes.append('篮球 L4 大纲原列合计 90%。本次试算按 10%、90%、0% 补足，正式使用前须由学院核定。')
        elif r.get('notice') and r['notice']!=r.get('linknote'):
            notes.append(r['notice'].replace('。。','。'))
        if any(group is not None and None in group for group in r['mat']):
            notes.append('“—”表示大纲未分配该项权重。')
        display_notes = ' '.join(notes)
        rows = []
        all_pending = self.sample and all(row is None for row in r['mat'])
        if all_pending:
            # 已有目标权重仍列在首页，缺失的对应关系不打印成整页相同的“待核”。
            widths = [131,388]
            heads = ['核对范围','学院需确认的内容']
            aside = '未核定前不填入权重'
            targets = r.get('audit',{}).get('targets',[])
            matter = ('明确成绩如何换算至'+'、'.join(targets)+'。' if targets else
                      '确认各目标的分值分配及对应考核项目，区分卷面分值与目标权重。')
            rows.append(([f'L1 至 L{self.n}',lines(matter,370,9.3)],'shade'))
        elif wide:
            # 经学院核定可另采独立成绩，最多 13 个输入项，改为按列读目标。
            widths = [174]+[345/self.n]*self.n
            heads = ['考核环节']+[f'L{i+1}' for i in range(self.n)]
            aside = '按列读取，每个目标的考核权重合计 100%'
            for i,name in enumerate(r['fields']):
                ws = ['待核' if row is None else '—' if row[i] is None else pct(row[i]) for row in r['mat']]
                rows.append(([lines(name,160,9.2),*ws],'row'))
            rows.append((['目标权重',*map(pct,r['goals'])],'sum'))
        else:
            n = len(r['fields'])
            widths = [48]+[397/n]*n+[74]
            heads = ['目标',*[lines(f,397/n-12,8.8,CN_BOLD) for f in r['fields']],'目标权重']
            aside = '按行读取，末列用于汇总课程目标'
            for i,group in enumerate(r['mat']):
                w = ['待核']*n if group is None else ['—' if v is None else pct(v) for v in group]
                kind = 'low' if self.goals[i].get('minimum') else ('shade' if group is None else 'row')
                rows.append(([f'L{i+1}',*w,pct(r['goals'][i])],kind))
        title_h = max(23,10+12*max(len(v) if isinstance(v,list) else 1 for v in heads))
        heights = [max(21 if dense else 24,10+12*len(data[0]) if isinstance(data[0],list) else 0) for data,_ in rows]
        formula_title,expressions = self.examples()
        ex_h = 36+sum(5+14*len(row) for row in expressions)
        need = 26+title_h+sum(heights)+len(lines(display_notes,B,8.9))*12+ex_h+19
        if y+need>END:
            self.page('三  目标权重与计算依据')
            y = 69
            extra = max(0,min(10,(END-y-need)/len(rows)))
            heights = [v+extra for v in heights]
        y = self.head(y,title,aside)
        y = self.table(y,widths,heads,title_h,style='head',align=['left','left'] if all_pending else ['left'],size=8.8)
        for (row,kind),h in zip(rows,heights):
            y = self.table(y,widths,row,h,style=kind,align=['left','left'] if all_pending else ['left'],strong=[] if wide or all_pending else [len(widths)-1],size=9.3)
        if display_notes:
            y = self.footnote(y+4,display_notes,COPPER if r.get('notice') else SUB)
        if y+ex_h+9>END:
            self.page('三  计算依据（续）')
            y = 64
        y = max(y+9,min(END-ex_h-6,y+75))
        self.box(L,y,B,ex_h,MINT,5)
        self.text(L+12,y+19,formula_title,10,GREEN,238,bold=True)
        if not self.sample:
            self.text(R-12,y+19,'系统使用原始精度，展示值已四舍五入。',8.6,SUB,230,'right')
        y += 41
        for row in expressions:
            y = self.para(L+12,y,row,9.5,INK,14)+5

    def examples(self):
        if self.sample:
            title = '待核定项目' if self.r.get('pending') else '计算规则'
            items = (['取分依据待核的目标为 '+'、'.join('L'+str(i+1) for i,row in enumerate(self.r['mat']) if row is None)+'。',
                      '可计算的项目保留原值。未核定的目标不补零，也不对其余目标重新分配权重。',
                      '学院核定并应用相应大纲后，方可生成完整达成度和提交签批。'] if self.r.get('pending') else
                     ['目标考核值  =  各考核环节的百分制均分分别乘以该目标的环节权重，求和后除以 100。',
                      '目标综合值  =  考核值 × 考核占比 ＋ 自评值 × 自评占比。占比以管理员发布的问卷为准。',
                      '课程整体达成度  =  各目标综合值分别乘以大纲中的目标权重后相加。'])
        else:
            title = '计算示例    '+self.goal(self.low)
            items = [self.auto['formulas'][k].replace('认证综合达成度',self.result_label) for k in (0,2,3)]
        return title,[lines(s,B-24,9.5) for s in items]

    def survey(self):
        self.page('四  匿名自评与班级对照')
        p = self.p
        y = self.head(69,'四   认证综合达成度与班级对照','管理员发布后自动汇总' if self.sample else '管理员发布    '+p['at'])
        if self.sample or p.get('counts'):
            y = self.distribution(y)
        else:
            # 旧单班问卷只有已发布的均值。绝不反推或虚构各档人数。
            y = self.head(y+14,'学生自评汇总',f"有效 {p['received']} 份    /    计划 {p['capacity']} 份")
            widths = [210,104,105,100]
            y = self.table(y,widths,['目标','考核值','自评值','综合值'],24,style='head',align=['left'])
            for i,o in enumerate(self.goals):
                y = self.table(y,widths,[self.goal(i),val(self.avg['goals'][i]),val(o['self_score']),val(o['combined'])],
                               32,strong=[3],align=['left'])
            y = self.footnote(y+10,'使用本班已发布的目标自评值。原汇总未附五档人数。')+24
        if self.sample:
            self.sample_tables(y)
            return
        y = self.classes(y)
        if self.summary and len(self.t['faculty'])>1:
            y = self.faculty_table(y+16)
        else:
            y = self.contributions(y+17)
        if self.r.get('threshold'):
            self.footnote(y+8,'考核达成度判定    '+self.r['thresholdText'])
        elif self.single:
            self.footnote(y+8,'综合值按未舍入数据加权汇总。本班数据仅代表当前教学班。')
        else:
            self.footnote(y+8,'各班的考核值供教学比较。'+('最终评价以课程整体达成度为准。' if self.teach else '全课结果按原始成绩汇总，不对各班均值作简单平均。'))

    def distribution(self,y):
        p = self.p
        self.text(L,y+17,'全课匿名自评' if self.common else '匿名自评汇总',11.6,GREEN,bold=True)
        tip = '每个课程目标对应一道题，按各档人数统计' if self.sample else f"有效 {p['received']} 份    /    计划 {p['capacity']} 份    /    回收率 {self.auto['rate']:.1f}%"
        self.right(y+17,tip,9.6,TEXT,325)
        y += 31
        for i,(x,label,wgt) in enumerate(zip([0,98,196,294,394],LEVELS,['1','0.8','0.6','0.4','0.2'])):
            self.box(L+x,y+3,7,7,SCALE[i],1.2)
            self.text(L+x+11,y+10.5,f'{chr(65+i)} {label} ×{wgt}',8.8,TEXT,91 if i<4 else 112)
        y += 22
        widths = [115,39,39,39,39,39,146,63]
        y = self.table(y,widths,['目标','A','B','C','D','E','五级分布','自评值'],23,style='head',align=['left']+['right']*5+['center'],size=9.2)
        height = max(22,min(43,130/self.n))+(5 if len(self.cls)<4 else 0)
        for i in range(self.n):
            x = L+327*B/sum(widths)
            if self.sample:
                self.rule(y+height/2,x,x+122)
                counts,result = ['—']*5,'—'
            else:
                counts,result = p['counts'][i],val(self.f['student'][i])
                for z,n in enumerate(counts):
                    width = (122*B/sum(widths))*n/p['received']
                    if n:
                        self.box(x,y+height/2-4,width,8,SCALE[z])
                        x += width
            y = self.table(y,widths,[self.goal(i),*counts,'',result],height,strong=[7],align=['left'],size=9.6)
        if self.sample:
            self.text(L,y+22,'自评值  =  A 占比 × 1 ＋ B 占比 × 0.8 ＋ C 占比 × 0.6 ＋ D 占比 × 0.4 ＋ E 占比 × 0.2',9.8,GREEN,B,bold=True)
            return y+49
        info = ('全课共用一份汇总，不区分班级或教师。' if self.common else '按各班五档人数相加。')
        self.text(L,y+19,info+'A 至 E 为各档人数，按上列系数加权后除以有效份数。',9.2,SUB,B)
        j = self.low
        counts = p['counts'][j]
        self.text(L,y+38,f"L{j+1} 自评    （{counts[0]} × 1 ＋ {counts[1]} × 0.8 ＋ {counts[2]} × 0.6 ＋ {counts[3]} × 0.4 ＋ {counts[4]} × 0.2）÷ {p['received']} ≈ {val(self.f['student'][j])}",9.8,GREEN,B,bold=True)
        return y+62

    def next_table(self,y,need,title):
        if y+need>END:
            return self.heading_page('四   认证综合达成度与班级对照（续）',title)+6
        return y

    def paged_table(self,y,title,note,widths,labels,rows,*,tail=0,align=('left','left')):
        """按行高分页，重复列名，合计与末行不分离。为表后说明预留空间。"""
        def top(y,continued):
            self.text(L,y+12,title+('（续）' if continued else ''),11.6,GREEN,bold=True)
            self.right(y+12,note,9.2,SUB,309)
            return self.table(y+22,widths,labels,23,style='head',align=align,size=8.9)
        height = sum(h for _,h,_ in rows)
        # 可以单页容纳的表尽量完整保留，超过一页再拆分。
        first = 45+height+tail
        if first>END-101:
            first = 45+sum(h for _,h,_ in rows[:3])
        y = top(self.next_table(y,first,title),False)
        for i,(row,h,style) in enumerate(rows):
            rest = len(rows)-i
            needed = sum(n for _,n,_ in rows[i:])+tail if rest<=2 else h
            if y+needed>END:
                y = top(self.heading_page('四   认证综合达成度与班级对照（续）',title)+6,True)
            y = self.table(y,widths,row,h,style=style,align=align,strong=[len(widths)-1],size=9.5)
        return y

    def class_header(self):
        widths = [82,73,32,43]+[234/self.n]*self.n+[55]
        labels = ['教学班','任课教师','人数','均分',*[f'L{i+1}' for i in range(self.n)],'考核加权']
        return widths,labels

    def classes(self,y):
        widths,labels = self.class_header()
        rows = []
        for row in self.cls:
            a = row['avg']
            name,teacher = lines(row['name'],70,9.5),lines(row['teacher'],61,9.5)
            height = max(31 if len(self.cls)<4 else 24,12*max(len(name),len(teacher))+10)
            data = [name,teacher,row['count'],mark(a['total']),*map(val,a['goals']),val(a['overall'])]
            rows.append((data,height,'row'))
        a = self.avg
        if not self.single:
            rows.append(([self.scope+'汇总','',self.t['count'],mark(a['total']),*map(val,a['goals']),val(a['overall'])],24,'sum'))
        y = self.paged_table(y,'教学班考核对照',f'L1 至 L{self.n} 仅列考核值，不含自评',widths,labels,rows,tail=26)
        if len(self.cls)>1:
            bands = [[s['avg']['goals'][j] for s in self.cls] for j in range(self.n)]
            spread = [max(k)-min(k) for k in bands]
            i = spread.index(max(spread))
            z = bands[i]
            ties = '、'.join(f'L{k+1}' for k,n in enumerate(spread) if abs(n-spread[i])<1e-10)
            span = ('各班各目标的考核值一致。' if not max(spread) else
                    f'班间考核差距最大    {ties} 并列，各相差 {val(spread[i])}。' if '、' in ties else
                    f'班间考核差距最大    {self.goal(i)}    {val(min(z))} 至 {val(max(z))}，相差 {val(spread[i])}。')
            self.text(L,y+18,span,9.3,INK,B)
            y += 23
        return y

    def faculty_table(self,y):
        widths = [105,172,60,86,96]
        rows = []
        for row in self.t['faculty']:
            classes = [concise(s['name']) for s in self.cls if s['teacher_id']==row['leader']]
            cls = '、'.join(classes)
            if pdfmetrics.stringWidth(cls,FONT,9.5)>315:
                cls = f"{row['class_count']} 个教学班，详见班级对照"
            names = lines(row['leader_name'],92,9.5)
            labels = lines(cls,158,9.5)
            h = max(23,12*max(len(labels),len(names))+10)
            rows.append(([names,labels,row['count'],mark(row['average']),val(row['direct'])],h,'row'))
        return self.paged_table(y,'任课教师考核汇总','各教师合并本人所教班级的成绩',widths,
                                ['任课教师','所教班级','人数','总评均分','考核加权值'],rows,tail=36)

    def contributions(self,y):
        h = 32 if len(self.cls)<4 else 24
        y = self.next_table(y,48+h*2+36,'综合达成度复核')
        self.text(L,y+12,'综合达成度复核',11.6,GREEN,bold=True)
        self.right(y+12,'每项目标的综合值乘以该目标权重，再相加',9.2,SUB,337)
        widths = [97]+[338/self.n]*self.n+[84]
        y = self.table(y+22,widths,['项目',*[f'L{i+1}' for i in range(self.n)],'合计'],23,style='head',align=['left'],size=9)
        y = self.table(y,widths,['目标权重',*map(pct,self.r['goals']),'100%'],h,align=['left'])
        y = self.table(y,widths,['加权贡献值',*map(val,self.f['contributions']),val(self.f['overall'])],h,align=['left'],style='sum')
        return y

    def reflections_page(self,continued=False):
        self.page('五  教学分析与持续改进'+('（续）' if continued else ''))
        count = len(self.t['faculty']) if self.summary else 1
        note = self.owner+'填写' if not self.summary else f'{count} 份教师报告均已完成签批'
        y = self.head(69,'五   教学分析与持续改进'+('（续）' if continued else ''),note)
        if not self.summary:
            intro = self.owner+'根据'+self.scope+'的考核与自评结果填写本节。签批记录见本节末尾。'
        else:
            intro = '下列内容摘自各教师的已签批报告，按授课班级排列。手写签名及完整意见见对应教师报告。'
        self.text(L,y+10,intro,9.3,SUB,B)
        return y+28

    def reflection_record(self):
        if not self.summary:
            return [dict(id=self.t['id'],version=self.t['version'],leader_name=self.t['leader_name'],
                         leader=self.t['leader'],count=self.t['count'],overall=self.f['overall'],
                         comments=self.rep['answers'],class_count=len(self.cls))]
        return self.t['faculty']

    def record_title(self,y,rec,cont=False,large=False):
        cls = [concise(s['name']) for s in self.cls if not self.summary or s['teacher_id']==rec['leader']]
        classnames = '、'.join(cls)
        if pdfmetrics.stringWidth(classnames,FONT,9.8)>158:
            classnames = str(rec['class_count'])+' 个教学班'
        self.box(L,y,B,38 if large else 30,MINT,4)
        offset = 23 if large else 19
        self.text(L+10,y+offset,rec['leader_name']+('（续）' if cont else ''),11.5,GREEN,93,bold=True)
        self.text(L+109,y+offset,classnames+'    /    '+str(rec['count'])+' 人',9.8,INK,223)
        self.text(R-10,y+offset,(('所教班级' if self.summary else self.scope)+'综合值    '+val(rec['overall'])),10.2,GREEN,152,'right',True)
        return y+(38 if large else 30)

    def approvals(self,y,rec,large):
        steps = rec['approvals']
        self.rule(y)
        if large:
            y = max(y,614)
            self.text(L,y+26,'签批记录',12,INK,bold=True)
            self.right(y+26,f"教师报告 {rec['id'].upper()}   /   V{rec['version']}",9,GREEN)
            for i,s in enumerate(steps):
                x = L+i*(B+10)/3
                width = (B-20)/3
                self.box(x,y+43,width,80,PALE,5)
                self.text(x+10,y+63,('任课教师提交','教研室主任审批','系主任确认')[i],9,GREEN,width-20,bold=True)
                self.text(x+10,y+87,s['name'],11.2,INK,width-20,bold=True)
                self.text(x+10,y+109,s['time'],9.4,SUB,width-20)
            return y+123
        self.text(L,y+16,f"{rec['id'].upper()}  V{rec['version']}",8.6,SUB,58,bold=True)
        for i,s in enumerate(steps):
            label = ('提交','审批','确认')[i]+'  '+s['name']+'  '+s['time'][:16]
            self.text(L+[65,201,368][i],y+16,label,8.2,SUB,[128,157,151][i])
        return y+22

    def signatures(self,y):
        width = (B-20)/3
        notes = [lines(self.signs[k].get('note',''),width-20,9.0) for k in STEPS]
        height = 155+max(map(len,notes))*13
        if y+height>END:
            y = self.reflections_page(True)
        else:
            y = max(y,END-height-10)
        self.rule(y)
        self.text(L,y+23,'签批记录',12.5,INK,bold=True)
        self.right(y+23,'模拟流程，TEST 笔迹仅用于测试' if self.t.get('demo') else '本版本三方签名',9.3,SUB)
        for i,role in enumerate(STEPS):
            x = L+i*(width+10)
            s = self.signs[role]
            self.box(x,y+39,width,height-39,PALE,5)
            label = (self.owner if not i else ROLES[role])+('（兼任）' if role in self.t['shared_roles'] else '')
            self.text(x+10,y+58,label,9.3,GREEN,width-65,bold=True)
            self.text(x+width-10,y+58,s['label'],8.5,SUB,47,'right')
            self.text(x+10,y+89,s['name'],9.3,INK,59)
            self.c.saveState()
            self.c.setStrokeColor(HexColor(INK))
            self.c.setLineWidth(1.18)
            self.c.setLineJoin(1)
            self.c.setLineCap(1)
            for path in s['signature']:
                pen = self.c.beginPath()
                for m,(px,py) in enumerate(path):
                    (pen.lineTo if m else pen.moveTo)(x+70+px*(width-80),H-y-67-py*40)
                self.c.drawPath(pen)
            self.c.restoreState()
            self.rule(y+113,x+10,x+width-10)
            self.text(x+10,y+132,s['time'],9.2,SUB,width-20)
            self.para(x+10,y+149,notes[i],9,SUB,13)

    def reflections(self):
        records = self.reflection_record()
        y = self.reflections_page()
        single = len(records)==1
        for rec in records:
            large = single
            size = 11.5 if large else 10.7 if len(records)==2 else 10.2
            lead = 20 if large else 18 if len(records)==2 else 15
            offset = 0 if large else 104
            parts = [lines(z,B-offset-4,size) for z in rec['comments']]
            padding = 46 if large else 25 if len(records)==2 else 14
            if large:
                need = sum(len(p)*lead+padding for p in parts)+40+(200 if not self.summary else 140)
                if need>END-y:
                    padding = 36
                    lead = 16.5
                elif need<END-y-55:
                    padding += 19
            sizes = [len(p)*lead+padding for p in parts]
            need = 30+sum(sizes)+24
            # 至少把姓名、首段和小标题放在同一页。较长材料按小节续排。
            if not single and y+min(need,END-123)>END:
                y = self.reflections_page(True)
            y = self.record_title(y,rec,large=large)
            # 只有一位撰写人且本页余量允许时，摘录大纲目标，便于对照教师的分析。
            if single and y+sum(sizes)+(285 if not self.summary else 220)<END:
                self.text(L,y+27,'重点回看    '+(self.goal(self.low) if '、' not in self.f['lowest'] else self.f['lowest']+' 并列'),10.3,COPPER,237,bold=True)
                self.right(y+27,'综合值    '+val(self.f['minimum']),10.3,COPPER,199,True)
                brief = ('目标简述    '+self.goals[self.low]['text'] if '、' not in self.f['lowest'] else '以上目标综合值并列最低。各项目标简述见第一部分。')
                self.text(L,y+49,brief,10.2,TEXT,B)
                y += 68
                self.rule(y)
            for i,(label,para,h) in enumerate(zip(self.rep['sections'],parts,sizes)):
                if y+h+(23 if i==2 and not single else 0)>END:
                    y = self.reflections_page(True)
                    y = self.record_title(y,rec,True,large)
                if i:
                    self.rule(y)
                if large:
                    self.text(L,y+padding*.52,'0'+str(i+1),11,TEAL,bold=True,numeric=True)
                    self.text(L+23,y+padding*.52,label,12.2,INK,B-35,bold=True)
                    self.para(L,y+padding*.52+25,para,size,TEXT,lead)
                else:
                    self.text(L,y+padding/2+10,label,9.8,GREEN,96,bold=True)
                    self.para(L+offset,y+padding/2+10,para,size,TEXT,lead)
                y += h
            if not self.summary:
                self.signatures(y+7)
            else:
                if y+(130 if large else 23)>END:
                    y = self.reflections_page(True)
                    y = self.record_title(y,rec,True,large)
                y = self.approvals(y,rec,large)+(25 if len(records)==2 else 15)

    def build(self):
        self.overview()
        self.basis()
        self.survey()
        self.reflections()
        return self.finish()


def render(t,signs,archived_at):
    return Report(t,signs,archived_at).build()


class TemplatePreview(Report):
    """管理员核对样张。无需也不接收学生名单、成绩、个人意见或签名。"""
    sample = True

    def __init__(self,r):
        from reports import goal_descriptions
        from shared_poll import OUTLINE
        topics = OUTLINE.get(r['code'])
        p = {}
        if topics and [q['detail'] for q in topics]==r['texts']:
            p = dict(scope='course',topics=[q['topic'] for q in topics])
        self.goals,guide = goal_descriptions(r,p)
        self.r,self.n = r,len(self.goals)
        self.auto = dict(evidence=guide.get('evidence',['']*len(r['fields'])))
        self.t = dict(title=r['short'],code=r['code'])
        self.cls,self.pages,self.low = [],0,None
        self.p,self.avg,self.f = {},{},{}
        self.teach,self.common = False,False
        self.trial = r['code']=='27D52580' and (r.get('decision') or {}).get('name')=='模拟试算'
        self.term,self.grade = '学期与年级','按开课配置自动带入'
        self.label,self.badge = '报告样张','模拟试算  /  未签批  /  ' if self.trial else '未签批   /   '
        Sheet.__init__(self,r['short']+' · 课程目标达成度分析报告 · 空白样张 '+TEMPLATE_VERSION)

    def sample_focus(self,y):
        self.text(L,y+19,'本页未填入学生成绩或问卷。目标权重取自当前课程大纲。',9.3,SUB,B)
        pending = self.r.get('pending')
        self.box(L,596,B,114,SAND if pending else PALE,6)
        self.text(L+14,621,'待学院核定' if pending else '最低目标与重点复核',12,COPPER if pending else GREEN,bold=True)
        if pending:
            info = self.r['audit']['issue']
        else:
            info = ('成绩和问卷汇总齐全后，此处列出综合值最低的目标、关联考核项目和考核与自评的差距。'
                    '多项目标并列最低时，一并列出。')
        self.para(L+14,647,lines(info,B-28,10),10,TEXT,16)
        self.text(L,739,'全课考核合并各班学生的原始成绩。全课匿名问卷只计一次，分班问卷按各档实际人数相加。',9.3,SUB,B)
        self.text(L,759,'考核值判定    '+self.r['thresholdText'] if self.r.get('threshold') else self.r['thresholdText'],9.2,SUB,B)

    def sample_tables(self,y):
        widths,labels = self.class_header()
        rows = [(['—']*len(labels),30,'row'),(['全课汇总']+['—']*(len(labels)-1),30,'sum')]
        y = self.paged_table(y,'教学班考核对照','按实际班数增行，跨页重复表头',widths,labels,rows)
        y = self.paged_table(y+22,'任课教师考核汇总','多人授课时逐位汇总',[110,149,65,95,100],
                             ['任课教师','所教班级','人数','总评均分','考核加权值'],[(['—']*5,30,'row')])
        self.box(L,y+29,B,102,MINT,5)
        self.text(L+13,y+53,'汇总口径',11,GREEN,bold=True)
        for i,s in enumerate(['先计算每个目标的考核值和自评值，再按发布的比例合成。个人成绩不含问卷得分。',
                              '教师分报告只合并本人所授教学班。全课报告按所有学生的原始成绩重新计算。',
                              '目标综合值乘以本课程各目标权重后相加，得到课程整体达成度。']):
            self.text(L+13,y+76+i*19,s,9.6,TEXT,B-26)

    def reflections(self):
        from reports import SECTIONS, PROMPTS
        y = self.heading_page('五   教学分析与持续改进','任课教师独立填写')
        self.text(L,y+11,'每位教师填写以下三项。全课报告按任课教师汇集已签批内容，完整笔迹保留在个人报告中。',9.3,SUB,B)
        self.box(L,y+31,B,38,MINT,4)
        self.text(L+12,y+55,'任课教师',10.6,GREEN,bold=True)
        self.text(L+187,y+55,'所教班级',10.6,GREEN,bold=True)
        self.text(L+373,y+55,'有效成绩人数',10.6,GREEN,bold=True)
        for i,(title,prompt) in enumerate(zip(SECTIONS,PROMPTS)):
            top = 200+134*i
            self.text(L,top,'0'+str(i+1),11,TEAL,bold=True,numeric=True)
            self.text(L+26,top,title,12,INK,bold=True)
            self.text(L,top+22,prompt,9.4,SUB,B)
            for delta in (52,79,106):
                self.rule(top+delta)
        self.head(606,'签批记录','纸面样张仅供核对，签批在系统内完成')
        width = (B-20)/3
        for i,label in enumerate(('任课教师提交','教研室主任审批','系主任确认')):
            x = L+(width+10)*i
            self.box(x,649,width,102,PALE,4)
            self.text(x+10,671,label,10,GREEN,bold=True)
            self.rule(718,x+10,x+width-10)
            self.text(x+10,738,'签批时间',8.5,SUB)


def preview(rule):
    from scoring import require
    require(FONT,'缺少可嵌入的中文字体，请先配置 PE_FONT')
    return TemplatePreview(rule).build()
