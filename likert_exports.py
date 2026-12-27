"""管理员导出五级自评结果。仅含汇总和问卷题目，不包含个人码及单份答卷。"""
from io import BytesIO
import database as db
import exports
from exports import INK, GREEN, MINT, PALE, GRAY, Canvas, A4, HexColor, pdfmetrics
from likert import FORMULA

def title(s):
    return ('【模拟】' if db.DEMO else '')+s['title']+' · 课程目标五级自评汇总'

def excel(s,brief):
    f,w,a=exports.workbook()
    b=exports.sheet(w,'五级自评汇总',[10,27,12,15,15,15,15,16,15])
    b.hide_gridlines(2);b.freeze_panes(6,2);b.fit_to_pages(1,1)
    share=w.add_format(dict(font_name='PingFang SC',font_size=10,font_color=GRAY,num_format='0.00%',bg_color=PALE,align='center',valign='vcenter'))
    factor=w.add_format(dict(font_name='PingFang SC',font_size=11,bold=True,font_color=GREEN,num_format='0.0',bg_color=MINT,align='center',valign='vcenter'))
    b.merge_range('A1:I1',title(s),a['title']);b.set_row(0,36)
    b.merge_range('A2:I2',brief,a['sub'])
    b.merge_range('A3:I3',f"计划回收 {s['capacity']} 份　 有效答卷 {s['received']} 份　 回收率 {s['received']/s['capacity']:.1%}　 发起 {s['owner']} {s['opened']}　 结束 {s['closer']} {s['closed']}",a['note']);b.set_row(2,38)
    b.merge_range('A4:I4','自评值 = '+FORMULA+'。每题上行为人数，下行为占比。',a['note']);b.set_row(3,36)
    b.write_row(4,0,['目标','自评内容','有效数',*[o['key']+' '+o['label'] for o in s['options']],'自评值'],a['head']);b.set_row(4,35)
    b.merge_range('A6:C6','各档赋值',a['sub']);b.write_row(5,3,[o['weight'] for o in s['options']],factor);b.write(5,8,'0.2 – 1.0',a['sub'])
    valid=s['received']
    countrows=[]
    for i,q in enumerate([*s['questions'],None]):
        y=6+i*2;u=y+1
        b.set_row(y,24);b.set_row(y+1,23)
        b.merge_range(y,0,y+1,0,q['label'] if q else '全卷',a['sub'])
        b.merge_range(y,1,y+1,1,q['topic'] if q else '全部作答题次（参考）',a['field'])
        b.merge_range(y,2,y+1,2,'',a['id']);b.merge_range(y,8,y+1,8,'',a['overall'])
        n=valid if q else valid*i
        b.write_formula(y,2,f'=SUM(D{u}:H{u})',a['id'],n)
        for j,letter in enumerate('DEFGH'):
            if q:
                num=s['counts'][i][j];b.write_number(y,3+j,num,a['id'])
            else:
                num=sum(row[j] for row in s['counts'])
                b.write_formula(y,3+j,'=SUM('+','.join(letter+str(row) for row in countrows)+')',a['id'],num)
            if n:b.write_formula(y+1,3+j,f'={letter}{u}/$C{u}',share,num/n)
            else:b.write(y+1,3+j,'—',share)
        if n:
            val=s['values'][i] if q else s['overall']
            b.write_formula(y,8,f'=ROUND(SUMPRODUCT(D{u}:H{u},$D$6:$H$6)/C{u},4)',a['overall'],val)
        else:b.write(y,8,'无数据',a['sub'])
        countrows.append(u)
    last=y+2
    if s.get('weights'):
        b.merge_range(last,0,last,1,'自评加权值',a['head'])
        b.merge_range(last,2,last,7,'大纲目标权重　'+'   /   '.join(f'L{i+1}  {w:g}%' for i,w in enumerate(s['weights'])),a['sub'])
        if valid:
            terms=[f'SUMPRODUCT(D{r}:H{r},$D$6:$H$6)/C{r}*{w:g}%' for r,w in zip(countrows,s['weights'])]
            b.write_formula(last,8,'=ROUND('+'+'.join(terms)+',4)',a['overall'],s['weighted'])
        else:b.write(last,8,'无数据',a['sub'])
        last+=1
    b.merge_range(last,0,last,8,'全卷一行仅统计题次。认证分析按各目标分别合成后加权，仅适用于权重已核定的课程。未提交的问卷不参与计算。',a['note'])
    b.set_row(last,40)
    qsheet=exports.sheet(w,'调查题目',[12,25,83])
    qsheet.hide_gridlines(2);qsheet.fit_to_pages(1,1)
    qsheet.merge_range('A1:C1',title(s)+'    /    本轮题目',a['title']);qsheet.set_row(0,36)
    qsheet.merge_range('A2:C2',brief,a['sub'])
    qsheet.write_row(2,0,['编号','课程目标','请根据本学期的实际学习表现单选'],a['head'])
    for j,q in enumerate(s['questions'],3):
        qsheet.write_row(j,0,[q['label'],q['topic']],a['field'])
        qsheet.write_string(j,2,q['title'],a['note']);qsheet.set_row(j,50)
    qsheet.merge_range(j+1,0,j+1,2,'　 '.join(o['key']+' '+o['label']+'（'+str(o['weight'])+'）' for o in s['options']),a['sub']);qsheet.set_row(j+1,39)
    w.close()
    return f.getvalue()

def pdf(s,brief):
    if not exports.FONT:raise ValueError('未配置可用中文字体')
    f=BytesIO();c=Canvas(f,pagesize=A4,pageCompression=1);W,H=A4
    L=34;B=W-2*L;R=W-L
    def rect(x,y,w,h,col,r=0):
        c.setFillColor(HexColor(col));c.roundRect(x,H-y-h,w,h,r,fill=1,stroke=0)
    def text(x,y,val,size=10,col=INK,cap=0,align='left',bold=False):
        v=str(val)
        if cap:size=min(size,cap*size/max(1,pdfmetrics.stringWidth(v,exports.FONT,size)))
        c.setFillColor(HexColor(col));c.setFont(exports.FONT,size)
        put={'left':c.drawString,'right':c.drawRightString,'mid':c.drawCentredString}[align]
        put(x,H-y,v)
        if bold:put(x+.22,H-y,v)
    def result(value):return '无数据' if value is None else f'{value:.4f}'
    def heading(y,caption):
        rect(L,y-11,3,13,GREEN);text(L+10,y,caption,12.5,INK,bold=True)
    c.setTitle(title(s));c.setAuthor('体育科学学院')
    text(L,40,'体育科学学院   /   体育教育（师范）专业',10,GREEN,bold=True)
    text(R,40,('模拟数据   ·   ' if db.DEMO else '')+'学生自评    S'+str(s['id']),9.6,GRAY,align='right')
    rect(L,51,B,1,GREEN)
    text(L,82,s['title']+'   /   课程目标五级自评汇总',18,INK,B,bold=True)
    text(L,103,brief,9.6,GRAY,B)
    rect(L,119,B,58,'#E9F5F2',9)
    fourth=('自评加权值',result(s['weighted'])) if s.get('weights') else ('自评目标',str(len(s['questions']))+' 项')
    for i,(label,v) in enumerate([('计划回收',str(s['capacity'])+' 份'),('有效答卷',str(s['received'])+' 份'),
                                  ('回收率',f"{s['received']/s['capacity']:.1%}"),fourth]):
        x=L+B*i/4
        if i:rect(x,129,.7,37,'#C4DFDA')
        text(x+12,139,label,9.3,GRAY);text(x+12,164,v,17,GREEN if i==3 else INK,bold=True)
    heading(205,'各课程目标的自评结果')
    text(R,205,'上行为人数，下行为有效答卷占比',9,GRAY,align='right')
    rect(L,218,B,30,GREEN,4)
    text(L+8,237,'课程目标',10,'#FFFFFF')
    x0=L+124;step=(B-124-66)/5
    for j,opt in enumerate(s['options']):
        text(x0+(j+.5)*step,237,opt['key']+'  ×  '+f"{opt['weight']:g}",9.8,'#FFFFFF',align='mid')
    text(R-33,237,'自评值',10,'#FFFFFF',align='mid')
    row_h=42 if len(s['questions'])>=5 else 49
    y=248
    for i,q in enumerate(s['questions']):
        if i%2==0:rect(L,y,B,row_h,PALE)
        text(L+8,y+row_h/2+3,q['label']+'  '+q['topic'],10.2,INK,114,bold=True)
        for j,total in enumerate(s['counts'][i]):
            x=x0+(j+.5)*step
            text(x,y+row_h/2-3,total,10.7,INK,align='mid')
            pct=s['shares'][i][j]
            text(x,y+row_h/2+11,'—' if pct is None else f'{pct:.2%}',8.6,GRAY,align='mid')
        text(R-33,y+row_h/2+4,result(s['values'][i]),11,GREEN,align='mid',bold=True)
        y+=row_h
    rect(L,y,B,.6,'#C9DDDA')
    text(L,y+18,'     '.join(o['key']+' '+o['label'] for o in s['options']),9.8,INK,B)
    text(L,y+36,'自评值 = '+FORMULA,9.5,GREEN,B)
    heading(y+65,'本轮调查题目')
    y+=76
    for i,q in enumerate(s['questions']):
        text(L,y+14,q['label'],9.7,GREEN,bold=True)
        text(L+24,y+14,q['title'],9.6,INK,B-25)
        y+=24 if len(s['questions'])>=5 else 31
    rect(L,737,B,43,MINT,5)
    note=('自评加权值按大纲目标权重汇总　'+'    '.join(f'L{i+1}  {w:g}%' for i,w in enumerate(s['weights']))
          if s.get('weights') else '本班考核权重待核定，目前仅汇总各课程目标的自评值。')
    text(L+10,754,note,9.4,INK,B-20)
    text(L+10,770,'未提交的问卷不计入分母。显示占比保留两位小数。系统仅保存汇总，个人课程成绩保持不变。',9.4,INK,B-20)
    text(L,803,f"发起  {s['owner']}   {s['opened']}      /      结束  {s['closer']}   {s['closed']}",8.8,GRAY,B-22)
    text(R,803,'1',9,GRAY,align='right')
    c.showPage();c.save()
    return f.getvalue()

