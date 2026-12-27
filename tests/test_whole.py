"""隔离库，均走网站实际登录、分班导入、匿名自评、课程签批和下载接口。"""
from contextlib import ExitStack
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile
from fastapi.testclient import TestClient
import openpyxl
import database as db
from server import app
from test_reports import ok,close_survey,INK,NOTES
from test_course_books import enter,freeze,send

class Whole(TestCase):
    def setUp(self):
        stack=ExitStack()
        self.addCleanup(stack.close)
        root=Path(stack.enter_context(TemporaryDirectory()))
        stack.enter_context(patch.multiple(db,ROOT=root,DB=root/'mock.db',PASSFILE=root/'accounts',DEMO=True,WIFI=False))
        db.init_db()
        for role in ['teacher','admin','office','dept']:
            c=TestClient(app,headers={'X-Course-App':'1'})
            self.addCleanup(c.close)
            ok(c.post('/api/try',json={'role':role}))
            c.headers['X-Session']=ok(c.get('/api/me'))['session']
            setattr(self,role,c)
        self.staff=dict(code='27EX2120',term='模拟学期',grade='2026级',office=2,dept=3,leader=1,reviewed=True)
        # 预置升级前已建立的统一签批课程，回归验证其旧接口、权限和归档。
        # 新学期开课与独立签批由 test_teaching 及下方 64 门课程测试覆盖。
        with db.connect(True) as c:
            c.execute("INSERT INTO course_runs(term,code,leader,office,dept,updated) VALUES(?,?,1,2,3,?)",
                    (self.staff['term'],self.staff['code'],db.now()))
        self.a=self.new('一班',1)
        self.path='/api/course-runs/'+str(ok(self.teacher.get('/api/tasks/'+str(self.a)))['course']['id'])
    def new(self,name,teacher):
        return ok(self.admin.post('/api/admin/tasks',json=dict(self.staff,class_name=name,teacher=teacher)))['id']
    def switch(self,c,role):
        ok(c.post('/api/role',json={'role':role}))
        del c.headers['X-Session']
        c.headers['X-Session']=ok(c.get('/api/me'))['session']
    def read(self,actor=None):
        return ok((actor or self.teacher).get(self.path))
    def book(self,actor,ids):
        res=actor.post(f'/api/teacher/course-book/{ids[0]}/template',json={'ids':ids,'blank':True})
        self.assertEqual(res.status_code,200,res.content[:120])
        return openpyxl.load_workbook(BytesIO(res.content))
    def upload(self,actor,tid,values):
        w=self.book(actor,[tid])
        for i,(sid,x) in enumerate(values):
            enter(w.active,[x]*3,sid,'测试同学',7+i)
        raw=freeze(w)
        r=ok(send(self,tid,raw,actor=actor))
        return ok(send(self,tid,raw,r['stamp'],actor))
    def publish(self,tid,answers,share=20):
        path=close_survey(self.admin,tid,answers=[[x]*len(ok(self.admin.get(f"/api/tasks/{tid}"))["rule"]["goals"]) for x in answers])
        return ok(self.admin.post(path,json={'student_percent':share}))
    def write(self,actor=None,notes=NOTES):
        return (actor or self.teacher).post(self.path+'/analysis',json={'token':self.read(self.admin)['report']['token'],'answers':notes})
    def sign(self,c,op,ink=INK,token=None):
        return c.post(self.path+'/action',json={'token':token or self.read(self.admin)['report']['token'],'signature':ink,'action':op,'note':'模拟复核'})
    def test_separate_teachers_pool_and_archive(self):
        b=self.new('二班',2)
        self.switch(self.office,'teacher')
        self.assertEqual(self.office.get('/api/tasks/'+str(self.a)).status_code,404)
        self.assertEqual(self.teacher.get('/api/tasks/'+str(b)).status_code,404)
        self.assertEqual(self.teacher.post(f'/api/teacher/course-book/{self.a}/template',json={'ids':[self.a,b]}).status_code,400)
        self.upload(self.teacher,self.a,[('0001',100)])
        self.assertEqual(self.teacher.post(f'/api/tasks/{self.a}/action',json={'version':1,'action':'submit','signature':INK}).status_code,409)
        self.assertEqual(self.teacher.post(f'/api/tasks/{self.a}/analysis',json={'version':1,'rev':0,'answers':NOTES}).status_code,409)
        self.publish(self.a,['A'])
        self.assertIsNone(self.read()['report']['automatic'])
        self.assertEqual(self.write().status_code,400)
        self.upload(self.office,b,[('0002',40),('0003',40),('0004',40)])
        self.publish(b,['E','E'])
        t=self.read()
        self.assertNotIn('rows',t['data'])
        self.assertEqual(t['data']['avg']['total'],55)
        f=t['report']['automatic']['fusion']
        self.assertAlmostEqual(f['student_overall'],(1+.2+.2)/3)
        self.assertAlmostEqual(f['overall'],.55*.8+(1+.2+.2)/3*.2)
        self.assertNotAlmostEqual(f['overall'],sum(x['mix']['overall'] for x in t['classes'])/2)
        self.assertEqual(t['report']['publication']['counts'],[[1,0,0,0,2]]*3)
        self.assertEqual(self.write(self.office).status_code,403)
        self.assertEqual(self.sign(self.office,'submit').status_code,403)
        self.assertFalse(ok(self.write(notes=['草稿','','']))['report']['ready'])
        self.assertEqual(self.sign(self.teacher,'submit').status_code,400)
        before=ok(self.write())['report']['token']
        self.upload(self.office,b,[('0002',50),('0003',30),('0004',40)])
        self.assertTrue(self.read()['report']['stale'])
        self.assertEqual(self.sign(self.teacher,'submit',token=before).status_code,409)
        ok(self.write())
        self.assertEqual(self.sign(self.teacher,'submit',None).status_code,400)
        self.assertEqual(self.read()['events'],[])
        ok(self.sign(self.teacher,'submit'))
        self.assertEqual(self.admin.post('/api/admin/tasks',json=dict(self.staff,class_name='新增班',teacher=1)).status_code,400)
        self.assertEqual(self.admin.post('/api/admin/surveys',json={'task_id':b,'count':1,'kind':'goals'}).status_code,400)
        self.assertEqual(self.teacher.post(f'/api/teacher/course-book/{self.a}/template',json={'ids':[self.a]}).status_code,400)
        self.switch(self.office,'office')
        self.assertEqual(self.sign(self.office,'approve',[]).status_code,400)
        ok(self.sign(self.office,'return'))
        t=self.read()
        self.assertEqual(t['version'],2)
        self.assertFalse(t['report']['ready'])
        ok(self.write());ok(self.sign(self.teacher,'submit'));ok(self.sign(self.office,'approve'))
        self.assertEqual(self.sign(self.dept,'confirm',None).status_code,400)
        self.assertEqual(self.admin.get(self.path+'/pdf').status_code,400)
        with patch('report_pdf.render',side_effect=ValueError('模拟归档异常')):
            self.assertEqual(self.sign(self.dept,'confirm').status_code,400)
        self.assertEqual(self.read()['state'],'dept')
        ok(self.sign(self.dept,'confirm'))
        pdf=self.teacher.get(self.path+'/pdf').content
        self.assertTrue(pdf.startswith(b'%PDF'))
        key=t['id']
        req=dict(ids=[key],include_grades=True)
        self.assertEqual(self.teacher.post('/api/admin/course-archives',json=req).status_code,403)
        with ZipFile(BytesIO(self.admin.post('/api/admin/course-archives',json=req).content)) as z:
            self.assertEqual(len(z.namelist()),3)
            self.assertEqual(z.read(z.namelist()[0]),pdf)
        db.init_db()
        self.assertEqual(self.admin.get(self.path+'/pdf').content,pdf)
        self.assertEqual(self.read()['state'],'archived')
    def test_grade_and_one_file(self):
        b=self.new('二班',1)
        w=self.book(self.teacher,[self.a,b])
        self.assertEqual(w.sheetnames,['一班','二班'])
        for i,s in enumerate(w):
            self.assertFalse(s.protection.sheet)
            self.assertEqual(s['A7'].number_format,'@')
            self.assertIn('2026级',s['A4'].value)
            self.assertEqual([s[f'{k}7'].value for k in 'ABCDE'],[None]*5)
            enter(s,[90,80,70],'0001')
        self.assertIn('重复',send(self,self.a,freeze(w)).json()['detail'])
        w.worksheets[1]['A7']='0002'
        w.worksheets[1]['C7']=101
        self.assertIn('C7',send(self,self.a,freeze(w)).json()['detail'])
        self.assertEqual(self.read()['count'],0)
        w.worksheets[1]['C7']=90
        raw=freeze(w)
        info=ok(send(self,self.a,raw))
        self.assertEqual([t['total'] for t in info['classes']],[84,84])
        ok(send(self,self.a,raw,info['stamp']))
        self.assertEqual(ok(self.teacher.get(f'/api/tasks/{b}'))['data']['rows'][0]['sid'],'0002')
        self.assertIsNone(self.book(self.teacher,[b]).active['A7'].value)
        self.publish(self.a,['A'])
        p=self.publish(b,['B'],30)
        self.assertIn('比例不一致',str(self.read()['issues']))
        ok(self.admin.post(f"/api/admin/surveys/{p['sid']}/publish",json={'student_percent':20,'current_id':p['id'],'current_sid':p['sid']}))
        self.assertTrue(self.read()['can_write'])
    def test_leader_is_not_class_teacher_and_signs_twice(self):
        self.upload(self.teacher,self.a,[('0007',80)])
        self.publish(self.a,['B'])
        ok(self.write())
        payload=dict(leader=2,office=2,dept=3,rev=self.read()['rev'],grades={str(self.a):'2025级'})
        self.assertEqual(self.teacher.post(self.path+'/staff',json=payload).status_code,403)
        ok(self.admin.post(self.path+'/staff',json=payload))
        self.assertEqual(self.read()['classes'][0]['grade'],'2025级')
        self.assertEqual(self.write().status_code,403)
        self.switch(self.office,'teacher')
        self.assertFalse(self.read(self.office)['report']['ready'])
        ok(self.write(self.office))
        ok(self.sign(self.office,'submit'))
        self.switch(self.office,'office')
        self.assertEqual(self.sign(self.office,'approve').status_code,400)
        ok(self.sign(self.office,'approve',[[[x,y+.05] for x,y in INK[0]]]))
        ok(self.sign(self.dept,'confirm'))
        self.assertEqual(self.read()['overall'],.8)
    def test_missing_students_empty_tab_and_changed_grade(self):
        b=self.new('二班',1)
        payload=dict(leader=1,office=2,dept=3,rev=self.read()['rev'],expected={str(self.a):2})
        ok(self.admin.post(self.path+'/staff',json=payload))
        w=self.book(self.teacher,[self.a,b])
        enter(w.active,[88,77,92],'0001')
        error=send(self,self.a,freeze(w))
        self.assertIn('应交 2 人，实际 1 人',error.json()['detail'])
        enter(w.active,[99,72,74],'0002',line=8)
        p=ok(send(self,self.a,freeze(w)))
        self.assertEqual(p['remaining'],['二班'])
        payload.update(rev=self.read()['rev'],grades={str(self.a):'2025级'})
        ok(self.admin.post(self.path+'/staff',json=payload))
        self.assertIn('年级',send(self,self.a,freeze(w),p['stamp']).json()['detail'])
        self.assertEqual(self.read()['count'],0)
    def test_all_templates(self):
        from pilot_helpers import SIX,launch,publish,signed,ready
        pin=ready(self.admin,self.teacher,1)
        courses=ok(self.admin.get('/api/admin'))['courses']
        self.assertEqual(len(courses),64)
        for item in courses:
            with self.subTest(course=item['code']):
                data=dict(self.staff,teacher=1,code=item['code'],term='逐门试填',class_name='体教班')
                tid=ok(self.admin.post('/api/admin/tasks',json=data))['id']
                w=self.book(self.teacher,[tid])
                sh=w.active
                self.assertEqual([x.value for x in sh[5] if x.value],['学号','姓名',*item['fields']])
                self.assertTrue(all(sh.row_dimensions[k].hidden for k in [1,2,3,6]))
                self.assertTrue(all(x.value is None for x in sh[7]))
                enter(sh,[80]*len(item['fields']),'00031')
                raw=freeze(w)
                preview=ok(send(self,tid,raw))
                self.assertEqual(preview['classes'][0]['count'],1)
                ok(send(self,tid,raw,preview['stamp']))
                if item['code'] in SIX:
                    publish(self.admin,launch(self.admin,data['term'],1),['B'])
                else:self.publish(tid,['B'])
                run=ok(self.teacher.get('/api/tasks/'+str(tid)))['course']['teaching_id']
                rep=ok(self.teacher.get('/api/course-runs/'+str(run)))
                if item.get('pending'):
                    self.assertFalse(rep['can_write'])
                    self.assertTrue(rep['issues'])
                else:
                    self.assertTrue(rep['can_write'])
                    self.assertAlmostEqual(rep['report']['automatic']['fusion']['overall'],.8)
                    self.path='/api/course-runs/'+str(run)
                    ok(self.write())
                    for actor,op in [(self.teacher,'submit'),(self.office,'approve'),(self.dept,'confirm')]:
                        if op=='submit':
                            ok(actor.post(self.path+'/action',json=signed(actor,self.path,pin)))
                        else:ok(self.sign(actor,op))
                    self.assertTrue(self.admin.get(self.path+'/pdf').content.startswith(b'%PDF'))

