"""使用独立临时库，绝不修改本机试用库与正式库。运行 python3 -m unittest discover -s tests -v"""
from contextlib import ExitStack
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from concurrent.futures import ThreadPoolExecutor
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile
import openpyxl
from fastapi.testclient import TestClient

import database as db
from scoring import CAT,compute,signature
from server import app
from test_reports import token,prepare
import exports

TEST=[[[.1,.2],[.2,.3],[.4,.6],[.5,.3],[.6,.44],[.66,.4],[.76,.5],[.8,.37],[.9,.55]]]
def vfile(raw,patches):
    w=openpyxl.load_workbook(BytesIO(raw))
    for addr,val in patches.items():w['成绩录入'][addr]=val
    f=BytesIO();w.save(f);w.close()
    return f.getvalue()
class TestCourse(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stack=ExitStack()
        # 保留旧库按班签批的回归用例。课程级主流程在 test_whole 中使用实际建班逻辑。
        cls.stack.enter_context(patch("course_runs.enroll",return_value=None))
        cls.addClassCleanup(cls.stack.close)
        root=Path(cls.stack.enter_context(TemporaryDirectory()))
        cls.stack.enter_context(patch.multiple(db,ROOT=root,DB=root/'qa.db',PASSFILE=root/'accounts',DEMO=True))
        db.init_db()
        credentials={s.split('\t')[1]:s.split('\t')[2] for s in db.PASSFILE.read_text().splitlines()[4:8]}
        def signin(name,password):
            client=TestClient(app)
            client.headers['X-Course-App']='1'
            assert client.post('/api/login',json=dict(username=name,password=password)).status_code==200
            client.headers['X-Session']=client.get('/api/me').json()['session']
            cls.stack.callback(client.close)
            return client
        cls.login=staticmethod(signin)
        cls.t,cls.o,cls.d,cls.a=[signin(k,credentials[k]) for k in ['teacher','office','dept','admin']]

    def upload(self,i,raw,ver=0,cli=None):
        return (cli or self.t).post(f'/api/tasks/{i}/upload',data={'version':ver},files={'file':('x.xlsx',raw)})
    def act(self,c,i,action,ver=1,sig=TEST,note=''):
        return c.post(f'/api/tasks/{i}/action',json=dict(action=action,report_token=token(c,i),signature=sig,version=ver,note=note))
    def file(self,i,kind='sample',c=None):
        return (c or self.t).get(f'/api/tasks/{i}/file/{kind}')
    def state(self,i):
        return self.t.get(f'/api/tasks/{i}').json()['state']
    def test_01_scores_and_gate(self):
        expected=[(84,.803,[.77,.81,.83],[45,32,7]),(80.75,.8115,[.835,.795,.825,.81],[13.5,16,21.25,30])]
        for i,(avg,val,goals,parts) in enumerate(expected,1):
            raw=self.file(i).content
            r=self.upload(i,raw);self.assertEqual(r.status_code,200,r.text[:120])
            a=r.json()['data']['avg']
            self.assertEqual((a['total'],a['overall'],a['goals'],a['parts']),(avg,val,goals,parts))
            self.assertEqual(self.upload(i,raw).status_code,409)
            self.assertEqual(self.file(i,'pdf').status_code,400)
            self.assertEqual(self.act(self.a,i,'submit').status_code,403)
            self.assertEqual(self.act(self.d,i,'confirm').status_code,404)
            self.assertEqual(self.act(self.t,i,'confirm').status_code,403)
            prepare(self.t,self.a,i)
            for c,op,state,nxt in [(self.t,'submit','draft','office'),(self.o,'approve','office','dept'),(self.d,'confirm','dept','archived')]:
                self.assertTrue(i in [x['id'] for x in c.get('/api/tasks').json()])
                for bad in [None,[],[[[.5,.5]]],[[[.5,.5]]*10]]:
                    self.assertEqual(self.act(c,i,op,sig=bad).status_code,400)
                    self.assertEqual(self.state(i),state)
                if op=='confirm':
                    with patch.object(exports,'FONT',None):self.assertEqual(self.act(c,i,op).status_code,400)
                    self.assertEqual(self.state(i),'dept')
                self.assertEqual(self.act(c,i,op).json()['state'],nxt)
                self.assertEqual(self.act(c,i,op).status_code,409)
            self.assertEqual(self.upload(i,raw,1).status_code,409)
            self.assertEqual(self.state(i),'archived')
            pdf=self.file(i,'pdf').content
            self.assertTrue(pdf.startswith(b'%PDF-'))
            db.init_db()
            self.assertEqual(pdf,self.file(i,'pdf',self.a).content)
            data=self.t.get(f'/api/tasks/{i}').json()
            self.assertEqual(len(data['events']),4)
            w=openpyxl.load_workbook(BytesIO(self.file(i,'excel').content),data_only=True)
            self.assertEqual([w['班级汇总'][a].value for a in ('B5','C5')],[avg,val])
        self.assertEqual(self.t.post('/api/admin/batch',json={'ids':[1,2]}).status_code,403)
        self.assertEqual(self.a.post('/api/admin/batch',json={'ids':[1,3]}).status_code,400)
        z=self.a.post('/api/admin/batch',json={'ids':[1,2]})
        with ZipFile(BytesIO(z.content)) as f:
            self.assertEqual([f.read(n) for n in f.namelist()],[self.file(i,'pdf').content for i in (1,2)])
    def test_02_input_validation(self):
        raw=self.file(5).content
        for j in [1,2,6]:
            self.assertEqual(self.upload(5,self.file(j).content).status_code,400)
        for fields in [{'B2':'错名'},{'A3':'20260001'},{'C2':101},{'D2':-0.5},{'E2':None},{'C2':'=1+1'},{'A1':'编号'},{'C2':True},{'F2':'多余数据'}]:
            self.assertEqual(self.upload(5,vfile(raw,fields)).status_code,400,fields)
        self.assertEqual(self.upload(5,b'not a sheet').status_code,400)
        self.assertEqual(self.state(5),'empty')
        x=self.upload(5,vfile(raw,{'C2':0,'D2':99.25,'E2':100})).json()
        self.assertEqual(x['data']['rows'][0]['total'],49.7)
    def test_03_return_and_version(self):
        i=3;raw=self.file(i).content
        self.assertEqual(self.upload(i,raw,cli=self.o).status_code,403)
        self.assertEqual(self.upload(i,raw).status_code,200)
        for rev in (1,2):
            prepare(self.t,self.a,i)
            self.assertEqual(self.act(self.t,i,'submit',rev).status_code,200)
            if rev==2:self.assertEqual(self.act(self.o,i,'approve',rev).status_code,200)
            who=self.o if rev==1 else self.d
            self.assertEqual(self.act(who,i,'return',rev,note='').status_code,400)
            self.assertEqual(self.act(who,i,'return',rev,sig=None,note='错漏').status_code,400)
            self.assertEqual(self.act(who,i,'return',rev,note='核查分数').status_code,200)
            self.assertEqual(self.state(i),'returned')
            self.assertEqual(self.act(self.t,i,'submit',rev).status_code,409)
            self.assertEqual(self.upload(i,raw,rev).status_code,200)
            self.assertEqual(self.act(self.t,i,'submit',rev).status_code,409)
        self.assertEqual(self.act(self.t,i,'submit',3,sig=[]).status_code,400)
        self.assertEqual(self.state(i),'draft')
    def test_04_accounts_roles(self):
        self.assertEqual(self.o.get('/api/admin').status_code,403)
        self.assertEqual(TestClient(app).get('/api/tasks').status_code,401)
        self.assertEqual(self.a.get('/var/demo.sqlite3').status_code,404)
        self.assertEqual(self.a.get('/试用账号.txt').status_code,404)
        payload=dict(role='teacher',username='new.user',name='测试人员',password='sample_password_only')
        new_id=self.a.post('/api/admin/users',json=payload).json()['id']
        client=self.login(payload['username'],payload['password'])
        self.assertEqual(client.get('/api/tasks').json(),[])
        self.assertEqual(client.get('/api/tasks/1').status_code,404)
        with patch.object(db,'DEMO',False):
            self.assertEqual(client.post('/api/try',json=dict(role='admin')).status_code,403)
        record=dict(teacher=new_id,office=2,dept=3,code=db.DEMO_CODES[0],term='示例学期',class_name='新班',roster='0001 甲\n0002 乙')
        self.assertEqual(self.a.post('/api/admin/tasks',json={**record,'dept':2}).status_code,400)
        tid=self.a.post('/api/admin/tasks',json=record).json()['id']
        self.assertEqual(self.t.get(f'/api/tasks/{tid}').status_code,404)
        raw=self.file(tid,'template',client).content
        sheet=vfile(raw,{'C2':90,'D2':80,'E2':70,'C3':80,'D3':100,'E3':60})
        resp=self.upload(tid,sheet,cli=client)
        self.assertEqual(resp.status_code,200,resp.text[:90])
        self.assertEqual(resp.json()['data']['rows'][0]['sid'],'0001')
        self.assertEqual(client.post('/api/password',json=dict(old=payload['password'],password='new_test_pass_123')).status_code,200)
        self.assertEqual(client.get('/api/me').status_code,401)
    def test_05_concurrent(self):
        raw=self.file(4).content
        self.assertEqual(self.upload(4,raw).status_code,200)
        prepare(self.t,self.a,4)
        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses=list(pool.map(lambda _:self.act(self.t,4,'submit').status_code,range(2)))
        self.assertEqual(sorted(statuses),[200,409])
    def test_06_weights(self):
        for r in CAT.values():
            if not r['available']:continue
            for v in [0,100]:
                result=compute([dict(sid='01',name='模拟学生',values=[v]*len(r['fields']))],r)
                self.assertEqual(result['avg']['total'],v)
                self.assertEqual(result['avg']['overall'],v/100)
        with self.assertRaises(ValueError):signature([[[0,0],[float('nan'),1]]])
