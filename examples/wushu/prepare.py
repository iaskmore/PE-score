from pathlib import Path
import os,sys,io,secrets,random
HERE=Path(__file__).resolve().parent
BASE=HERE.parents[1]
APP=BASE
WEB=APP/'web'
os.umask(0o077)
sys.path[:0]=[str(APP),str(APP/'tests')]
os.environ.update(PE_MODE='demo',PE_SECURE='0')
for k in ['PE_DATA','PE_WIFI_IP','PE_WIFI_NET','PE_PUBLIC_URL','PE_HOST']:os.environ.pop(k,None)
from test_pilot import Pilot
import test_pilot
from pilot_helpers import ready,launch,publish,ok
from test_course_books import send,enter,freeze
import openpyxl,database as db
from access import local_interface,qr_png

def prepare(site):
    # 临时目录独立建库。演练使用系统现有的 Excel、问卷及报告接口。
    test_pilot.TERM='2026–2027 学年第一学期（模拟）'
    p=Pilot()
    p.setUp()
    assert db.DEMO and db.DB.name=='mock.db' and db.DB.parent!=APP/'var'
    ids=[]
    for i in (1,2):
        tid,path,whole=p.add(cls=f'体教{i}班',n=15)
        ids.append(tid)
    pw=[ready(p.admin,p.a,1)]+[''.join(secrets.choice('0123456789') for _ in range(10))for _ in range(2)]
    with db.connect(True) as c:
        for role,password in zip(('office','dept'),pw[1:]):
            c.execute('UPDATE users SET pw=? WHERE username=?',(db.HASH.hash(password),role))
    res=p.a.post(f'/api/teacher/course-book/{ids[0]}/template',json={'ids':ids,'blank':True,'simple':True})
    assert res.is_success
    wb=openpyxl.load_workbook(io.BytesIO(res.content))
    rng=random.Random(526)
    assert len(wb.sheetnames)==2
    for i,s in enumerate(wb):
        for j in range(15):
            k=i*15+j+1
            scores=[min(98,max(62,round(rng.gauss(v+i*2,6)))) for v in [90,82,76,83]]
            enter(s,scores,f'2026{k:04}',f'模拟学生{k:02}',line=2+j)
    raw=freeze(wb)
    stamp=ok(send(p.w,ids[0],raw,actor=p.a))['stamp']
    ok(send(p.w,ids[0],raw,stamp,actor=p.a))
    publish(p.admin,launch(p.admin,test_pilot.TERM,30),'A'*12+'B'*13+'C'*4+'D')
    notes=['两个班学生能够完成初级拳术的主要动作。模拟教学时，部分学生的口令与示范不同步，视频反思中对动作偏差的分析仍不够具体。',
           '本次为同网体验使用的模拟材料，暂不作往年数据对比。课堂练习采用分组示范，学生能辨认常见的步型错误。',
           '下一轮安排两次三分钟微格教学。每人选取一组弓步冲拳动作，提交正侧面视频及纠错记录。任课教师用同一量表复核口令、示范与纠错表现。']
    p.save(p.a,path,notes)
    doc=ok(p.a.get(path))
    assert doc['title']=='武术' and doc['count']==30 and doc['state']=='draft' and doc['report']['ready']
    db.WIFI=True
    db.PUBLIC_URL=site
    rid=int(path.split('/t')[-1])
    with db.connect() as c:assert c.execute('SELECT COUNT(*) FROM teaching_history WHERE report=? AND signature IS NOT NULL',(rid,)).fetchone()[0]==0
    return p,path,whole,rid,pw,doc['report']['automatic']['fusion']['overall']

if __name__=='__main__':
    p,path,whole,rid,pw,score=prepare('http://127.0.0.1:8786/')
    print('武术',rid,path,whole,score)
    p.doCleanups()
