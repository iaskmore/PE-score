"""模拟整门课的匿名自评，不使用实际账号、名册或答卷。"""
from io import BytesIO
import json
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

from fastapi.testclient import TestClient
import openpyxl
import database as db
import reports
from server import app
from test_reports import ok,INK
import test_whole

class CourseSurveys(TestCase):
    def setUp(self):
        w=self.w=test_whole.Whole()
        self.addCleanup(w.doCleanups)
        w.setUp()
        self.b=w.new('二班',1)
        self.admin=w.admin
        self.path='/api/admin/course-surveys/'+w.path.split('/')[-1]
        self.a=w.a
        self.selected={self.a:2,self.b:3}
        with db.connect(True) as c:
            for tid,n in self.selected.items():
                c.execute("UPDATE course_members SET expected=? WHERE task=?",(n,tid))

    def student(self):
        client=TestClient(app,headers={'X-Course-App':'1'})
        self.addCleanup(client.close)
        return client

    def plan(self):
        return ok(self.admin.get(self.path))
    def start(self,mode='class',**kw):
        fields=dict(stamp=self.plan()['stamp'],counts=self.selected,student_percent=20,sharing=mode)
        return self.admin.post(self.path+'/start',json={**fields,**kw})
    def publish(self,**kw):
        return self.admin.post(self.path+'/publish',json={'stamp':kw.pop('stamp',None) or self.plan()['stamp'],'student_percent':20,**kw})
    def submit(self,url,choice='B'):
        student=self.student()
        ref=url.split('#class=')[-1]
        data=ok(student.post('/api/student/check',json={'ref':ref}))
        self.assertTrue(data['shared'])
        self.assertFalse({'roster','sid','uid','student','sums','received','count','username'} & data.keys())
        self.assertEqual(len(data['questions']),3)
        payload={'ref':ref,'choices':list(choice*3)}
        ok(student.post('/api/student/answer',json=payload))
        self.assertEqual(student.post('/api/student/answer',json=payload).status_code,400)
        return student

    def test_shared_privacy_before_grades(self):
        plan=self.plan()
        self.assertTrue(all(row['graded'] is None for row in plan['classes']))
        self.assertEqual({r['task']:r['capacity'] for r in plan['classes']},self.selected)
        data=ok(self.start())
        r1,r2=data['classes']
        refs=[r['url'].split('#class=')[1] for r in [r1,r2]]
        self.assertNotEqual(refs[0],refs[1])
        for user in [self.w.teacher,self.w.office,self.w.dept,self.student()]:
            for suffix in ['', '/pack']:
                self.assertIn(user.get(self.path+suffix).status_code,(401,403))
            for suffix,extra in [('/start',dict(counts=self.selected,sharing='class')),('/publish',{})]:
                self.assertIn(user.post(self.path+suffix,json=dict(stamp=data['stamp'],student_percent=20,**extra)).status_code,(401,403))
        base='/api/admin/surveys/'+str(r1['sid'])
        self.assertTrue(self.admin.get(base+'/file/qr').content.startswith(b'\x89PNG'))
        self.assertEqual(self.admin.get(base+'/file/codes').status_code,400)
        with ZipFile(BytesIO(self.admin.get(self.path+'/pack').content)) as pack:
            self.assertEqual(len(pack.namelist()),4)
            self.assertEqual(len([i for i in pack.namelist() if i.endswith('.png')]),2)
            texts=[pack.read(x).decode('utf-8-sig') for x in pack.namelist() if x.endswith('.txt')]
            self.assertTrue(all(any(r['url'] in txt for txt in texts) for r in [r1,r2]))
        self.assertEqual(self.admin.post('/api/student/check',json={'ref':refs[0]}).status_code,403)
        self.assertEqual(self.w.teacher.post('/api/student/check',json={'ref':refs[0]}).status_code,403)
        client=self.student()
        self.assertEqual(client.post('/api/student/answer',json={'ref':refs[0],'choices':list('ABC')}).status_code,400)
        ok(client.post('/api/student/check',json={'ref':refs[0]}))
        for fields in [dict(choices=list('AB')),dict(choices=list('ABZ')),dict(scores=[20,30,40]),dict(choices=list('ABC'),sid='0007')]:
            self.assertGreaterEqual(client.post('/api/student/answer',json={'ref':refs[0],**fields}).status_code,400)
        self.assertEqual(client.post('/api/student/answer',json={'ref':refs[1],'choices':list('ABC')}).status_code,400)
        self.assertTrue(all(not r['received'] for r in self.plan()['classes']))
        self.submit(r1['url'],'A')
        self.assertFalse({'sums','values','counts','shares'}&ok(self.admin.get(base)).keys())
        self.assertEqual(self.publish(confirm_partial=True).status_code,400)
        self.submit(r2['url'],'E')
        self.submit(r2['url'],'C')
        self.assertEqual(self.publish(stamp=data['stamp'],confirm_partial=True).status_code,409)
        self.assertEqual(self.publish().status_code,400)
        self.assertTrue(all(r['status']=='open' for r in self.plan()['classes']))
        closed=ok(self.publish(confirm_partial=True))
        self.assertTrue(all(r['status']=='published' and 'url' not in r for r in closed['classes']))
        self.assertEqual(self.admin.get(self.path+'/pack').status_code,400)
        self.assertEqual(client.post('/api/student/check',json={'ref':refs[0]}).status_code,400)
        with db.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM survey_passes').fetchone()[0],0)
            self.assertEqual(json.loads(c.execute('SELECT sums FROM surveys WHERE id=?',(r2['sid'],)).fetchone()[0]),[[0,0,1,0,1]]*3)
            self.assertEqual(c.execute('SELECT count(*) FROM report_publications').fetchone()[0],2)
        self.assertIsNone(self.w.read()['report']['automatic'])
        self.w.upload(self.w.teacher,self.a,[('001',90),('002',90)])
        self.w.upload(self.w.teacher,self.b,[('003',60),('004',60),('005',60)])
        course=self.w.read()
        self.assertEqual(course['total'],72)
        self.assertAlmostEqual(course['overall'],.72*.8+(1+.6+.2)/3*.2)
        self.assertEqual(course['report']['publication']['counts'],[[1,0,1,0,1]]*3)
        self.assertNotIn(refs[0],json.dumps(course))
        self.assertEqual(self.publish(student_percent=25).status_code,400)
        ok(self.publish(student_percent=25,confirm_replace=True))
        self.assertAlmostEqual(self.w.read()['overall'],.72*.75+.6*.25)
        self.assertEqual(self.w.read()['total'],72)
        ok(self.w.write())
        ok(self.w.sign(self.w.teacher,'submit',INK))
        self.assertEqual(self.admin.get(self.path).status_code,400)
        self.assertEqual(self.publish(stamp=closed['stamp']).status_code,400)

    def test_one_time_links_after_grades_and_atomic_publish(self):
        self.w.upload(self.w.teacher,self.a,[('010',75),('020',85)])
        self.w.upload(self.w.teacher,self.b,[('030',70),('040',85),('050',90)])
        self.assertEqual(self.start(counts={self.a:2,self.b:4}).status_code,400)
        self.assertTrue(all(r['status']=='new' for r in self.plan()['classes']))
        self.assertEqual(self.start(student_percent=21.234).status_code,400)
        rows=ok(self.start('individual',student_percent=17.5))['classes']
        self.assertEqual(self.plan()['student_percent'],17.5)
        self.assertEqual(self.start().status_code,400)
        with ZipFile(BytesIO(self.admin.get(self.path+'/pack').content)) as files:
            self.assertEqual(len(files.namelist()),2)
            for key in files.namelist():
                w=openpyxl.load_workbook(BytesIO(files.read(key)))
                link=w.active['C5'].value
                ref,code=link.split('#')[1].split('.')
                self.assertEqual(self.student().post('/api/student/check',json={'ref':ref}).status_code,400)
                args={'ref':ref,'code':code,'choices':list('BCD')}
                ok(self.student().post('/api/student/answer',json=args))
                self.assertEqual(self.student().post('/api/student/answer',json=args).status_code,400)
        before=reports.publish_one
        def fail(c,u,sid,x):
            if sid==rows[1]['sid']:raise ValueError('模拟第二个班发生错误')
            return before(c,u,sid,x)
        with patch.object(reports,'publish_one',side_effect=fail):
            self.assertEqual(self.publish(confirm_partial=True).status_code,400)
        self.assertTrue(all(r['status']=='open' and not r['current_id'] for r in self.plan()['classes']))
        ok(self.publish(student_percent=17.5,confirm_partial=True))
        f=self.w.read()['report']['automatic']['fusion']
        self.assertEqual(f['student_percent'],17.5)
        self.assertEqual(f['student'],[.8,.6,.4])

    def test_mixed_progress_existing_and_extra_class(self):
        self.w.publish(self.a,['A'])
        data=ok(self.start(counts={self.b:3}))
        first,second=data['classes']
        self.assertEqual(first['status'],'published')
        self.assertEqual(second['status'],'open')
        self.submit(second['url'])
        ok(self.admin.post('/api/admin/surveys/'+str(second['sid'])+'/close',json={}))
        self.assertEqual(self.plan()['classes'][1]['status'],'closed')
        self.assertEqual(ok(self.publish())['classes'][0]['current_id'],first['current_id'])
        self.assertEqual(self.start().status_code,400)
        extra=self.w.new('新班',1)
        p=ok(self.start(counts={extra:1}))
        self.assertEqual(len(p['classes']),3)
        new=next(r for r in p['classes'] if r['task']==extra)
        self.submit(new['url'])
        self.assertEqual(self.student().post('/api/student/check',json={'ref':new['url'].split('=')[1]}).status_code,400)
        self.assertTrue(all(r['status']=='published' for r in ok(self.publish())['classes']))

    def test_grades_from_teacher_and_unmatched_counts(self):
        # 名单由教师维护。管理员发布后上传人数少于问卷数，容许保存原始分但暂停合成。
        from test_course_books import enter,freeze,send
        with db.connect(True) as c:c.execute('UPDATE course_members SET expected=NULL')
        a,b=ok(self.start())['classes']
        self.submit(a['url'])
        self.submit(a['url'])
        self.submit(b['url'])
        ok(self.publish(confirm_partial=True))
        w=self.w.book(self.w.teacher,[self.a])
        enter(w.active,[85,90,95],'模拟同学','0001')
        self.assertIn('粘贴颠倒',send(self.w,self.a,freeze(w)).json()['detail'])
        enter(w.active,[85,90,95],1,'模拟同学')
        w.active['A7'].number_format='0000'
        raw=freeze(w)
        preview=ok(send(self.w,self.a,raw))
        self.assertIsNone(preview['classes'][0]['mix'])
        self.assertTrue(preview['classes'][0]['count_issue'])
        ok(send(self.w,self.a,raw,preview['stamp']))
        task=ok(self.w.teacher.get(f'/api/tasks/{self.a}'))
        self.assertEqual(task['data']['rows'][0]['sid'],'0001')
        self.assertIsNone(task['report']['automatic'])
        self.assertTrue(self.plan()['issues'])
        self.assertFalse(self.w.read()['can_write'])
        self.w.upload(self.w.teacher,self.a,[('0001',85),('0002',90)])
        self.w.upload(self.w.teacher,self.b,[('0003',75)])
        self.assertTrue(self.w.read()['can_write'])

    def test_all_course_surveys_before_teacher_data(self):
        total=0
        for code,rule in db.CAT.items():
            with self.subTest(code=code):
                fields=dict(self.w.staff,code=code,term='开课前配置自评',class_name='匿名一班',teacher=1,expected=3)
                tid=ok(self.admin.post('/api/admin/tasks',json=fields))['id']
                with db.connect() as c:
                    key=c.execute('SELECT course FROM course_members WHERE task=?',(tid,)).fetchone()[0]
                self.path='/api/admin/course-surveys/'+str(key)
                from pilot_helpers import launch,SIX
                if code in SIX:
                    self.assertEqual(self.admin.get(self.path).status_code,400)
                    s=launch(self.admin,fields['term'],3,keys=[key])
                    self.assertEqual(s['received'],0)
                    self.assertEqual(len(s['courses']),1)
                    self.assertEqual(len(s['courses'][0]['questions']),len(rule['goals']))
                    total+=len(s['courses'][0]['questions'])
                    continue
                p=ok(self.start(counts={tid:3}))
                r=p['classes'][0]
                self.assertIsNone(r['graded'])
                self.assertEqual([x['detail'] for x in p['questions']],rule['texts'])
                self.assertEqual(len(rule['goals']),len(p['questions']))
                total+=len(p['questions'])
        self.assertEqual(len(db.CAT),64)
        self.assertEqual(total,280)

