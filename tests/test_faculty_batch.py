"""按学年分发空表和签发登录凭证，全部在临时数据库中测试。"""
from io import BytesIO
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile
from urllib.parse import unquote

import openpyxl
import database as db
import faculty_access as auth
from faculty_batch import BASE
import test_semester
from pilot_helpers import ok,login,ready,ENTRY,SIGN,INK
from test_course_books import enter,freeze,send

class FacultyBatch(TestCase):
    def setUp(self):
        self.w=test_semester.ImportSemester()
        self.addCleanup(self.w.doCleanups)
        self.w.setUp()
        self.admin=self.w.admin
        self.year=auth.school_year()
        self.term=f'{self.year}–{self.year+1} 学年第一学期'
        self.fall=self.add(0,1,1)
        self.add(0,2,2)
        self.add(0,3,1)
        self.add(1,1,1)

    def add(self,course,cls,teacher,term=None):
        task=dict(code=auth.SIX[course],grade='2026级',term=term or self.term,
            class_name=f'体育教育 {cls} 班',teacher=teacher,leader=1,office=2,dept=3,expected=1,reviewed=True)
        return ok(self.admin.post('/api/admin/tasks',json=task))['id']

    def group(self,scope=None):
        data=ok(self.admin.get(BASE))
        return next(g for g in data['groups'] if g['key']==(scope or 'year-'+str(self.year)))

    def payload(self,g,mode=None,ids=None):
        data=dict(key=g['key'],revision=g['revision'])
        if mode:
            data.update(year=self.year,mode=mode,ids=ids or [p['id'] for p in g['people'] if p['mode']==mode],confirmed=True)
        return data

    def sign(self,g,mode='issue',ids=None):
        return self.admin.post(BASE+'/keys',json=self.payload(g,mode,ids))

    def archive(self,g):
        resp=self.admin.post(BASE+'/templates',json=self.payload(g))
        self.assertTrue(resp.is_success,resp.content[:40])
        return ZipFile(BytesIO(resp.content))

    def test_yearly_scope_same_as_teacher_and_no_roster(self):
        self.add(0,1,1,self.term.replace('第一','第二'))
        self.add(3,1,1,f'{self.year-1}–{self.year} 学年第一学期')
        g=self.group()
        self.assertEqual((len(g['people']),g['terms'],g['files']),(2,2,4))
        self.assertEqual([p['id'] for p in g['people']],[1,2])
        with self.archive(g) as pack:
            self.assertEqual(len(pack.namelist()),4)
            self.assertTrue(all('/' in n and n.endswith('.xlsx') for n in pack.namelist()))
        personal=lambda uid:self.admin.post(BASE+'/templates',json=dict(**self.payload(g),teacher=uid))
        with ZipFile(BytesIO(personal(1).content)) as subset:
            self.assertEqual(len(subset.namelist()),3)
        self.assertEqual(openpyxl.load_workbook(BytesIO(personal(2).content)).sheetnames,['体育教育 2 班'])
        self.assertEqual(personal(3).status_code,400)
        teacher=self.w.client()
        ready(self.admin,teacher,1)
        path=f'/api/teacher/course-book/{self.fall}/mine'
        def same():
            g=self.group('term-'+self.term)
            original=teacher.post(path,json={})
            filename=unquote(original.headers['content-disposition'].split("''")[-1])
            with self.archive(g) as pack:
                self.assertEqual(len(pack.namelist()),3)
                raw=pack.read(filename)
            with ZipFile(BytesIO(raw)) as a,ZipFile(BytesIO(original.content)) as b:
                self.assertEqual(a.namelist(),b.namelist())
                for name in a.namelist():
                    if name!='docProps/core.xml':self.assertEqual(a.read(name),b.read(name))
            return openpyxl.load_workbook(BytesIO(raw))
        book=same()
        self.assertEqual(book.sheetnames,['体育教育 1 班','体育教育 3 班'])
        enter(book.active,[72,80,90,88],'000222','模拟学员只在成绩里',2)
        data=freeze(book)
        stamp=ok(send(None,self.fall,data,actor=teacher))['stamp']
        ok(send(None,self.fall,data,stamp,teacher))
        after=same()
        self.assertTrue(all(cell.value is None for s in after for row in s.iter_rows(min_row=7) for cell in row))
        self.assertTrue(ok(teacher.get('/api/me'))['user']['signed'])
        with db.connect() as c:self.assertEqual(c.execute('SELECT count(*) FROM staff_keys').fetchone()[0],1)

    def test_batch_annual_code_and_safe_retry(self):
        g=self.group()
        with patch.object(auth.secrets,'randbelow',side_effect=[347,347,9276]):
            res=self.sign(g)
        self.assertEqual(res.status_code,200)
        self.assertEqual(res.headers['cache-control'],'no-store')
        sheet=openpyxl.load_workbook(BytesIO(res.content)).active
        self.assertEqual(sheet.max_row,6)
        self.assertEqual(sheet['E5'].value,'0347')
        self.assertEqual(sheet['E6'].value,'9276')
        self.assertIn('武术',sheet['C5'].value)
        self.assertIn('田径',sheet['C5'].value)
        self.assertIn('1、3班',sheet['D5'].value)
        self.assertEqual(self.sign(g).status_code,409)
        self.assertEqual(self.sign(self.group(),'issue',[1]).status_code,400)
        self.assertNotIn('激活',str(list(sheet.values)))
        self.assertEqual(sheet['E4'].value,'四位年度码')
        key=sheet['E5'].value
        for path in (BASE,'/api/admin/faculty'):
            self.assertNotIn('\"pin\"',self.admin.get(path).text)
        teacher=self.w.client()
        login(teacher,key)
        ok(teacher.post(SIGN,json={'consent':True,'ink':INK}))
        g=self.group()
        self.assertEqual([p['mode'] for p in g['people']],['resend','resend'])
        self.assertEqual(self.sign(g,'issue',[1]).status_code,400)
        second=self.sign(g,'resend',[2])
        self.assertEqual(second.status_code,200)
        w=openpyxl.load_workbook(BytesIO(second.content)).active
        self.assertEqual(w.max_row,5)
        self.assertNotEqual(w['E5'].value,sheet['E6'].value)
        who=self.w.client()
        self.assertEqual(who.post(ENTRY,json={'pin':sheet['E6'].value}).status_code,403)
        login(who,w['E5'].value)
        ok(teacher.post('/api/logout'))
        self.assertTrue(login(teacher,key)['user']['signed'])

    def test_roles_stale_preview_and_rollback(self):
        g=self.group()
        for who in (self.w.office,self.w.dept,self.w.client()):
            self.assertIn(who.get(BASE).status_code,[401,403])
            self.assertIn(who.post(BASE+'/templates',json=self.payload(g)).status_code,[401,403])
            self.assertIn(who.post(BASE+'/keys',json=self.payload(g,'issue')).status_code,[401,403])
        self.assertEqual(self.sign(g,ids=[1,1]).status_code,400)
        self.assertEqual(self.sign(g,ids=[3]).status_code,400)
        self.add(1,2,2)
        self.assertEqual(self.sign(g).status_code,409)
        self.assertEqual(self.admin.post(BASE+'/templates',json=self.payload(g)).status_code,409)
        with patch('faculty_batch.key_book',side_effect=ValueError('模拟失败')):
            self.assertEqual(self.sign(self.group()).status_code,400)
        with db.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM staff_keys').fetchone()[0],0)
            self.assertEqual(c.execute('SELECT count(*) FROM staff_log').fetchone()[0],0)
