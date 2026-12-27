"""五级量表在临时库内验证，保留旧版百分制、评教和报告锁定测试。"""
from io import BytesIO
import json
from unittest import TestCase
from fastapi.testclient import TestClient
import openpyxl
import database as db
import likert
from server import app
from test_feedback import IndependentEvaluation as _Fixture
from test_reports import ok
from scoring import CAT

class Likert(TestCase):
    setUp=_Fixture.setUp
    new=_Fixture.new
    def test_exact_options_and_nonresponse(self):
        base,key,second=self.new(task_id=2,count=6)
        display=ok(self.student.post('/api/student/check',json=key))
        self.assertEqual(display['scale'],likert.SCALE)
        self.assertEqual([q['label'] for q in display['questions']],['L1','L2','L3','L4'])
        self.assertEqual([opt['weight'] for opt in display['options']],[1,.8,.6,.4,.2])
        for payload in [{'scores':[100,80,60,40]},{'choices':['A','B','C']},{'choices':'ABCD'},
                        {'choices':['a','B','C','D']},{'choices':['A','B','C','F']},{'choices':[1,2,3,4]},
                        {'choices':['A','B','C','D'],'scores':[1,2,3,4]}]:
            self.assertGreaterEqual(self.student.post('/api/student/answer',json={**key,**payload}).status_code,400)
        self.assertEqual(ok(self.a.get(base))['received'],0)
        with db.connect() as c:
            sid=int(base.split('/')[-1])
            codes=[row[0] for row in c.execute('SELECT code FROM survey_passes WHERE survey=?',(sid,))]
        for code,choices in zip(codes,['AAAE','AABE','ABCE','BCDE','CDEE']):
            ok(self.student.post('/api/student/answer',json={**key,'code':code,'choices':list(choices)}))
        self.assertEqual(self.student.post('/api/student/answer',json={**key,'choices':list('AAAA')}).status_code,400)
        self.assertFalse({'counts','values','means','shares','overall'} & set(ok(self.a.get(base))))
        self.assertIsNone(ok(self.t.get('/api/tasks/2'))['report']['publication'])
        result=ok(self.a.post(base+'/close',json={}))
        self.assertEqual(result['counts'][0],[3,1,1,0,0])
        self.assertEqual(result['shares'][2],[.2]*5)
        self.assertEqual(result['values'],[.88,.76,.60,.20])
        self.assertEqual(result['overall'],.61)
        self.assertEqual(result['weighted'],.626)
        self.assertIsNone(ok(self.t.get('/api/tasks/2'))['report']['publication'])
        ok(self.a.post(base+'/publish',json={}))
        pub=ok(self.t.get('/api/tasks/2'))['report']['publication']
        self.assertNotIn('counts',pub)
        self.assertNotIn('shares',pub)
        self.assertEqual(pub['values'],result['values'])
        self.assertIsNone(ok(self.t.get('/api/tasks/4'))['report']['publication'])
        raw=self.t.get('/api/tasks/2/file/sample').content
        t=ok(self.t.post('/api/tasks/2/upload',data={'version':0},files={'file':('a.xlsx',raw)}))
        self.assertEqual(t['data']['avg']['overall'],.8115)
        self.assertEqual([g['self_score'] for g in t['report']['automatic']['goals']],result['values'])
        self.assertEqual(self.a.get(base+'/file/pdf').content[:4],b'%PDF')
        wb=openpyxl.load_workbook(BytesIO(self.a.get(base+'/file/excel').content),data_only=True)
        self.assertEqual([wb.active[addr].value for addr in ['D7','D8','I7','I9','I11','I13','I15']],[3,.6,.88,.76,.6,.2,.61])
        wb.close()
        with db.connect() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM survey_passes WHERE survey=?',(sid,)).fetchone()[0],0)
            self.assertEqual(json.loads(c.execute('SELECT sums FROM surveys WHERE id=?',(sid,)).fetchone()[0]),result['counts'])
    def test_round_and_empty(self):
        self.assertEqual(likert.value([1,1,1,1,1]),.6)
        self.assertEqual(likert.value([2,1,0,0,0]),.9333)
        self.assertEqual(likert.value([0,0,0,0,4]),.2)
        self.assertEqual(likert.value([4,0,0,0,0]),1)
        self.assertIsNone(likert.value([0]*5))
        base,_,_=self.new()
        s=ok(self.a.post(base+'/close',json={}))
        self.assertEqual(s['values'],[None]*3)
        self.assertIsNone(s['overall'])
        self.assertEqual(self.a.post(base+'/publish',json={}).status_code,400)
        self.assertEqual(self.a.get(base+'/file/pdf').content[:4],b'%PDF')
        wb=openpyxl.load_workbook(BytesIO(self.a.get(base+'/file/excel').content),data_only=True)
        self.assertEqual(wb.active['I7'].value,'无数据')
        wb.close()
    def test_all_goals_and_survey_only(self):
        for key,r in CAT.items():
            questions=likert.questions(r)
            self.assertEqual(len(questions),len(r['goals']))
            self.assertEqual([q['detail'] for q in questions],r['texts'])
            self.assertTrue(all(q['topic'] and q['title'].startswith('我') for q in questions))
        r=next(c for c in CAT.values() if not c['available'])
        payload=dict(term='测试',class_name='自评班',code=r['code'],teacher=1,survey_only=True)
        self.assertEqual(self.t.post('/api/admin/tasks',json=payload).status_code,403)
        self.assertEqual(self.a.post('/api/admin/tasks',json={**payload,'code':'27D53141'}).status_code,400)
        tid=ok(self.a.post('/api/admin/tasks',json=payload))['id']
        url=f'/api/tasks/{tid}'
        task=ok(self.t.get(url))
        self.assertEqual(task['state'],'survey')
        self.assertFalse(task['shared_roles'])
        self.assertEqual(self.t.get(url+'/file/template').status_code,400)
        self.assertEqual(self.o.get(url).status_code,404)
        self.assertEqual(self.t.post(url+'/upload',data={'version':0},files={'file':('x.xlsx',b'x')}).status_code,409)
        base,key,_=self.new(task_id=tid)
        ok(self.student.post('/api/student/answer',json={**key,'choices':['B']*len(r['goals'])}))
        ok(self.a.post(base+'/close',json={}))
        ok(self.a.post(base+'/publish',json={}))
        self.assertEqual(ok(self.t.get(url))['report']['publication']['values'],[.8]*len(r['goals']))
        self.assertEqual(self.t.post(url+'/analysis',json={'version':0,'rev':0,'answers':['a']*3}).status_code,409)
    def test_demo_preview_is_read_only(self):
        from unittest.mock import patch
        preview=ok(self.student.get('/api/student/preview?code=27D53141'))
        self.assertEqual(len(preview['questions']),4)
        self.assertFalse({'ref','ticket','url','class_name','teacher_name'} & set(preview))
        with patch.object(db,'DEMO',False):
            self.assertEqual(self.student.get('/api/student/preview').status_code,404)
        with db.connect() as c:self.assertEqual(c.execute('SELECT COUNT(*) FROM surveys').fetchone()[0],0)
del _Fixture

