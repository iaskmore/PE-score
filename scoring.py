"""2026 版专业课程。服务端权重快照是所有输出的共同来源。"""
from decimal import Decimal, ROUND_HALF_UP
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile
import json
import math
import re
import unicodedata
import openpyxl
from defusedxml import ElementTree

HOME = Path(__file__).resolve().parent
CAT = json.loads((HOME / 'courses.json').read_text(encoding='utf-8'))
ROLES = dict(teacher='教师', office='教研室主任', dept='系主任', admin='管理员')
STATES = dict(included='全课签批中',filed='随课归档',survey='仅自评',empty='未上传', draft='草稿', office='待教研室审批', dept='待系主任确认',
              returned='已退回', archived='已归档')
STEPS = ('teacher','office','dept')
LIMIT = 1500

def dump(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(',',':'),allow_nan=False)

def require(ok,msg):
    if not ok:
        raise ValueError(msg)

def clean_text(s,field,limit,allow_empty=False):
    require(isinstance(s,str),f'{field}需要文本')
    s=s.strip()
    require((bool(s) or allow_empty) and len(s)<=limit,f'{field}需填写 1 至 {limit} 个字符')
    require(not any(unicodedata.category(ch) in ('Cc','Cf','Cs') for ch in s),f'{field}含不可见控制字符')
    return s

def roster_text(s):
    people=[]; ids=set()
    for n,line in enumerate(s.splitlines(),1):
        if not line.strip():continue
        parts=re.split(r'[\s,，]+',line.strip(),maxsplit=1)
        require(len(parts)==2,f'名单第 {n} 行需填写学号和姓名')
        sid=clean_text(parts[0],'学号',32)
        require(sid not in ids,f'名单第 {n} 行学号重复')
        ids.add(sid)
        people.append([sid,clean_text(parts[1],'姓名',32)])
    require(len(people)<=LIMIT,f'单班最多 {LIMIT} 人')
    return people

def sheet_id(t):
    return [str(t['uid']),t['code'],t['term'],t['class_name'],t['rule']['version']]

@contextmanager
def validated_excel(raw,extra_rows=5,max_parts=160):
    require(0<len(raw)<=5*1024*1024,'请上传不超过 5 MB 的 .xlsx 文件')
    try:
        with ZipFile(BytesIO(raw)) as z:
            parts=z.infolist()
            require(len(parts)<max_parts and sum(x.file_size for x in parts)<18*1024**2,'文件内容过大，请使用原始模板')
            require(len({i.filename for i in parts})==len(parts),'工作簿结构异常')
            for x in parts:
                name=x.filename.lower()
                require(not any(s in name for s in ('vbaproject','activex','externallinks','embeddings/')),'请移除宏和外部链接')
                if name.endswith(('.xml','.rels')):
                    root=ElementTree.fromstring(z.read(x),forbid_dtd=True)
                    if name.startswith('xl/worksheets/sheet'):
                        for node in root.iter():
                            if node.tag.endswith('}c'):
                                ref=node.get('r','A1')
                                require(re.fullmatch('[A-T][0-9]{1,5}',ref) and int(ref[1:])<=LIMIT+extra_rows,'模板超出行列限制，请清理多余单元格')
        wb=openpyxl.load_workbook(BytesIO(raw),read_only=True,data_only=False,keep_links=False)
        try:
            yield wb
        finally:
            wb.close()
    except ValueError as e:
        if re.search('[\u4e00-\u9fff]',str(e)):raise
        raise ValueError('Excel 格式异常，请重新下载模板并粘贴数值') from None
    except Exception:
        raise ValueError('无法读取工作簿，请使用未加密的 .xlsx 模板') from None


def read_scores(sh,t,header_row=1,skip=0,allow_items=True):
    from openpyxl.utils import get_column_letter
    rows=sh.iter_rows()
    for _ in range(header_row-1):next(rows,None)
    head=next(rows,())
    fields=t['rule']['fields']
    split=t['rule'].get('breakdown') if allow_items else None
    want_items=[name for group in (split or []) for name,_ in group]
    detailed=bool(split and [a.value for a in head[2:2+len(want_items)]]==want_items)
    if detailed:fields=[name for group in split for name,_ in group]
    want=['学号','姓名']+fields
    require([a.value for a in head[:len(want)]]==want and not any(a.value is not None for a in head[len(want):]),
            '表头已修改，请保持原模板表头和列顺序，逐项录入百分制成绩')
    out=[]; seen=set();issues=[]
    roster=dict(t.get('roster') or [])
    for _ in range(skip):next(rows,None)
    for n,row in enumerate(rows,header_row+skip+1):
        if not any(a.value is not None for a in row):continue
        try:
            for j,field in enumerate(want):
                coord=get_column_letter(j+1)+str(n)
                require(j<len(row) and row[j].value is not None and str(row[j].value).strip(),f'{coord} 缺少{field}，请补填，空白不能按 0 计算')
                require(row[j].data_type not in ('e','f','b'),f'{coord} {field} 存在公式、错误或逻辑值，请粘贴为数值')
            require(all(a.value is None for a in row[len(want):]),'有模板以外的内容')
            require(not any(a.data_type in ('e','f','b') for a in row),'存在公式、错误或逻辑值，请粘贴为数值')
            sid=row[0].value
            if isinstance(sid,str) and re.search('[\u4e00-\u9fff]',sid) and re.fullmatch(r'[A-Za-z]*\d{3,}',str(row[1].value).strip()):
                raise ValueError(f'A{n}、B{n} 可能粘贴颠倒，请将学号放在 A 列、姓名放在 B 列')
            if type(sid) is int:
                require(0<=sid<10**15,'长学号需按文本录入')
                sid=str(sid)
                fmt=row[0].number_format or ''
                if re.fullmatch(r'0{2,32}',fmt):sid=sid.zfill(len(fmt))
            sid=clean_text(sid,'学号',32)
            name=clean_text(row[1].value,'姓名',32)
            require(sid not in seen,f'A{n} 学号重复')
            require(not roster or roster.get(sid)==name,'学号或姓名与所选班级的名单不一致')
            vals=[]
            for j,(f,a) in enumerate(zip(fields,row[2:]),3):
                f=get_column_letter(j)+str(n)+' '+f
                v=a.value
                require('%' not in (a.number_format or ''),f'{f}要填百分制数值，例如 90，不能填 90%')
                if isinstance(v,str) and re.fullmatch(r'\d{1,3}(\.\d+)?',v.strip()):v=float(v)
                require(type(v) in (float,int) and math.isfinite(v) and 0<=v<=100,f'{f}必须是 0 至 100 的数字')
                vals.append(v)
            for ix in t['rule'].get('stations',[]):
                require(vals[ix]>=70,f'{fields[ix]} 低于 70 分，需按大纲补考，不能用均分抵消')
            seen.add(sid)
            item=dict(sid=sid,name=name,values=vals)
            if detailed:
                item['subscores']=vals
                item['values']=fold_scores(vals,t['rule'])
            out.append(item)
        except ValueError as e:
            issues.append(f'第 {n} 行，{e}')
    require(not issues, '。'.join(issues[:5])+(f'。共 {len(issues)} 行需检查' if len(issues)>5 else ''))
    require(0<len(out)<=LIMIT,f'请提供 1 至 {LIMIT} 名学生的完整数据')
    require(not roster or set(roster)==seen,f'名册有 {len(roster)} 人，已填写 {len(out)} 人，请核对遗漏学生')
    return out

def parse_excel(raw,t,teaching=None):
    with validated_excel(raw) as wb:
        require('课程标识' in wb.sheetnames and '成绩录入' in wb.sheetnames,'请使用本系统下载的课程模板')
        meta=wb['课程标识']
        meta.reset_dimensions()
        key=[str(v or '') for v in next(meta.iter_rows(max_row=1,max_col=5,values_only=True))]
        require(key==sheet_id(t),'模板的课程、班级、学期或版本不匹配，请从当前教学班重新下载')
        sh=wb['成绩录入'];sh.reset_dimensions()
        out=read_scores(sh,t)
        require(not set(wb.sheetnames)-{'成绩录入','填写说明','课程标识','教学记录'},
                '教师只上传成绩和教学记录。学生评价由管理员独立发起，请下载新版模板并只复制成绩。')
        if '教学记录' in wb.sheetnames:
            note=wb['教学记录'];note.reset_dimensions();rows=note.iter_rows()
            next(rows,None)
            for j,row in enumerate(rows):
                if not any(x.value is not None for x in row):continue
                require(j<len(COMMENT_FIELDS) and row[0].value==COMMENT_FIELDS[j] and not any(x.value is not None for x in row[2:]),'请保留“教学记录”原有字段')
                if len(row)<2 or row[1].value is None:continue
                require(row[1].data_type not in ('e','f','b') and isinstance(row[1].value,str),'教学记录只能填写文字')
                note_value=clean_text(' '.join(row[1].value.split()),COMMENT_FIELDS[j],150,True)
                if teaching is not None and note_value:teaching[COMMENT_FIELDS[j]]=note_value
        return out

def dec(x):return Decimal(str(x or 0))
def rounded(v,n=10):return float(v.quantize(Decimal(1).scaleb(-n),rounding=ROUND_HALF_UP))
def display4(value):
    # 与网页、Excel 统一按四舍五入显示，避免二进制浮点数半值取舍不一致。
    return format(dec(value).quantize(Decimal('0.0001'),rounding=ROUND_HALF_UP),'.4f')

def weighted(values,weights):
    require(len(values)==len(weights) and sum(dec(w) for w in weights)==100,'该课程权重尚待核定')
    return sum(x*dec(w) for x,w in zip(values,weights))/100

def fold_scores(values,r):
    groups=r.get('breakdown',[])
    require(groups and len(groups)==len(r['grade']) and len(values)==sum(map(len,groups)),'分项模板与课程版本不符')
    result=[];j=0
    for parts,total in zip(groups,r['grade']):
        require(total>0 and sum(dec(w) for _,w in parts)==dec(total),'分项占比不等于对应环节占比')
        value=sum(dec(v)*dec(w) for v,(_,w) in zip(values[j:j+len(parts)],parts))/dec(total)
        result.append(rounded(value,12))
        j+=len(parts)
    return result

def compute(people,r):
    require(people and r['available'],'本课程缺少可用的完整计分规则')
    def calc(vals):
        grade=not r.get('no_total')
        total=rounded(weighted(vals,r['grade'])) if grade else None
        parts=[rounded(x*dec(w)/100) if grade and w else None for x,w in zip(vals,r['grade'])]
        goals=[]
        for i,w in enumerate(r['mat']):
            if w is None:
                require(r.get('pending'),'缺少目标权重')
                goals.append(None)
            elif 'units' in r:
                # 保健学采用分值原数，避免 1/6 等循环小数在行内多次取整。
                units=r['units'][i]
                require(len(units)==len(vals) and sum(map(dec,units))==dec(r['goals'][i]),'分值与目标分母不符')
                goals.append(sum(x*dec(v) for x,v in zip(vals,units))/dec(r['goals'][i])/100)
            else:goals.append(weighted(vals,w)/100)
        overall=None if r.get('pending') else rounded(weighted(goals,r['goals']))
        return dict(values=list(map(float,vals)),parts=parts,total=total,
                    goals=[rounded(x) if x is not None else None for x in goals],overall=overall,
                    contributions=[rounded(x*dec(w)/100) if x is not None and w is not None else None
                                   for x,w in zip(goals,r['goals'])])
    students=[];totals=[Decimal(0)]*len(r['fields'])
    for person in people:
        raw=person.get('subscores')
        if raw is not None:require(all(0<=dec(v)<=100 for v in raw),'分项值超出范围')
        vals=list(map(dec,fold_scores(raw,r) if raw is not None else person['values']))
        require(len(vals)==len(totals) and all(0<=x<=100 for x in vals),'环节成绩有误')
        for ix in r.get('stations',[]):require(vals[ix]>=70,'四个实验站均须达到 70 分')
        totals=[a+b for a,b in zip(totals,vals)]
        students.append(dict(sid=person['sid'],name=person['name'],**calc(vals)))
        if raw is not None:students[-1]['subscores']=raw
    avg=calc([x/len(people) for x in totals])
    return dict(rows=students,avg=avg,count=len(students),minimum=None if r.get('pending') else min(avg['goals']),lowest=None if r.get('pending') else low_text(avg))

def status_text(rule,x):
    if rule['threshold']=='three':return '达成' if x>=.70 else '基本达成' if x>=.60 else '未达成'
    if rule['threshold']=='one':return '达成' if x>=.70 else '低于达成线'
    return '仅列数值'

def signature(v):
    """Only normalized vector strokes drawn for this action. Server rejects blank/tap-only data."""
    bad='请本人在签名区完整手写签名后再提交'
    require(isinstance(v,list) and 1<=len(v)<=90,bad)
    flat=[];length=0;out=[]
    for path in v:
        require(isinstance(path,list) and 1<=len(path)<=3000,bad)
        pts=[]
        for pt in path:
            require(isinstance(pt,list) and len(pt)==2 and all(type(x) in (int,float) and 0<=x<=1 for x in pt),bad)
            point=[round(pt[0],5),round(pt[1],5)]
            if pts:length+=math.hypot(point[0]-pts[-1][0],(point[1]-pts[-1][1])/3)
            pts.append(point);flat.append(point)
            require(len(flat)<=7500,'签名笔画过多，请重签')
        out.append(pts)
    xs,ys=zip(*flat)
    require(len(set(map(tuple,flat)))>=8 and max(xs)-min(xs)>.05 and max(ys)-min(ys)>.06 and length>.16,bad)
    return out

COMMENT_FIELDS=('教师反思','改进措施')
def peer_guidance(code):
    return {
        'SFDB2120':'论文教师评分和学生互评各占 50%。汇总模板填两项均值，分项模板分别填写。请勿加上学院组织的五级自评。',
        '27D84840':'论文教师评分和学生互评各占 50%。汇总模板填两项均值，分项模板分别填写。请勿加上学院组织的五级自评。',
        '27D53141':'课堂表现占总评 15%，含教师评价和学生互评。请录入结合参与度、出勤及互评后的最终课堂表现分，勿再叠加互评分。大纲未单列师生比例。',
        '27EX2120':'模拟教学互评质量是过程性评价依据。按大纲第七节录入三项成绩，不另加第四项。'
    }.get(code,'互评如已计入某一考核环节，请直接录入该环节最终得分。')

def low_text(avg):
    return '、'.join(f'L{i+1}' for i,x in enumerate(avg['goals']) if x==min(avg['goals']))

