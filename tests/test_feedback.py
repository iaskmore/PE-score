"""Test the two independent workflows with fresh databases and distinct sessions."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from concurrent.futures import ThreadPoolExecutor
from unittest import TestCase
from unittest.mock import patch
import openpyxl
import json
from fastapi.testclient import TestClient

import database as db
from server import app
from scoring import CAT,compute,parse_excel
from exports import template

def edit(raw,func):
    w=openpyxl.load_workbook(BytesIO(raw));func(w)
    f=BytesIO();w.save(f);w.close()
    return f.getvalue()

class IndependentEvaluation(TestCase):
    def setUp(self):
        temp=TemporaryDirectory();self.addCleanup(temp.cleanup)
        root=Path(temp.name)
        m=patch.multiple(db,ROOT=root,DB=root/'qa.db',PASSFILE=root/'accounts',DEMO=True,WIFI=False)
        m.start();self.addCleanup(m.stop)
        db.init_db()
        def session(role=None):
            client=TestClient(app);self.addCleanup(client.close)
            client.headers['X-Course-App']='1'
            if role:
                self.assertEqual(client.post('/api/try',json={'role':role}).status_code,200)
                client.headers['X-Session']=client.get('/api/me').json()['session']
            return client
        self.t,self.o,self.d,self.a,self.student,self.second=[session(r) for r in ['teacher','office','dept','admin',None,None]]
        self.endpoint='/api/admin/surveys'
        self.launch={'task_id':1,'kind':'goals','count':2}
    def new(self,**kwargs):
        req={**self.launch,**kwargs}
        r=self.a.post(self.endpoint,json=req)
        self.assertEqual(r.status_code,200,r.text)
        base=self.endpoint+'/'+str(r.json()['id'])
        info=self.a.get(base).json()
        w=openpyxl.load_workbook(BytesIO(self.a.get(base+'/file/codes').content),data_only=True)
        self.assertEqual(w.active.max_row,4+req['count'])
        key=w.active['B5'].value
        self.assertEqual(w.active['C5'].value,info['url']+'.'+key)
        return base,{'code':key,'ref':info['url'].split('#')[1]},w.active['B6'].value
    def test_admin_only(self):
        path,key,_=self.new()
        self.assertEqual(self.a.post(self.endpoint,json=self.launch).status_code,400)
        for client in [self.t,self.o,self.d,self.student]:
            for url in [self.endpoint,path,path+'/file/qr',path+'/file/codes',path+'/file/pdf',path+'/file/excel']:
                self.assertIn(client.get(url).status_code,(401,403))
            self.assertIn(client.post(self.endpoint,json=self.launch).status_code,(401,403))
            self.assertIn(client.post(path+'/close',json={}).status_code,(401,403))
        for actor in [self.t,self.o,self.d,self.a]:
            self.assertEqual(actor.post('/api/student/check',json=key).status_code,403)
            self.assertEqual(actor.post('/api/student/answer',json={**key,'scores':[55,77,90]}).status_code,403)
        self.assertEqual(self.a.get(path).json()['received'],0)
        self.assertEqual(self.a.post(self.endpoint,json={**self.launch,'task_id':5,'count':7}).status_code,400)
    def test_legacy_percent_aggregates(self):
        path,key,key2=self.new()
        # 还原升级前未结束的百分制问卷，新问卷不允许由客户端切换量表。
        with db.connect(True) as sql:
            sid=int(path.split('/')[-1])
            info=json.loads(sql.execute('SELECT info FROM surveys WHERE id=?',(sid,)).fetchone()[0])
            del info['scale'],info['options']
            sql.execute('UPDATE surveys SET info=?,sums=? WHERE id=?',(json.dumps(info),'[0,0,0]',sid))
        pathb,other,_=self.new(task_id=2,kind='teaching',questions=['讲解清楚吗？','是否及时反馈？'])
        self.assertEqual(self.student.post('/api/student/check',json={**key,'ref':other['ref']}).status_code,400)
        data=self.student.post('/api/student/check',json=key).json()
        self.assertEqual(len(data['questions']),3)
        self.assertFalse(set(data)&{'owner','roster','data','scores','events','received','sums','means'})
        post=lambda x:self.student.post('/api/student/answer',json={**key,'scores':x})
        for invalid in [[43,67],[True,0,2],[0,0,101],[-1,10,2],['81',2,3],[5.001,88,99]]:
            self.assertGreaterEqual(post(invalid).status_code,400)
        self.assertEqual(post([82,78,0]).status_code,200)
        self.assertEqual(post([90,80,100]).status_code,400)
        self.assertEqual(self.student.post('/api/student/answer',json={**key,'code':key2,'scores':[92,90,100]}).status_code,200)
        visible=self.a.get(path).json()
        self.assertEqual(visible['received'],2)
        self.assertFalse({'means','sums','codes'}&set(visible))
        self.assertEqual(self.a.get(path+'/file/excel').status_code,400)
        db.init_db()
        result=self.a.post(path+'/close',json={}).json()
        self.assertEqual(result['means'],[87,84,50])
        self.assertEqual(self.a.post(path+'/close',json={}).status_code,400)
        self.assertEqual(self.a.get(path+'/file/codes').status_code,400)
        w=openpyxl.load_workbook(BytesIO(self.a.get(path+'/file/excel').content),data_only=True)
        self.assertEqual(w.active['E7'].value,87)
        self.assertTrue(self.a.get(path+'/file/pdf').content.startswith(b'%PDF'))
        self.assertEqual(self.a.post(pathb+'/close',json={}).json()['means'],[None,None])
        self.assertEqual(self.student.post('/api/student/answer',json={**other,'scores':[99,88]}).status_code,400)
        with db.connect() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM survey_passes').fetchone()[0],0)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM events').fetchone()[0],0)
        self.assertEqual(self.t.get('/api/tasks/1').json()['state'],'empty')
    def test_one_use_race_and_no_grade_change(self):
        raw=self.t.get('/api/tasks/1/file/sample').content
        self.assertEqual(self.t.post('/api/tasks/1/upload',files={'file':('a.xlsx',raw)},data={'version':0}).status_code,200)
        before=self.t.get('/api/tasks/1').json()
        path,key,_=self.new()
        with ThreadPoolExecutor(max_workers=2) as pool:
            codes=list(pool.map(lambda cl:cl.post('/api/student/answer',json={**key,'choices':['E','E','E']}).status_code,[self.student,self.second]))
        self.assertEqual(sorted(codes),[200,400])
        self.assertEqual(self.a.post(path+'/close',json={}).json()['means'],[20,20,20])
        self.assertEqual(before,self.t.get('/api/tasks/1').json())
    def test_teacher_upload_exclusion(self):
        raw=self.t.get('/api/tasks/1/file/sample').content
        w=openpyxl.load_workbook(BytesIO(raw))
        self.assertNotIn('学生自评',w.sheetnames)
        for name in ('学生自评','学生评教','评价说明','自定义'):
            modified=edit(raw,lambda wb:wb.create_sheet(name).append([20,30,40]))
            r=self.t.post('/api/tasks/1/upload',files={'file':('a.xlsx',modified)},data={'version':0})
            self.assertEqual(r.status_code,400,r.text[:150])
        annotated=edit(raw,lambda wb:setattr(wb['教学记录']['B2'],'value','教学反思测试'))
        data=self.t.post('/api/tasks/1/upload',files={'file':('a.xlsx',annotated)},data={'version':0}).json()['data']
        self.assertEqual(data['teaching']['教师反思'],'教学反思测试')
        self.assertNotIn('feedback',data)
        self.assertEqual((data['minimum'],data['avg']['overall']),(.77,.803))
        tie=compute([{'sid':'1','name':'测试','values':[90]*4}],CAT[db.DEMO_CODES[1]])
        self.assertEqual(tie['lowest'],'L1、L2、L3、L4')
