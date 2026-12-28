"""按已确认排课绘制本人登录卡。公共底纸在构建时生成，个人内容只出现在授权下载中。"""
from collections import Counter, defaultdict
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from tempfile import SpooledTemporaryFile
from threading import BoundedSemaphore
from urllib.parse import quote
from zipfile import ZipFile, ZIP_STORED
import os
import re

from fastapi import HTTPException
from fastapi.responses import StreamingResponse
from starlette.background import BackgroundTask
from PIL import Image, ImageDraw, ImageFont

import admin_authority
import database as db
import faculty_access as auth
from access import qr_png
from course_books import safe_name
from scoring import HOME,require

WEB=HOME/'web'
INK='#092F3F'
TEAL='#006C60'
PALETTE=dict(zip(auth.SIX,['#9A441B','#174F62','#12604F','#97401B','#1B4E84','#156044']))
_LIMIT=BoundedSemaphore(2)


@lru_cache(maxsize=64)
def font(size,bold=False,latin=False):
    weight='Bold' if bold else 'Regular'
    paths=[]
    if latin:
        suffix='-Bold' if bold else ''
        paths.extend([
            (f'/usr/share/fonts/truetype/dejavu/DejaVuSans{suffix}.ttf',0),
            ('/System/Library/Fonts/Supplemental/Arial'+(' Bold' if bold else '')+'.ttf',0),
            (f'/usr/share/fonts/truetype/liberation2/LiberationSans-{weight}.ttf',0)])
    paths.extend([
        (f'/usr/share/fonts/opentype/noto/NotoSansCJK-{weight}.ttc',2),
        ('/System/Library/Fonts/STHeiti '+('Medium' if bold else 'Light')+'.ttc',1),
        ('/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc',0),
        (os.getenv('PE_FONT',''),int(os.getenv('PE_FONT_INDEX','0'))),
        ('C:/Windows/Fonts/msyh.ttc',0),('C:/Windows/Fonts/simsun.ttc',0)])
    for filename,index in paths:
        if filename and Path(filename).is_file():
            try:return ImageFont.truetype(filename,size,index=index)
            except OSError:continue
    raise ValueError('请先为登录卡配置中文字体。')


def write(draw,xy,text,size,color=INK,*,bold=False,latin=False,maxwidth=None,anchor='lm'):
    f=font(size,bold,latin)
    if maxwidth and f.getlength(text)>maxwidth:
        size=int(size*maxwidth/f.getlength(text))
        require(size>=26,'登录卡文字过长，请核对姓名或配置的网址。')
        f=font(size,bold,latin)
    draw.text(xy,text,fill=color,font=f,anchor=anchor)
    return f.getlength(text)


def wrap(text,size,width,bold=False):
    f=font(size,bold)
    lines=[]
    line=''
    for part in re.findall(r'\d+[班级]?|.',text):
        # 按字符换行，尽可能让班号和“班”留在同一行。
        if line and f.getlength(line+part)>width:
            lines.append(line)
            line=''
        line+=part
    if line:lines.append(line)
    return lines


def term_label(term):
    return re.sub(r'学年\s*(第[一二三四12]学期)',r'学年 · \1',term)


def assignment(rows,year):
    """按课程、学期和年级归并，跨班不截断。每个教学班只出现一次。"""
    grouped=defaultdict(list)
    for r in rows:
        grouped[r['term'],r['code'],r['title'],r['course']['grade']].append(r['class_name'])
    terms={r['term'] for r in rows}
    subjects={r['code'] for r in rows}
    course=rows[0]['title'] if len(subjects)==1 else f'任教 {len(subjects)} 门课程'
    art=rows[0]['code'] if len(subjects)==1 else ''
    term=term_label(rows[0]['term']) if len(terms)==1 else f'{year}–{year+1} 学年'
    short_term=font(37,True).getlength(term)<=510
    short_course=font(61,True).getlength(course)<=493
    lines=[]
    for (period,_,title,grade),classes in grouped.items():
        label=[]
        if len(terms)>1 or not short_term:label.append(period)
        if len(subjects)>1 or not short_course:label.append(title)
        if label:
            lines.extend((t,True) for t in wrap('  ·  '.join(label),43,1044,True))
        nums=[re.fullmatch(r'体育教育\s*(\d{1,5})\s*班',s) for s in classes]
        if all(nums):
            grade+='体育教育'
            classes=[s+'班' for s in sorted((m[1] for m in nums),key=int)]
        full='   |   '.join(filter(None,[grade,'、'.join(classes)]))
        lines.extend((t,False) for t in wrap(full,43,1044))
    if not short_term:term=f'{year}–{year+1} 学年'
    if not short_course:course='任教课程'
    return term,course,art,lines


@lru_cache(maxsize=7)
def hero(art):
    specific=art in PALETTE
    name=f'goal-{art}.webp' if specific else 'group-lesson-mobile.webp'
    base=Image.new('RGB',(1200,408),'#fff5e2' if specific else '#effaf8')
    with Image.open(WEB/name) as src:
        art_image=src.convert('RGB').resize((816,408),Image.Resampling.LANCZOS)
    mask=Image.new('L',(816,1))
    mask.putdata([max(0,min(255,(x-24)*255//269)) for x in range(816)])
    base.paste(art_image,(435,0),mask.resize(art_image.size))
    return base


@lru_cache(maxsize=1)
def paper():
    with Image.open(WEB/'card-paper.png') as img:
        return img.convert('RGB')


@lru_cache(maxsize=2)
def qr(url):
    with Image.open(BytesIO(qr_png(url))) as img:
        return img.convert('RGB').resize((333,333),Image.Resampling.NEAREST)


def render(person,rows,year,pin,url):
    term,course,art,lines=assignment(rows,year)
    name=person['name']
    if font(50,True).getlength(name)>435:
        lines[:0]=[(t,True) for t in wrap('任课教师　'+name,43,1044,True)]
        name='任课教师'
        honorific=False
    else:honorific=True
    classes_height=165+70*(len(lines)-1)
    require(classes_height<30000,'本学年教学班较多，请按学期分别下载登录卡。')
    y=600+classes_height
    canvas=Image.new('RGB',(1200,y+1197),'white')
    sheet=paper()
    canvas.paste(sheet.crop((0,0,1200,192)),(0,0))
    canvas.paste(hero(art),(0,192))
    canvas.paste(sheet.crop((0,192,1200,1389)),(0,y))
    d=ImageDraw.Draw(canvas)
    write(d,(69,271),term,37,'#495650',bold=True,maxwidth=525)
    width=write(d,(66,377),name,95,bold=True,maxwidth=433)
    if honorific:write(d,(round(90+width),394),'老师',50,bold=True)
    write(d,(69,501),course,60,PALETTE.get(art,TEAL),bold=True,maxwidth=500)
    for i,(label,heading) in enumerate(lines):
        cy=681+i*70
        if i==0:
            d.polygon([(63,cy-4),(92,cy-19),(121,cy-4),(92,cy+10)],outline=TEAL,width=5)
            d.line([(74,cy+3),(74,cy+13),(92,cy+20),(110,cy+13),(110,cy+3)],fill=TEAL,width=5)
            d.line([(120,cy-4),(120,cy+12)],fill=TEAL,width=4)
        write(d,(144,cy),label,43,TEAL if heading else INK,bold=heading,maxwidth=1020)
    for i,digit in enumerate(pin):
        write(d,(173+i*126,y+246),digit,169,'white',bold=True,latin=True,anchor='mm')
    write(d,(118,y+388),f'有效至 {year+1} 年 8 月 31 日',37,'#D6F3EE',maxwidth=575)
    canvas.paste(qr(url),(762,y+42))
    write(d,(326,y+562),url,45,'#0A4251',latin=True,bold=True,maxwidth=815)
    out=BytesIO()
    canvas.save(out,'PNG',compress_level=3)
    return out.getvalue()


def snapshot(c,request,x):
    import faculty_batch
    actor=db.current(c,request,['admin'])
    group,rows=faculty_batch.resolve(c,x)
    url=faculty_batch.card_url()
    require(url,'登录卡需要正式的校园 HTTPS 网址，请先完成部署配置。')
    year=auth.school_year()
    require(group['year'] in (None,year),'请选用本学年。')
    teachers=[p for p in group['people'] if p['card_ready'] and
              (x.teacher is None or x.teacher==p['id'])]
    require(teachers,'没有可下载的登录卡，请核对任教范围及本学年授权。')
    return actor,group,rows,url,year,teachers


def blocks(file):
    try:
        while chunk:=file.read(128*1024):yield chunk
    finally:file.close()


def export_cards(request,x,download):
    with db.connect() as c:
        actor,group,rows,url,year,teachers=snapshot(c,request,x)
        keys={r['uid']:r for r in c.execute(
            'SELECT uid,pin,year,failures,code_tag,card_box FROM staff_keys WHERE year=?',(year,))}
        master=auth.index_key(c)
    if not _LIMIT.acquire(blocking=False):
        raise HTTPException(429,'正在制作其他登录卡，请稍后重试。')
    file=None
    try:
        assigned=defaultdict(list)
        for r in rows:assigned[r['teacher']].append(r)
        names=Counter(p['name'] for p in group['people'])
        def card(p):
            records=assigned[p['id']]
            titles=list(dict.fromkeys(r['title'] for r in records))
            suffix=titles[0] if len(titles)==1 else f'{len(titles)}门课程'
            name=p['name']+('_'+p['number'] if names[p['name']]>1 else '')
            name=safe_name(f'{name}_{suffix[:24]}_教师登录卡')+'.png'
            pin=auth.open_card_code(master,keys[p['id']])
            return name,render(p,records,year,pin,url)
        if x.teacher is not None:
            name,data=card(teachers[0])
            response=download(data,name)
        else:
            file=SpooledTemporaryFile(max_size=16*1024*1024,mode='w+b')
            with ZipFile(file,'w',compression=ZIP_STORED) as zipout:
                for idx,person in enumerate(teachers,1):
                    name,raw=card(person)
                    zipout.writestr(f'{idx:02}_{name}',raw)
            size=file.tell()
            file.seek(0)
            name=safe_name(f"{group['label']}_教师登录卡_{len(teachers)}人_管理员保管")+'.zip'
            response=StreamingResponse(blocks(file),media_type='application/zip',
                headers={'Content-Disposition':"attachment; filename*=UTF-8''"+quote(name,safe=''),
                         'Content-Length':str(size)},background=BackgroundTask(file.close))
        # 渲染期间不持有写锁。发文件前再次确认登录、任课范围及年度码未变化。
        with db.connect(True) as c:
            again,_,_,_,current,ready=snapshot(c,request,x)
            if current!=year or again['id']!=actor['id'] or ready!=teachers:
                raise HTTPException(409,'登录或授权已变化，请刷新后重新下载。')
            admin_authority.log(c,actor['id'],'下载教师登录卡',x.teacher,
                                f"{group['label']} · {len(teachers)} 人")
        file=None
        return response
    finally:
        if file is not None:file.close()
        _LIMIT.release()
