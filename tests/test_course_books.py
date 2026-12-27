"""使用临时库，测试一门课多班的预览、权限、计算和原子保存。"""
from io import BytesIO
from zipfile import ZipFile
from unittest import TestCase
from unittest.mock import patch
import openpyxl
from test_reports import ok,prepare,close_survey,db
import test_reports

def freeze(w):
    data=BytesIO();w.save(data);return data.getvalue()

def enter(s,values,sid='0002',name='学生甲',line=7):
    for i,v in enumerate([sid,name,*values],1):s.cell(line,i).value=v

def send(q,tid,data,stamp=None,actor=None):
    path=f'/api/teacher/course-book/{tid}/'+('preview' if stamp is None else 'save')
    return (actor or q.teacher).post(path,data={'stamp':stamp or ''},files={'file':('class.xlsx',data)})

class CourseBooks(TestCase):
    def setUp(self):
        self.q=q=test_reports.TestReports()
        self.addCleanup(q.doCleanups);q.setUp()
        self.ids={r['role']:r['id'] for r in ok(q.admin.get('/api/admin'))['users'] if r['role'] in ('teacher','office','dept')}
    def add(self,code,name,term='模拟',**fields):
        return ok(self.q.admin.post('/api/admin/tasks',json={**self.ids,'term':term,'class_name':name,'code':code,'reviewed':True,**fields}))['id']
    def download(self,ids,items=False):
        res=self.q.teacher.post(f'/api/teacher/course-book/{ids[0]}/template',json={'ids':ids,'items':items})
        self.assertEqual(res.status_code,200,res.content[:160])
        return openpyxl.load_workbook(BytesIO(res.content))
    def check(self,tid):
        return ok(self.q.teacher.get(f'/api/tasks/{tid}'))
    def test_preview_save_and_conflicts(self):
        q=self.q
        wb=self.download([1,3])
        self.assertEqual(wb.sheetnames,['体育教育 1 班','体育教育 2 班'])
        a,b=wb.worksheets
        enter(a,[90,80,70]);enter(b,[40,70,101])
        bad=send(q,1,freeze(wb))
        self.assertEqual(bad.status_code,400)
        self.assertIn(b.title,bad.json()['detail']);self.assertIn('第 7 行',bad.json()['detail'])
        self.assertEqual(self.check(1)['version'],0)
        enter(b,[40,70,90])
        raw=freeze(wb)
        # 学生自评按班独立发布，不能将一班的结果套到二班。
        path=close_survey(q.admin,1,answers=[['A']*3])
        ok(q.admin.post(path,json={}))
        p=ok(send(q,1,raw))
        self.assertEqual([x['total'] for x in p['classes']],[84,57])
        self.assertIsNone(p['classes'][1]['mix'])
        self.assertAlmostEqual(p['classes'][0]['mix'],.8*p['classes'][0]['overall']+.2)
        self.assertTrue(all(self.check(t)['version']==0 for t in (1,3)))
        self.assertEqual(send(q,1,raw,'other').status_code,409)
        self.assertEqual(send(q,1,raw,actor=q.admin).status_code,403)
        self.assertEqual(send(q,1,raw,actor=q.office).status_code,403)
        enter(a,[91,80,70])
        self.assertEqual(send(q,1,freeze(wb),p['stamp']).status_code,409)
        saved=ok(send(q,1,raw,p['stamp']))
        self.assertTrue(saved['saved'])
        self.assertEqual([self.check(t)['data']['avg']['total'] for t in (1,3)],[84,57])
        self.assertEqual(send(q,1,raw,p['stamp']).status_code,400)
        same=self.download([1,3]);self.assertEqual(same.active['A7'].value,'0002')
        raw2=freeze(same)
        unchanged=ok(send(q,1,raw2))
        self.assertFalse(any(x['changed']for x in unchanged['classes']))
        ok(send(q,1,raw2,unchanged['stamp']))
        self.assertEqual(self.check(1)['version'],1)
        enter(same.worksheets[1],[50,65,89])
        raw3=freeze(same);pending=ok(send(q,1,raw3))
        prepare(q.teacher,q.admin,1)
        self.assertEqual(send(q,1,raw3,pending['stamp']).status_code,409)
        ok(q.sign(q.teacher,'submit'))
        self.assertEqual(send(q,1,raw3,pending['stamp']).status_code,400)
        self.assertEqual(self.check(3)['version'],1)
    def test_rollback(self):
        q=self.q;wb=self.download([1,3])
        for s in wb:enter(s,[99,80,70])
        data=freeze(wb);p=ok(send(q,1,data))
        def fail(c,tid,*args):
            if tid==3:raise ValueError('模拟保存中断')
        with patch.object(db,'record',fail):
            self.assertEqual(send(q,1,data,p['stamp']).status_code,400)
        for tid in [1,3]:self.assertIsNone(self.check(tid)['data'])
    def test_roster_identity_and_data(self):
        q=self.q
        uri='/api/teacher/course-book/1/template'
        for ids in [[1,2],[1,1],[],[1,7],[1,self.add('27EX2120','其他学期')]]:
            self.assertGreaterEqual(q.teacher.post(uri,json={'ids':ids}).status_code,400)
        wb=self.download([5])
        self.assertIsNone(wb.active['A7'].value)
        enter(wb.active,[90,80,70])
        self.assertIn('名单',send(q,5,freeze(wb)).json()['detail'])
        for cell,x in [('B3','体育教育 2 班'),('A8','0002'),('E7','=10+2'),('C7',-1),('D7','80%'),('D5','换列'),('C6','总评 25%'),('C3','X'),('G7',10)]:
            wb=self.download([1]);s=wb.active;enter(s,[85,75,65])
            if cell=='A8':enter(s,[65,56,40],sid='0040',line=8)
            s[cell].value=x
            self.assertEqual(send(q,1,freeze(wb)).status_code,400,(cell,x))
        wb=self.download([1]);enter(wb.active,[85,75,65]);wb.active['C7'].number_format='0%'
        self.assertEqual(send(q,1,freeze(wb)).status_code,400)
        self.assertEqual(send(q,2,freeze(wb)).status_code,400)
        wb.create_sheet('学生自评')
        self.assertIn('学生自评',send(q,1,freeze(wb)).json()['detail'])
    def test_offline_pack(self):
        q=self.q
        self.assertEqual(q.teacher.get('/api/admin/course-templates').status_code,403)
        self.assertEqual(q.teacher.get('/api/admin/meeting').status_code,403)
        with ZipFile(BytesIO(q.admin.get('/api/admin/course-templates').content)) as z:
            files=[x for x in z.namelist()if x.endswith('.xlsx')]
            self.assertEqual(len(files),64)
            w=openpyxl.load_workbook(BytesIO(z.read(next(n for n in files if '27D53141' in n))))
        self.assertEqual(len(w.worksheets),2)
        b=w.worksheets[1]
        self.assertEqual(send(q,2,freeze(w)).status_code,400)
        w.active['B3']='体育教育 1 班'
        enter(w.active,[100,80,70,90])
        self.assertEqual(len(ok(send(q,2,freeze(w)))['classes']),1)
        enter(b,[78,85,72,86])
        self.assertEqual(send(q,2,freeze(w)).status_code,400)
        w.active['B3']='体育教育 1 班';b.title='体育教育 2 班'
        enter(w.active,[100,80,70,90]);enter(b,[78,85,72,86])
        orig=freeze(w)
        b['B3']='体育教育 1 班'
        self.assertIn('不同班级',send(q,2,freeze(w)).json()['detail'])
        b.title='班级 2'
        self.assertIn('重复',send(q,2,freeze(w)).json()['detail'])
        p=ok(send(q,2,orig));self.assertEqual(p['classes'][0]['total'],84.5)
        ok(send(q,2,orig,p['stamp']))
        self.assertEqual(send(q,2,orig).status_code,400)
    def test_protected_tabs_and_detailed_mode(self):
        k='27D84840';a,b=[self.add(k,'甲'*33+suffix)for suffix in ['/01',':02']]
        wb=self.download([a,b],True)
        self.assertNotEqual(wb.sheetnames[0],wb.sheetnames[1])
        for i,s in enumerate(wb):enter(s,[100,50,90,70,90],sid=str(101+i))
        original=freeze(wb)
        res=ok(send(self.q,a,original));self.assertEqual(res['classes'][0]['total'],85)
        ok(send(self.q,a,original,res['stamp']))
        self.assertEqual(self.download([b]).active['G7'].value,90)
        self.assertEqual(self.check(a)['data']['rows'][0]['subscores'],[100,50,90,70,90])
        wb=self.download([a,b])
        wb.worksheets[1].sheet_state='hidden'
        self.assertIn('隐藏',send(self.q,a,freeze(wb)).json()['detail'])
    def test_different_rules_by_class(self):
        q=self.q;code='27D6406a'
        a=self.add(code,'甲班')
        rev=ok(q.admin.post('/api/admin/rules/'+code,json=dict(approved=True,revision=0,reference='隔离环境模拟',mode='independent')))['rev']
        b=self.add(code,'乙班',revision=rev)
        w=self.download([a,b])
        enter(w.worksheets[0],[70,60,50,40])
        enter(w.worksheets[1],[70,60,50,40,10,20,30,40,50])
        response=ok(send(q,a,freeze(w)))['classes']
        self.assertEqual(response[0]['total'],response[1]['total'])
        self.assertEqual(response[1]['goals'],[.1,.2,.3,.4,.5])
        self.assertNotEqual(response[0]['goals'],response[1]['goals'])

