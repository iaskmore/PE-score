"""兼任身份授权、独立登录、流程顺序和归档回归测试。全部使用临时数据库。"""
from contextlib import ExitStack, closing
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import sqlite3
import time

import openpyxl
from fastapi.testclient import TestClient

import database as db
from server import app
from test_reports import token,prepare


def stroke(variant):
    return [[[.08+i*.07,.22+(i%3)*.12+variant*.03] for i in range(12)]]


class DualRole(TestCase):
    def setUp(self):
        stack=ExitStack()
        # 保留旧库按班签批的回归用例。课程级主流程在 test_whole 中使用实际建班逻辑。
        stack.enter_context(patch("course_runs.enroll",return_value=None))
        self.addCleanup(stack.close)
        root=Path(stack.enter_context(TemporaryDirectory()))
        stack.enter_context(patch.multiple(db,ROOT=root,DB=root/'trial.db',PASSFILE=root/'users',DEMO=True,WIFI=False))
        db.init_db()
        self.credentials={r.split('\t')[1]:r.split('\t')[2] for r in db.PASSFILE.read_text().splitlines()[4:8]}

    def login(self,username,password=None):
        c=TestClient(app)
        self.addCleanup(c.close)
        c.headers['X-Course-App']='1'
        result=c.post('/api/login',json={'username':username,'password':password or self.credentials[username]})
        self.assertEqual(result.status_code,200)
        c.headers['X-Session']=c.get('/api/me').json()['session']
        return c

    def switch(self,c,role):
        before=c.get('/api/me').json()
        res=c.post('/api/role',json={'role':role})
        self.assertEqual(res.status_code,200,res.text)
        # 同一浏览器的旧页面不能再办理业务。
        self.assertEqual(c.get('/api/tasks').status_code,401)
        self.assertEqual(c.post('/api/role',json={'role':role}).status_code,401)
        del c.headers['X-Session']
        after=c.get('/api/me').json()
        self.assertNotEqual(after['session'],before['session'])
        self.assertEqual(after['user']['id'],before['user']['id'])
        self.assertEqual(after['user']['role'],role)
        c.headers['X-Session']=after['session']

    def act(self,c,tid,action,ink,version=1):
        return c.post(f'/api/tasks/{tid}/action',json={
            'action':action,'report_token':token(c,tid),'signature':ink,'version':version,'note':'模拟'+action})

    def upload(self,c,tid,version=0):
        base=f'/api/tasks/{tid}'
        raw=c.get(base+'/file/sample')
        self.assertEqual(raw.status_code,200)
        r=c.post(base+'/upload',data={'version':version},files={'file':('test.xlsx',raw.content)})
        self.assertEqual(r.status_code,200,r.text[:120])
        prepare(c,self.login("admin"),tid)
        return r.json()

    def archive(self,c,tid,pair):
        t=c.get(f'/api/tasks/{tid}').json()
        self.assertEqual(t['state'],'archived')
        self.assertEqual(t['shared_roles'],pair)
        signed=[e for e in t['events'] if e['signature'] and e['version']==t['version']]
        self.assertEqual([e['role'] for e in signed],list(db.STEPS))
        self.assertEqual(len(signed),3)
        self.assertEqual(c.get(f'/api/tasks/{tid}/file/pdf').content[:4],b'%PDF')
        raw=c.get(f'/api/tasks/{tid}/file/excel').content
        w=openpyxl.load_workbook(BytesIO(raw),read_only=True)
        self.addCleanup(w.close)
        rows=list(w['签批记录'].values)
        self.assertEqual([row[1] for row in rows[-3:]],[db.ROLES[r] for r in db.STEPS])
        self.assertEqual([row[6] for row in rows[-3:] if row[6]],[db.ROLES[r] for r in reversed(pair)])
        with db.connect() as sql:
            events=list(sql.execute("SELECT user_id,role,signature FROM events WHERE task=? AND signature IS NOT NULL AND version=? ORDER BY id",(tid,t['version'])))
            both=[r for r in events if r['role'] in pair]
            self.assertEqual(both[0]['user_id'],both[1]['user_id'])
            self.assertNotEqual(both[0]['signature'],both[1]['signature'])

    def test_teacher_office(self):
        c,other,d=self.login('office'),self.login('office'),self.login('dept')
        self.assertEqual(c.get('/api/tasks/7').status_code,404)
        self.switch(c,'teacher')
        self.assertEqual(other.get('/api/me').json()['user']['role'],'office')
        self.assertEqual(c.get('/api/tasks/1').status_code,404)
        self.assertEqual(c.get('/api/admin/surveys').status_code,403)
        self.assertEqual(self.upload(c,7)['data']['avg']['total'],84)
        self.assertEqual(self.act(c,7,'submit',[]).status_code,400)
        self.assertEqual(self.act(c,7,'submit',stroke(0)).json()['state'],'office')
        self.assertEqual(self.act(c,7,'approve',stroke(1)).status_code,403)
        self.assertEqual(c.get('/api/me').json()['pending']['office'],1)
        self.switch(c,'office')
        self.assertEqual(c.get('/api/tasks/7/file/template').status_code,403)
        self.assertEqual(c.get('/api/admin/surveys').status_code,403)
        for ink in (None,stroke(0)):
            self.assertEqual(self.act(c,7,'approve',ink).status_code,400)
        self.assertEqual(self.act(c,7,'approve',stroke(1)).json()['state'],'dept')
        self.assertEqual(self.act(d,7,'confirm',stroke(2)).status_code,200)
        self.archive(c,7,['teacher','office'])

    def test_teacher_dept(self):
        c,o=self.login('dept'),self.login('office')
        self.switch(c,'teacher')
        self.assertEqual(self.upload(c,8)['data']['avg']['total'],80.75)
        self.assertEqual(self.act(c,8,'submit',stroke(0)).status_code,200)
        self.switch(c,'dept')
        self.assertEqual(self.act(c,8,'confirm',stroke(2)).status_code,404)
        self.assertEqual(c.post('/api/role',json={'role':'office'}).status_code,403)
        self.assertEqual(self.act(o,8,'approve',stroke(1)).status_code,200)
        for ink in (None,stroke(0)):
            self.assertEqual(self.act(c,8,'confirm',ink).status_code,400)
        self.assertEqual(self.act(c,8,'confirm',stroke(2)).status_code,200)
        self.archive(c,8,['teacher','dept'])

    def test_return_and_resign(self):
        c=self.login('office')
        self.switch(c,'teacher')
        self.upload(c,7)
        self.act(c,7,'submit',stroke(0))
        self.switch(c,'office')
        self.assertEqual(self.act(c,7,'return',stroke(0)).status_code,400)
        self.assertEqual(self.act(c,7,'return',stroke(1)).status_code,200)
        self.switch(c,'teacher')
        self.assertEqual(self.upload(c,7,1)['version'],2)
        self.assertEqual(self.act(c,7,'submit',stroke(2),1).status_code,409)
        self.assertEqual(self.act(c,7,'submit',None,2).status_code,400)
        self.assertEqual(self.act(c,7,'submit',stroke(2),2).status_code,200)
        self.switch(c,'office')
        self.assertEqual(self.act(c,7,'approve',None,2).status_code,400)
        self.assertEqual(self.act(c,7,'approve',stroke(3),2).status_code,200)

    def test_manage_and_assignment(self):
        a,t=self.login('admin'),self.login('teacher')
        users='/api/admin/users'
        self.assertEqual(t.post('/api/role',json={'role':'office'}).status_code,403)
        self.assertEqual(t.post(users+'/1/roles',json={'roles':['teacher','dept']}).status_code,403)
        self.assertEqual(a.post('/api/role',json={'role':'teacher'}).status_code,403)
        payload=dict(username='reviewer',password='testonly_password',name='示例教师')
        for roles in ([],['teacher','teacher'],['unknown'],['admin','office'],list(db.STEPS)):
            self.assertEqual(a.post(users,json={**payload,'roles':roles}).status_code,400)
        uid=a.post(users,json={**payload,'roles':['teacher','dept']}).json()['id']
        manage=users+f'/{uid}/roles'
        r=self.login(payload['username'],payload['password'])
        self.switch(r,'dept')
        self.assertEqual(a.post(manage,json={'roles':['teacher','office']}).status_code,200)
        self.assertEqual(r.get('/api/me').status_code,401)
        self.assertEqual(a.post(manage,json={'roles':['admin']}).status_code,400)
        self.assertEqual(a.post(users+'/4/roles',json={'roles':['teacher']}).status_code,400)
        new=dict(teacher=uid,office=uid,dept=3,term='新学期',class_name='示例班',code=db.DEMO_CODES[0],reviewed=True)
        self.assertEqual(a.post('/api/admin/tasks',json={**new,'dept':uid}).status_code,400)
        self.assertEqual(a.post('/api/admin/tasks',json=new).status_code,200)
        self.assertEqual(a.post(manage,json={'roles':['teacher']}).status_code,400)
        self.assertEqual(a.post(manage,json={'roles':['office','teacher']}).status_code,200)
        r=self.login(payload['username'],payload['password'])
        self.assertEqual(r.get('/api/me').json()['user']['role'],'office')
        with patch.object(db,'WIFI',True):
            self.assertEqual(a.post(manage,json={'roles':['teacher','office']}).status_code,403)

    def test_legacy_database(self):
        with closing(sqlite3.connect(db.DB)) as sql, sql:
            sql.executescript("""DELETE FROM tasks WHERE id>6;
                DROP TABLE user_roles;
                DROP TABLE sessions;
                CREATE TABLE sessions(token TEXT PRIMARY KEY,user_id INTEGER REFERENCES users(id),expires INTEGER NOT NULL);""")
            sql.execute('INSERT INTO sessions VALUES (?,?,?)',(db.digest('old_trial_session'),1,int(time.time())+300))
            sql.execute("UPDATE tasks SET archive=?,state='archived' WHERE id=5",(b'old-archive',))
        db.init_db()
        db.init_db()
        with db.connect() as sql:
            self.assertEqual(sql.execute('SELECT archive FROM tasks WHERE id=5').fetchone()[0],b'old-archive')
            self.assertEqual(sql.execute('SELECT count(*) FROM tasks').fetchone()[0],8)
            self.assertEqual(sql.execute('SELECT active_role FROM sessions').fetchone()[0],'teacher')
            self.assertEqual(db.role_list(sql,2),['office','teacher'])
        with patch.multiple(db,DB=db.DB.with_name('clean.db'),PASSFILE=db.ROOT/'initial',DEMO=False):
            db.init_db()
            db.init_db()
            with db.connect() as sql:
                self.assertEqual(sql.execute('SELECT count(*) FROM tasks').fetchone()[0],0)
                self.assertEqual(db.role_list(sql,1),['admin'])

