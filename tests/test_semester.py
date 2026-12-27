"""整学期排课回归。使用临时库和服务器下载的工作簿，不接触真实账号。"""
from contextlib import ExitStack
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import openpyxl
from fastapi.testclient import TestClient
import database as db
import semester
from server import app
from test_reports import ok
from test_course_books import freeze

BASE='/api/admin/semester/'
FALL='2027–2028 学年第一学期'
SKILL='体育教学技能训练'
PING='乒乓球'
ONE=[FALL,SKILL,'2026级','体教一班','teacher','teacher','office','dept',30]
TWO=['',SKILL,'2026级','体教二班','office','','','',32]
NEW=[FALL,PING,2026,'体教一班','模拟甲（T001）','T001','模拟乙(t002)','模拟丙（T003）',30]

class ImportSemester(TestCase):
    def setUp(self):
        stack=ExitStack()
        self.addCleanup(stack.close)
        root=Path(stack.enter_context(TemporaryDirectory()))
        stack.enter_context(patch.multiple(db,ROOT=root,DB=root/'mock.db',PASSFILE=root/'accounts',DEMO=True,WIFI=False))
        db.init_db()
        for role in ['teacher','admin','office','dept']:
            c=self.client()
            ok(c.post('/api/try',json={'role':role}))
            c.headers['X-Session']=ok(c.get('/api/me'))['session']
            setattr(self,role,c)
        self.template=self.admin.get(BASE+'template').content

    def client(self):
        c=TestClient(app,headers={'X-Course-App':'1'})
        self.addCleanup(c.close)
        return c

    def sheet(self,*rows):
        wb=openpyxl.load_workbook(BytesIO(self.template))
        for i,row in enumerate(rows,5):
            for j,value in enumerate(row,1):wb.active.cell(i,j).value=value
        return freeze(wb)

    def send(self,raw,stamp=None,actor=None,**extra):
        return (actor or self.admin).post(BASE+('preview' if stamp is None else 'apply'),data=dict(stamp=stamp or '',**extra),
                files={'file':('开课表.xlsx',raw)})
    def preview(self,raw):
        obj=ok(self.send(raw))
        self.assertFalse(obj['errors'],obj['errors'])
        return obj
    def apply(self,raw,**extra):
        return ok(self.send(raw,self.preview(raw)['stamp'],**extra))
    def counts(self):
        with db.connect() as c:
            return [c.execute('SELECT COUNT(*) FROM '+tbl).fetchone()[0] for tbl in
                ['users','user_roles','account_setup','tasks','course_runs','course_members','semester_imports']]
    def change(self,c,role):
        ok(c.post('/api/role',json={'role':role}))
        del c.headers['X-Session']
        c.headers['X-Session']=ok(c.get('/api/me'))['session']

    def test_server_template_and_access(self):
        for actor in [self.teacher,self.office,self.dept]:
            self.assertEqual(actor.get(BASE+'template').status_code,403)
            self.assertEqual(self.send(self.template,actor=actor).status_code,403)
            self.assertEqual(self.send(self.template,'x',actor=actor).status_code,403)
        w=openpyxl.load_workbook(BytesIO(self.template))
        self.assertEqual(len(w.worksheets),1)
        self.assertEqual([v.value for v in w.active[4][:9]],semester.HEAD)
        self.assertEqual(w.active.freeze_panes,'B5')
        self.assertTrue(w.active.column_dimensions['L'].hidden)
        self.assertEqual(len(w.active.data_validations.dataValidation),3)
        self.assertEqual(self.send(self.template).status_code,400)
        self.assertEqual(self.send(b'not an excel file').status_code,400)
        self.assertIn('公式',self.send(self.sheet(ONE[:4]+['=1']+ONE[5:])).json()['detail'])
        w.create_sheet('副本')
        self.assertEqual(self.send(freeze(w)).status_code,400)
    def test_import_example_and_repeat_and_export(self):
        raw=self.admin.get(BASE+'template?sample=true').content
        before=self.counts()
        plan=self.preview(raw)
        self.assertEqual(before,self.counts())
        self.assertEqual(plan['summary']['new_classes'],4)
        self.assertEqual(plan['summary']['new_courses'],2)
        self.assertEqual(self.send(raw,'').status_code,409)
        term=plan['summary']['terms'][0]
        saved=ok(self.send(raw,plan['stamp']))
        self.assertFalse(saved['initial'])
        self.assertEqual(self.send(raw,plan['stamp']).status_code,409)
        self.assertEqual(self.apply(raw)['summary']['skipped'],4)
        resp=self.admin.get(BASE+'template',params={'term':term})
        self.assertEqual(self.preview(resp.content)['summary']['skipped'],4)
        tasks=[p for p in ok(self.teacher.get('/api/tasks')) if p['term']==term]
        self.assertEqual(len(tasks),3)
        self.assertEqual([p['course']['grade'] for p in tasks],['2026级']*3)
        self.assertTrue(all(p['course']['expected']==30 for p in tasks))
        self.change(self.office,'teacher')
        other=[p for p in ok(self.office.get('/api/tasks')) if p['term']==term]
        self.assertEqual([p['title'] for p in other],[PING])
        self.assertEqual(self.teacher.get('/api/tasks/'+str(other[0]['id'])).status_code,404)
        ids=[p['id'] for p in tasks if p['title']==SKILL]
        res=self.teacher.post(f'/api/teacher/course-book/{ids[0]}/template',json={'ids':ids,'blank':True})
        w=openpyxl.load_workbook(BytesIO(res.content))
        self.assertEqual(len(w.worksheets),2)
        self.assertIn('2026级',w.active['A4'].value)
        self.assertIsNone(w.active['A7'].value)
        w=openpyxl.load_workbook(BytesIO(resp.content));w.active['A5']='2028–2029 学年第一学期'
        self.assertEqual(self.apply(freeze(w))['summary']['new_classes'],4)
    def test_first_semester_formal(self):
        root=db.ROOT/'formal'
        with patch.multiple(db,ROOT=root,DB=root/'initial.db',PASSFILE=root/'initial',DEMO=False,WIFI=False):
            db.init_db()
            self.admin=self.client()
            password=next(row.split('\t')[-1] for row in db.PASSFILE.read_text().splitlines() if '\tadmin\t' in row)
            ok(self.admin.post('/api/login',json={'username':'admin','password':password}))
            self.admin.headers['X-Session']=ok(self.admin.get('/api/me'))['session']
            self.assertEqual(self.counts(),[1,1,0,0,0,0,0])
            self.assertEqual(self.admin.get(BASE+'template?sample=true').status_code,400)
            self.template=self.admin.get(BASE+'template').content
            raw=self.sheet([FALL,SKILL,'2026级','一班','甲（001）','乙（002）','丙（003）','丁（004）'],
                           ['',SKILL,'2026级','二班','003'],
                           ['',PING,'2026级','一班','001','001','003','004'],
                           ['',PING,'2026级','二班','乙'])
            plan=self.preview(raw)
            self.assertEqual(plan['summary']['new_accounts'],4)
            self.assertEqual(self.counts(),[1,1,0,0,0,0,0])
            result=self.apply(raw,authorize=True)
            self.assertEqual(self.counts(),[5,6,4,4,2,4,1])
            self.assertEqual({p['username'] for p in result['initial']},{'003','004'})
            with db.connect() as c:
                staff=semester.directory(c)
                self.assertEqual(set(staff['003']['roles']),{'teacher','office'})
                self.assertEqual(c.execute('SELECT leader FROM course_runs WHERE code=?',('27EX2120',)).fetchone()[0],staff['002']['id'])
            copy=self.admin.get(BASE+'template',params={'term':FALL}).content
            self.assertEqual(self.preview(copy)['summary']['skipped'],4)

    def test_new_people_activation_and_reissue(self):
        raw=self.sheet(NEW,['',PING,'2026','体教二班','模拟乙'])
        plan=self.preview(raw)
        self.assertEqual(plan['summary']['new_accounts'],3)
        self.assertEqual(self.send(raw,plan['stamp']).status_code,400)
        initial=ok(self.send(raw,plan['stamp'],authorize=True))['initial']
        codes={p['username']:p['code'] for p in initial}
        self.assertEqual(len(set(codes.values())),3)
        self.assertEqual(self.apply(raw)['summary']['skipped'],2)
        users=ok(self.admin.get('/api/admin'))['users']
        staff=next(p for p in users if p['username']=='t002')
        self.assertTrue(staff['pending_setup'])
        self.assertEqual(set(staff['roles']),{'teacher','office'})
        url=f"/api/admin/users/{staff['id']}/issue-setup"
        self.assertEqual(self.teacher.post(url,json={}).status_code,403)
        other=self.client()
        def login(pwd,**more):
            return other.post('/api/login',json=dict(username='T002',password=pwd,**more))
        self.assertTrue(ok(login(codes['t002']))['activate'])
        self.assertEqual(other.get('/api/me').status_code,401)
        code=ok(self.admin.post(url,json={}))['code']
        self.assertEqual(login(codes['t002']).status_code,401)
        self.assertEqual(login(code,new_password=code).status_code,400)
        self.assertTrue(ok(login(code,new_password='test-password-new'))['ok'])
        other.headers['X-Session']=ok(other.get('/api/me'))['session']
        self.assertEqual(self.admin.post(url,json={}).status_code,400)
        self.assertEqual(len(ok(other.get('/api/tasks'))),1)
        self.assertEqual(self.client().post('/api/login',json=dict(username='t002',password=code)).status_code,401)
        with db.connect() as c:
            self.assertNotIn(code,c.execute('SELECT summary FROM semester_imports').fetchone()[0])
            self.assertNotIn(code,c.execute('SELECT pw FROM users WHERE username=?',('t002',)).fetchone()[0])
    def test_expiry_and_wifi(self):
        raw=self.sheet(NEW)
        with patch.object(db,'WIFI',True):
            self.assertTrue(ok(self.send(raw))['errors'])
            self.assertEqual(self.apply(self.sheet(ONE))['summary']['new_classes'],1)
        data=self.apply(raw,authorize=True)
        first=data['initial'][0]
        with db.connect(True) as c:c.execute('UPDATE account_setup SET expires=0')
        r=self.client().post('/api/login',json=dict(username=first['username'],password=first['code']))
        self.assertIn('过期',r.json()['detail'])
    def test_roles_and_conflicts(self):
        with db.connect(True) as c:
            db.add_user(c,'s001','同名','teacher','test-password')
            db.add_user(c,'s002','同名','teacher','test-password')
            c.execute("UPDATE users SET active=0 WHERE username='dept'")
        for name,hint in [('同名','重名'),('甲（s001）','不一致'),('admin','管理员'),('未知名','查不到'),('dept','停用')]:
            self.assertIn(hint,str(ok(self.send(self.sheet(ONE[:4]+[name]+ONE[5:])))['errors']))
        with db.connect(True) as c:c.execute("UPDATE users SET active=1 WHERE username='dept'")
        raw=self.sheet([FALL,SKILL,2026,'甲','@s001','同名（s002）','s002','dept'])
        plan=self.preview(raw)
        self.assertEqual(plan['summary']['grants'],1)
        self.assertEqual(self.send(raw,plan['stamp']).status_code,400)
        self.apply(raw,authorize=True)
        with db.connect() as c:
            uid=c.execute("SELECT id FROM users WHERE username='s002'").fetchone()[0]
            self.assertEqual(db.role_list(c,uid),['teacher','office'])
        too_many=[FALL,PING,2026,'甲','teacher','teacher','teacher','teacher']
        self.assertIn('超出',str(ok(self.send(self.sheet(too_many)))['errors']))
    def test_duplicates_stale_and_atomic(self):
        first=self.counts()
        for bad in [['','不存在的课',2026,'甲','teacher','teacher','office','dept'],
                    TWO[:5]+['office'],ONE[:4]+['office']+ONE[5:],TWO[:8]+[0],TWO[:8]+[1501]]:
            body=ok(self.send(self.sheet(ONE,bad)))
            self.assertTrue(body['errors'])
            self.assertNotIn('stamp',body)
            self.assertEqual(self.counts(),first)
        raw=self.sheet(ONE,TWO,ONE)
        p=self.preview(raw)
        self.assertEqual(p['summary']['skipped'],1)
        self.assertEqual(self.send(self.sheet(ONE),p['stamp']).status_code,409)
        old=db.add_task
        def failing(c,code,term,cls,*args,**kwargs):
            if cls=='体教二班':raise ValueError('模拟第二行保存失败')
            return old(c,code,term,cls,*args,**kwargs)
        more=self.sheet(NEW,ONE,TWO)
        stamp=self.preview(more)['stamp']
        with patch.object(db,'add_task',failing):
            self.assertEqual(self.send(more,stamp,authorize=True).status_code,400)
        self.assertEqual(self.counts(),first)
        self.apply(self.sheet(ONE))
        self.assertEqual(self.send(raw,p['stamp']).status_code,409)
        self.assertIn('冲突',str(ok(self.send(self.sheet(ONE[:8]+[29])))['errors']))
        self.assertEqual(self.apply(self.sheet([FALL]+TWO[1:]))['summary']['new_classes'],1)
        with db.connect(True) as c:c.execute("UPDATE course_runs SET state='archived' WHERE term=?",(FALL,))
        self.assertIn('归档',str(ok(self.send(self.sheet(ONE[:3]+['三班']+ONE[4:])))['errors']))
        self.assertEqual(self.preview(raw)['summary']['skipped'],3)
    def test_catalog_multiple_terms_and_grades(self):
        raw=self.sheet(*[[FALL if not j else '',code,2026,'一班','模拟教师','teacher','office','dept'] for j,code in enumerate(db.CAT)])
        plan=self.preview(raw)
        self.assertEqual(len([x for x in plan['checks'] if x['pending']]),14)
        self.assertEqual(self.send(raw,plan['stamp']).status_code,400)
        saved=self.apply(raw,reviewed=True)
        self.assertEqual(saved['summary']['new_courses'],64)
        data=self.sheet(['春季',SKILL,'2025级','1班',*ONE[4:]],['',SKILL,'2026级','1班','teacher'],
                        ['秋季','27D53141','2026级','甲班',*ONE[4:]])
        self.assertEqual(self.apply(data)['summary']['new_classes'],3)
        self.assertEqual(self.apply(data)['summary']['skipped'],3)
