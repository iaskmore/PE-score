"""仅在临时库登记虚拟规则。测试结束后销毁，不作为学院核定依据。"""
from io import BytesIO
from unittest import TestCase
import openpyxl
import test_reports as workflow
from registry import CAT,build,OPTIONS
from scoring import compute
from likert import questions

ok=workflow.ok

def one(r,values):
    return compute([dict(sid='01',name='测试',values=values)],r)['avg']

class TestSource(TestCase):
    def test_all_64(self):
        rules=[build(b) for b in CAT.values()]
        audit=[b for b in rules if b.get('audit')]
        self.assertEqual(len(rules),64)
        self.assertEqual(len(audit),15)
        self.assertEqual(sum(r.get('pending',False) for r in rules),14)
        self.assertEqual(sum(not r.get('no_total') for r in rules),62)
        self.assertEqual(sum(len(questions(r)) for r in rules),280)
        self.assertEqual(sum(sum(row is not None for row in r['mat']) for r in rules),234)
        for r in rules:
            avg=one(r,[79]*len(r['fields']))
            self.assertEqual(avg['total'],None if r.get('no_total') else 79)
            self.assertEqual(avg['overall'],None if r.get('pending') else .79)
            if 'audit' in r:
                self.assertEqual(r['audit']['ready'],[i+1 for i,v in enumerate(avg['goals']) if v is not None])

    def test_disputed_columns(self):
        b=CAT['27D5486b']
        avg=one(build(b),[85,20,75,90])
        self.assertEqual(avg['total'],73.5)
        self.assertEqual([i for i,g in enumerate(avg['goals']) if g is None],[1,2])
        def calc(mode):return one(build(b,dict(mode=mode,reference='模拟记录')),[85,20,75,90])
        a,c=map(calc,['names','points'])
        self.assertEqual(a['total'],c['total'])
        self.assertEqual(a['goals'][0],c['goals'][0])
        self.assertNotEqual(a['goals'][1],c['goals'][1])
        self.assertEqual(a['goals'][3],c['goals'][3])
        self.assertEqual(sum(CAT['27D6404d']['mat'][4]),110)
        self.assertIsNone(build(CAT['27D6404d'])['mat'][4])

    def test_four_stations_and_unit_denominators(self):
        b=CAT['27D55040'];r=build(b)
        with self.assertRaises(ValueError):one(r,[100,100,100,69,100,100,100,100])
        values=[80,70,60,70,80,90,100,90]
        avg=one(r,values)
        self.assertEqual(avg['total'],82)
        self.assertEqual(avg['goals'],[None]*5)
        a=one(build(b,dict(mode='rates',reference='模拟记录')),values)
        self.assertEqual(a['goals'][0],(80+70*5+60*3+85*6+90*10)/2500)
        self.assertAlmostEqual(a['overall'],avg['total']/100)

    def test_no_inferred_grade(self):
        b=CAT['27DE164b']
        avg=one(build(b),[80,90,65,95])
        self.assertIsNone(avg['total'])
        self.assertEqual(avg['goals'],[.8,.9,.83])
        self.assertEqual(avg['overall'],.842)
        recorded=one(build(b,dict(mode='record',reference='模拟记录')),[80,90,65,95,61])
        self.assertEqual(recorded['total'],61)
        self.assertEqual(recorded['overall'],avg['overall'])

    def test_all_resolution_modes(self):
        for b in CAT.values():
            if 'audit' not in b:continue
            kind=b['audit']['kind']
            for mode in OPTIONS[kind]:
                rows=[]
                if mode=='rows':rows=[[25]*4]*(2 if kind=='basket' else 1)
                if kind=='basket_core':rows=[[10,90,0]]
                if mode=='map':rows=[[25]*4+[0]*(len(b['fields'])-4) for _ in b['audit']['targets']]
                r=build(b,dict(mode=mode,rows=rows,reference='仅用于测试',record=kind=='practice1'))
                self.assertFalse(r['pending'])
                self.assertEqual(one(r,[80]*len(r['fields']))['overall'],.8)
                self.assertEqual(questions(r),questions(build(b)))

class TestApproval(TestCase):
    def setUp(self):
        q=self.q=workflow.TestReports();self.addCleanup(q.doCleanups);q.setUp()
        self.ids={u['role']:u['id'] for u in ok(q.admin.get('/api/admin'))['users'] if u['role'] in ('teacher','office','dept')}

    def create(self,code):
        self.path='/api/admin/rules/'+code
        self.payload=dict(approved=True,reference='模拟核定记录',revision=0)
        q=self.q;self.code=code
        self.tid=ok(q.admin.post('/api/admin/tasks',json=dict(**self.ids,term='模拟学期',class_name='练习班',code=code,revision=0)))['id']
        q.url=f'/api/tasks/{self.tid}'
        self.change=f'/api/admin/tasks/{self.tid}/apply-rule'
        return q.upload()

    def test_blank_checklist_is_admin_only(self):
        url='/api/admin/confirmation-sheet'
        self.assertEqual(self.q.teacher.get(url).status_code,403)
        x=openpyxl.load_workbook(BytesIO(self.q.admin.get(url).content),data_only=True)
        self.assertEqual(x['61门课程库'].max_row,64)
        self.assertEqual(x['学院确认单'].max_row,17)
        self.assertTrue(all(not row[4].value for row in list(x['学院确认单'].rows)[3:]))
        self.assertEqual(x['266道自评题'].max_row,269)
        x.close()

    def test_pending_formula_and_guard(self):
        t=self.create('27D6404d');q=self.q
        path=workflow.close_survey(q.admin,self.tid,answers=[['A']*5,['C']*5])
        ok(q.admin.post(path,json=dict(student_percent=30)))
        t=ok(q.teacher.get(q.url));rep=t['report'];a=t['data']['avg']
        self.assertFalse(rep['ready'])
        self.assertIsNone(rep['automatic'])
        self.assertIsNone(rep['partial']['goals'][0])
        self.assertIsNone(rep['partial']['minimum'])
        self.assertAlmostEqual(rep['partial']['goals'][1],a['goals'][1]*.7+.24)
        self.assertEqual(q.sign(q.teacher,'submit',rep['token']).status_code,400)
        x=openpyxl.load_workbook(BytesIO(q.teacher.get(q.url+'/file/excel').content),data_only=True)
        self.assertEqual(x['班级汇总']['C5'].value,'待核')
        self.assertIsNone(x['规则核对']['D3'].value)
        self.assertAlmostEqual(x['规则核对']['D4'].value,rep['partial']['goals'][1])
        x.close()
        data=dict(**self.payload,mode='rows',rows=[[80,0,10,10],[10,60,0,30]])
        for override in [dict(approved=False),dict(mode='rates'),dict(reference=''),dict(rows=CAT[self.code]['mat'][::4]),
                         dict(rows=[[True,99,0,0],[100,0,0,0]]),dict(rows=[[25]*4])]:
            self.assertIn(q.admin.post(self.path,json={**data,**override}).status_code,(400,422))
        self.assertEqual(q.teacher.post(self.path,json=data).status_code,403)
        d=ok(q.admin.post(self.path,json=data))
        self.assertEqual(q.admin.post(self.path,json=data).status_code,409)
        self.assertEqual(ok(q.teacher.get(q.url))['rule']['version'],t['rule']['version'])
        upd=dict(revision=d['rev'],version=1,old_rule=t['rule']['version'])
        self.assertEqual(q.teacher.post(self.change,json=upd).status_code,403)
        u=ok(q.admin.post(self.change,json=upd))
        self.assertEqual(u['data']['avg']['total'],a['total'])
        self.assertEqual(u['report']['publication'],rep['publication'])
        self.assertEqual(u['report']['automatic']['fusion']['student_percent'],30)
        self.assertEqual(q.admin.post(self.change,json=upd).status_code,409)
        rep=workflow.prepare(q.teacher,q.admin,self.tid)
        for cli,act in [(q.teacher,'submit'),(q.office,'approve'),(q.dept,'confirm')]:
            ok(q.sign(cli,act,rep['token'],u['version']))
        pdf=q.admin.get(q.url+'/file/pdf').content
        self.assertTrue(pdf.startswith(b'%PDF'))
        new=ok(q.admin.post(self.path,json={**self.payload,'mode':'base','revision':d['rev']}))
        self.assertEqual(q.admin.post(self.change,json=dict(revision=new['rev'],version=u['version'],old_rule=u['rule']['version'])).status_code,409)
        self.assertEqual(q.admin.get(q.url+'/file/pdf').content,pdf)

    def test_extra_fields_preserve_old_columns(self):
        t=self.create('27D6416a');q=self.q
        old=q.teacher.get(q.url+'/file/sample').content
        d=ok(q.admin.post(self.path,json=dict(**self.payload,mode='extra')))
        u=ok(q.admin.post(self.change,json=dict(revision=d['rev'],version=1,old_rule=t['rule']['version'])))
        self.assertTrue(u['carried'])
        self.assertEqual(u['state'],'empty')
        def send(raw):return q.teacher.post(q.url+'/upload',data={'version':u['version']},files={'file':('input.xlsx',raw)})
        self.assertEqual(send(old).status_code,400)
        raw=q.teacher.get(q.url+'/file/template').content
        self.assertEqual(send(raw).status_code,400)
        w=openpyxl.load_workbook(BytesIO(raw));s=w['成绩录入']
        for j,person in enumerate(t['data']['rows'],2):
            self.assertEqual([s.cell(j,i).value for i in range(3,9)],person['values'])
            for i in range(9,13):
                self.assertIsNone(s.cell(j,i).value)
                s.cell(j,i,75)
        buf=BytesIO();w.save(buf);w.close()
        updated=ok(send(buf.getvalue()))
        self.assertEqual(updated['data']['avg']['total'],t['data']['avg']['total'])
        self.assertEqual(updated['data']['avg']['overall'],.75)

