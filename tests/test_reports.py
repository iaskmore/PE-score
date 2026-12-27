"""课程目标分析报告的访问、发布、存稿、锁定和归档。只使用临时库。"""
from contextlib import ExitStack
from io import BytesIO
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile
import openpyxl
from fastapi.testclient import TestClient
from server import app
import database as db
import report_pdf

INK=[[[.1,.25],[.21,.42],[.33,.64],[.46,.31],[.51,.49],[.64,.41],[.74,.54],[.81,.33],[.9,.59]]]
NOTES=['模拟教学中的口令有时不够清晰。','首次开课，暂无上次记录。','下次模拟教学后复核课堂录像。']

def ok(response):
    assert response.status_code==200,response.text[:150]
    return response.json()

def token(c,i):
    return (c.get(f'/api/tasks/{i}').json().get('report') or {}).get('token','')

def close_survey(admin,tid,kind='goals',answers=None):
    data={'task_id':tid,'kind':kind,'count':2}
    if kind=='teaching':data.update(questions=['教学评价'])
    sid=ok(admin.post('/api/admin/surveys',json=data))['id']
    with db.connect() as c:
        codes=[r[0] for r in c.execute('SELECT code FROM survey_passes WHERE survey=?',(sid,))]
    anon=TestClient(app,headers={'X-Course-App':'1'})
    for code,scores in zip(codes,answers or []):
        info=ok(anon.post('/api/student/check',json={'code':code}))
        ok(anon.post('/api/student/answer',json={'code':code,'ref':info['ref'],('scores' if kind=='teaching' else 'choices'):scores}))
    anon.close()
    ok(admin.post(f'/api/admin/surveys/{sid}/close',json={}))
    return f'/api/admin/surveys/{sid}/publish'

def prepare(teacher,admin,tid):
    url=f'/api/tasks/{tid}'
    t=ok(teacher.get(url))
    if not t['report']['publication']:
        path=close_survey(admin,tid,answers=[['B']*len(t['rule']['goals'])])
        ok(admin.post(path,json={}))
    return ok(teacher.post(url+'/analysis',json={'version':t['version'],'rev':t['report']['rev'],'answers':NOTES}))

class TestReports(TestCase):
    def setUp(self):
        stack=ExitStack()
        # 保留旧库按班签批的回归用例。课程级主流程在 test_whole 中使用实际建班逻辑。
        stack.enter_context(patch("course_runs.enroll",return_value=None));self.addCleanup(stack.close)
        root=Path(stack.enter_context(TemporaryDirectory()))
        stack.enter_context(patch.multiple(db,ROOT=root,DB=root/'trial.db',PASSFILE=root/'users',DEMO=True,WIFI=False))
        db.init_db()
        for row in db.PASSFILE.read_text().splitlines()[4:8]:
            _,role,pw=row.split('\t')
            c=TestClient(app,headers={'X-Course-App':'1'});self.addCleanup(c.close)
            ok(c.post('/api/login',json={'username':role,'password':pw}))
            c.headers['X-Session']=ok(c.get('/api/me'))['session']
            setattr(self,role,c)
        self.url='/api/tasks/1'
    def upload(self):
        x=self.teacher.get(self.url+'/file/sample')
        return ok(self.teacher.post(self.url+'/upload',data={'version':0},files={'file':('a.xlsx',x.content)}))
    def sign(self,c,action,tok=None,ver=1):
        return c.post(self.url+'/action',json=dict(version=ver,action=action,note='复核',signature=INK,
                      report_token=tok if tok!=None else token(c,1)))
    def test_mix_reweight_and_freeze(self):
        before=self.upload()['data']
        path=close_survey(self.admin,1,answers=[list('ABC'),list('BCD')])
        pub=ok(self.admin.post(path,json={}))
        resp=prepare(self.teacher,self.admin,1)
        mix=resp['automatic']['fusion']
        self.assertEqual((mix['assessment_percent'],mix['student_percent']),(80,20))
        self.assertEqual(mix['student'],[.9,.7,.5])
        self.assertEqual(mix['goals'],[.796,.788,.764])
        self.assertEqual(mix['lowest'],'L3')
        self.assertAlmostEqual(mix['overall'],.803*.8+.7*.2)
        body=dict(current_id=pub['id'],current_sid=pub['sid'],student_percent=30)
        for pct in [0,100,-5,110,10.001,True,'25',None]:
            self.assertGreaterEqual(self.admin.post(path,json={**body,'student_percent':pct}).status_code,400)
        self.assertEqual(self.teacher.post(path,json=body).status_code,403)
        repub=ok(self.admin.post(path,json=body))
        self.assertNotEqual(repub['id'],pub['id'])
        self.assertEqual(self.admin.post(path,json={**body,'student_percent':22}).status_code,409)
        self.assertEqual(self.sign(self.teacher,'submit',resp['token']).status_code,409)
        t=ok(self.teacher.get(self.url))
        self.assertEqual(t['data'],before)
        m=t['report']['automatic']['fusion']
        self.assertEqual(m['goals'],[.809,.777,.731])
        self.assertEqual(m['overall'],.7721)
        self.assertEqual(ok(self.teacher.get('/api/tasks'))[0]['certification'],.7721)
        ok(self.sign(self.teacher,'submit'))
        body.update(current_id=repub['id'],student_percent=40)
        self.assertEqual(self.admin.post(path,json=body).status_code,400)
        ok(self.sign(self.office,'approve'))
        ok(self.sign(self.dept,'confirm'))
        self.assertEqual(self.admin.post(path,json=body).status_code,400)
        self.assertEqual(ok(self.admin.get(self.url))['report']['automatic']['fusion'],m)
        data=self.admin.get(self.url+'/file/excel').content
        w=openpyxl.load_workbook(BytesIO(data),data_only=True)
        self.assertEqual([w['班级汇总'][cell].value for cell in ['B3','D3','B5','C5','E6']],[.7721,.731,84,.803,.77])
        self.assertEqual([w['认证综合达成度'][cell].value for cell in ['F5','F6','F7','F8']],[.809,.777,.731,.7721])
        w.close()
        w=openpyxl.load_workbook(BytesIO(data),data_only=False)
        self.assertEqual(w['认证综合达成度']['F7'].value,'=B7*D7+C7*E7')
        w.close()

    def test_mix_full_precision_and_ties(self):
        from reports import combine
        from scoring import display4
        self.assertEqual(display4(.79605),'0.7961')
        p=dict(units=[14,14],student_percent=20.25,assessment_percent=79.75,received=3)
        mix=combine([.826,.826],[40,60],p)
        self.assertAlmostEqual(mix['overall'],.826*.7975+14/15*.2025,places=11)
        self.assertEqual(mix['lowest'],'L1、L2')
        self.assertIsNone(combine([.8],[100],dict(means=[90])))
        self.assertEqual(combine([.8],[100],dict(means=[90],student_percent=20,assessment_percent=80))['overall'],.82)


    def test_publication_boundaries_and_stale_tabs(self):
        self.upload()
        self.assertEqual(self.sign(self.teacher,'submit').status_code,400)
        for path in [close_survey(self.admin,1),close_survey(self.admin,1,'teaching',[[88]])]:
            self.assertEqual(self.admin.post(path,json={}).status_code,400)
        path=close_survey(self.admin,1,answers=[['A','A','D'],['B','C','D']])
        self.assertEqual(self.teacher.post(path,json={}).status_code,403)
        self.assertIsNone(ok(self.teacher.get(self.url))['report']['publication'])
        ok(self.admin.post(path,json={}))
        t=ok(self.teacher.get(self.url));r=t['report']
        self.assertEqual(r['publication']['means'],[90,80,40])
        self.assertNotIn('sums',r['publication'])
        self.assertIsNone(ok(self.teacher.get('/api/tasks/3'))['report']['publication'])
        self.assertEqual(r['automatic']['goals'][0]['self_score'],.90)
        body=dict(version=1,rev=0,answers=['练习','',''])
        self.assertEqual(self.admin.post(self.url+'/analysis',json=body).status_code,403)
        ok(self.teacher.post(self.url+'/analysis',json=body))
        self.assertEqual(self.teacher.post(self.url+'/analysis',json=body).status_code,409)
        self.assertEqual(self.sign(self.teacher,'submit').status_code,400)
        r=prepare(self.teacher,self.admin,1)
        path2=close_survey(self.admin,1,answers=[['B','C','E']])
        self.assertEqual(self.admin.post(path2,json={}).status_code,409)
        ok(self.admin.post(path2,json={'current_sid':r['publication']['sid']}))
        self.assertEqual(self.sign(self.teacher,'submit',r['token']).status_code,409)
        ok(self.sign(self.teacher,'submit'))
        self.assertEqual(self.admin.post(path,json={}).status_code,400)
        self.assertEqual(self.teacher.post(self.url+'/analysis',json=body).status_code,409)
        self.assertTrue(ok(self.office.get(self.url))['report']['frozen'])
        ok(self.sign(self.office,'return'))
        new=ok(self.teacher.post(self.url+'/revise',json={'version':1}))
        self.assertEqual((new['version'],new['report']['answers']),(2,NOTES))
        self.assertFalse(new['report']['frozen'])
        ok(self.sign(self.teacher,'submit',ver=2))
        ok(self.sign(self.office,'approve',ver=2))
        with patch.object(report_pdf,'render',side_effect=ValueError('模拟报告生成异常')):
            self.assertEqual(self.sign(self.dept,'confirm',ver=2).status_code,400)
        self.assertEqual(ok(self.dept.get(self.url))['state'],'dept')
        ok(self.sign(self.dept,'confirm',ver=2))
        files=[self.teacher.get(self.url+'/file/'+k).content for k in ('pdf','grades')]
        self.assertNotEqual(*files)
        z=ZipFile(BytesIO(self.admin.post('/api/admin/batch',json={'ids':[1],'include_grades':True}).content))
        self.assertEqual([z.read(f) for f in z.namelist()],files)
        self.assertEqual(self.admin.post(path,json={}).status_code,400)
        with db.connect(True) as c:
            c.execute('DELETE FROM report_edits WHERE task=1')
        self.assertEqual(self.teacher.get(self.url+'/file/pdf').content,files[1])
        self.assertIsNone(ok(self.admin.get(self.url))['report'])
    def test_publication_first_and_long_text(self):
        path=close_survey(self.admin,1,answers=[['E','A','D']])
        ok(self.admin.post(path,json={}))
        t=self.upload()
        self.assertEqual(t['report']['automatic']['goals'][0]['self_score'],.2)
        texts=['<演示>&“练习”'*44,'=1+2','分行\n试填']
        ok(self.teacher.post(self.url+'/analysis',json=dict(version=1,rev=0,answers=texts)))
        for c,k in [(self.teacher,'submit'),(self.office,'approve'),(self.dept,'confirm')]:ok(self.sign(c,k))
        raw=self.admin.get(self.url+'/file/excel').content
        w=openpyxl.load_workbook(BytesIO(raw),read_only=True)
        self.assertEqual(w['分析报告']['B9'].data_type,'s')
        self.assertEqual(w['分析报告']['B9'].value,'=1+2')
        w.close()

