"""学期一班一码。只用隔离库，学生提交与教学班成绩分开验证。"""
from concurrent.futures import ThreadPoolExecutor
from unittest import TestCase
from unittest.mock import patch
import json

from fastapi.testclient import TestClient

import database as db
import reports
from server import app
from test_reports import ok
import test_whole

ADMIN='/api/admin/class-forms'
CHECK='/api/student/term/check'
ANSWER='/api/student/term/answer'
SKILL,PING=db.DEMO_CODES

class ClassForms(TestCase):
    def setUp(self):
        self.w=w=test_whole.Whole()
        self.addCleanup(w.doCleanups)
        w.setUp()
        self.admin=w.admin
        self.skill=w.a
        self.ping=self.add(PING)
        self.other=self.add(SKILL,grade='2025级',class_name='2025级 一班')
        self.more=self.add(PING,term='次年学期')
        self.index=self.all()
        self.group=next(g for g in self.index if g['term']=='模拟学期' and g['grade']=='2026级')
        self.body=dict(group=self.group['group'],stamp=self.group['stamp'],capacity=3,mode='scan',
                     courses=[dict(task=self.skill),dict(task=self.ping,optional=True)])
    def add(self,code,**kw):
        values=dict(self.w.staff,code=code,teacher=1,class_name='一班')
        return ok(self.admin.post('/api/admin/tasks',json={**values,**kw}))['id']
    def all(self):
        return ok(self.admin.get(ADMIN))['groups']
    def person(self):
        s=TestClient(app,headers={'X-Course-App':'1'})
        self.addCleanup(s.close)
        return s
    def launch(self,**kw):
        f=ok(self.admin.post(ADMIN,json={**self.body,**kw}))
        self.key=f['id']
        self.path=ADMIN+'/'+str(f['id'])
        self.ref=f['url'].split('#term=')[1]
        return f
    def status(self):
        return ok(self.admin.get(self.path))
    def submit(self,client,a='ABC',b='BCDE',code='',**kw):
        answers=[dict(course=SKILL,choices=list(a) if a else None),dict(course=PING,choices=list(b) if b else None)]
        data=dict(ref=self.ref,code=code,answers=answers)
        return client.post(ANSWER,json={**data,**kw})
    def finish(self,**kw):
        return self.admin.post(self.path+'/finish',json={'stamp':self.status()['stamp'],'publish':True,**kw})

    def test_groups_years_access_and_old_paths(self):
        self.assertEqual([r['task'] for r in self.group['courses']],[self.skill,self.ping])
        year=next(g for g in self.index if g['term']=='次年学期')
        self.assertEqual([r['task'] for r in year['courses']],[self.more])
        for tid in [self.more,self.other,self.skill]:
            self.assertEqual(self.admin.post(ADMIN,json={**self.body,'courses':[dict(task=self.skill),dict(task=tid)]}).status_code,400)
        f=self.launch()
        self.assertEqual(self.admin.post(ADMIN,json=self.body).status_code,409)
        self.assertTrue(self.admin.get(self.path+'/qr').content.startswith(b'\x89PNG'))
        self.assertEqual(self.admin.get(self.path+'/tickets').status_code,400)
        for c in [self.person(),self.w.teacher,self.w.office,self.w.dept]:
            for path in [ADMIN,self.path,self.path+'/tickets',self.path+'/qr']:
                self.assertIn(c.get(path).status_code,(401,403))
            self.assertIn(c.post(ADMIN,json=self.body).status_code,(401,403))
            self.assertIn(c.post(self.path+'/finish',json=dict(stamp=f['stamp'],publish=False)).status_code,(401,403))
        for c in [self.w.teacher,self.w.office,self.w.dept,self.admin]:
            self.assertEqual(c.post(CHECK,json=dict(ref=self.ref)).status_code,403)
            self.assertEqual(self.submit(c).status_code,403)
        for row in f['courses']:
            url='/api/admin/surveys/'+str(row['sid'])
            self.assertNotIn('url',ok(self.admin.get(url)))
            for path in ['/file/qr','/file/codes']:self.assertEqual(self.admin.get(url+path).status_code,400)
            self.assertEqual(self.admin.post(url+'/close',json={}).status_code,400)
            self.assertEqual(self.admin.post(url+'/publish',json={}).status_code,400)
        path='/api/admin/course-surveys/'+self.w.path.split('/')[-1]
        group=ok(self.admin.get(path))
        self.assertEqual(next(r for r in group['classes'] if r['task']==self.skill)['batch'],self.key)
        self.assertEqual(self.admin.get(path+'/pack').status_code,400)
        self.assertEqual(self.admin.post(path+'/publish',json={'stamp':group['stamp'],'student_percent':20}).status_code,400)
        self.assertEqual(self.admin.post('/api/admin/surveys',json=dict(task_id=self.skill,kind='goals',count=3)).status_code,400)
        other=ok(self.admin.post(ADMIN,json=dict(group=year['group'],stamp=year['stamp'],mode='scan',
                   capacity=10,courses=[dict(task=self.more)])))
        self.assertNotEqual(f['url'],other['url'])

    def test_scan_atomic_elective_and_pooled(self):
        f=self.launch()
        c=self.person()
        self.assertEqual(self.submit(c).status_code,400)
        check=ok(c.post(CHECK,json={'ref':self.ref}))
        self.assertFalse(set(check)&{'received','capacity','sid','owner','students','roster'})
        self.assertEqual([len(i['questions']) for i in check['courses']],[3,4])
        for bad in [dict(b='ABC'),dict(a=None),dict(b='ABCZ'),dict(sid='001'),dict(answers=[
                    dict(course=SKILL,choices=list('ABC')),dict(course=SKILL,choices=list('ABC'))]),
                    dict(answers=[dict(course=SKILL,choices=list('AAA')),dict(course='wrong',choices=list('BBBB'))])]:
            self.assertGreaterEqual(self.submit(c,**bad).status_code,400)
        self.assertEqual([r['received'] for r in self.status()['courses']],[0,0])
        self.assertEqual(ok(self.submit(c))['courses'],2)
        self.assertEqual(self.submit(c).status_code,400)
        self.assertEqual(c.post(CHECK,json={'ref':self.ref}).status_code,400)
        second=self.person()
        ok(second.post(CHECK,json={'ref':self.ref}))
        self.assertEqual(ok(self.submit(second,a='BBB',b=None))['courses'],1)
        self.assertEqual(self.finish(stamp=f['stamp'],confirm_partial=True).status_code,409)
        self.assertEqual(self.finish().status_code,400)
        with db.connect() as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM class_passes').fetchone()[0],2)
            self.assertEqual([r[1] for r in conn.execute('PRAGMA table_info(class_passes)')],['batch','token','used'])
        old=reports.publish_one
        def fail(c,u,sid,x):
            if sid==f['courses'][1]['sid']:raise ValueError('模拟第二门课异常')
            return old(c,u,sid,x)
        with patch.object(reports,'publish_one',side_effect=fail):
            self.assertEqual(self.finish(confirm_partial=True).status_code,400)
        self.assertFalse(self.status()['closed'])
        self.assertTrue(all(not r['published'] for r in self.status()['courses']))
        final=ok(self.finish(confirm_partial=True))
        self.assertTrue(all(r['published'] for r in final['courses']))
        self.assertEqual([r['received'] for r in final['courses']],[2,1])
        self.assertEqual(self.admin.get(self.path+'/qr').status_code,400)
        self.assertEqual(self.person().post(CHECK,json={'ref':self.ref}).status_code,400)
        with db.connect() as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM class_passes').fetchone()[0],0)
            self.assertEqual(reports.latest(conn,self.skill)['values'],[.9,.8,.7])
            self.assertEqual(reports.latest(conn,self.ping)['values'],[.8,.6,.4,.2])
            for tid in [self.other,self.more]:self.assertIsNone(reports.latest(conn,tid))
        self.w.upload(self.w.teacher,self.skill,[('0001',80),('0002',80),('0003',80)])
        # 同学期同课程还包括另一个年级的教学班。不能把本班问卷复制给另一个班。
        self.assertIsNone(self.w.read()['total'])
        self.w.upload(self.w.teacher,self.other,[('0004',80)])
        self.w.publish(self.other,['B'])
        report=self.w.read()
        self.assertEqual(report['total'],80)
        self.assertEqual(report['report']['publication']['received'],3)
        self.assertEqual(report['report']['automatic']['fusion']['goals'],[.813333333333,.8,.786666666667])
        self.assertNotIn(self.ref,json.dumps(report))

    def test_ticket_once_even_concurrently_and_close(self):
        self.launch(mode='ticket',capacity=2)
        self.assertTrue(ok(self.person().post(CHECK,json={'ref':self.ref}))['need_code'])
        path=self.path+'/tickets'
        tickets=ok(self.admin.get(path))['codes']
        self.assertEqual(len(set(tickets)),2)
        self.assertEqual(self.submit(self.person(),code='unknown').status_code,400)
        people=[self.person(),self.person()]
        for c in people:
            self.assertEqual(len(ok(c.post(CHECK,json={'ref':self.ref,'code':tickets[0]}))['courses']),2)
        self.assertEqual(self.submit(people[0],code=tickets[0],b='AAAAA').status_code,400)
        with ThreadPoolExecutor(2) as pool:
            results=list(pool.map(lambda s:self.submit(s,code=tickets[0]).status_code,people))
        self.assertEqual(sorted(results),[200,400])
        self.assertEqual(self.submit(self.person(),code=tickets[0]).status_code,400)
        self.assertEqual(ok(self.admin.get(path))['codes'],tickets)
        ok(self.submit(self.person(),code=tickets[1]))
        self.assertEqual([r['received'] for r in self.status()['courses']],[2,2])
        f=ok(self.finish(publish=False))
        self.assertTrue(f['closed'])
        self.assertFalse(any(r['published'] for r in f['courses']))
        self.assertEqual(self.admin.get(path).status_code,400)
        self.assertTrue(all(r['published'] for r in ok(self.finish())['courses']))

    def test_refresh_empty_and_capacity(self):
        self.launch(capacity=1)
        self.assertEqual(self.finish(confirm_partial=True).status_code,400)
        ok(self.finish(publish=False,confirm_partial=True))
        g=next(r for r in self.all() if r['group']==self.group['group'])
        f=self.launch(stamp=g['stamp'],capacity=1)
        first,second=self.person(),self.person()
        for p in [first,second]:ok(p.post(CHECK,json={'ref':self.ref}))
        ok(self.submit(first,b=None))
        self.assertEqual(self.submit(second).status_code,400)
        data=ok(self.finish())
        self.assertEqual([r['published'] for r in data['courses']],[True,False])
        self.assertEqual([r['received'] for r in data['courses']],[1,0])
        self.assertEqual(self.status()['id'],f['id'])

    def test_grade_lock_and_reuse_after_empty_stop(self):
        f=self.launch()
        def move():
            route=dict(leader=1,office=2,dept=3,grades={str(self.skill):'2024级'},rev=self.w.read()['rev'])
            return self.admin.post(self.w.path+'/staff',json=route)
        self.assertEqual(move().status_code,400)
        self.assertEqual(self.status()['grade'],f['grade'])
        ok(self.finish(publish=False,confirm_partial=True))
        ok(move())
        self.assertTrue(any(g['grade']=='2024级' and g['courses'][0]['task']==self.skill for g in self.all()))

    def test_whole_catalog_goals(self):
        catalog=ok(self.admin.get('/api/admin'))['courses']
        self.assertEqual(len(catalog),64)
        for item in catalog:self.add(item['code'],term='覆盖测试')
        g=next(g for g in self.all() if g['term']=='覆盖测试')
        from pilot_helpers import POLLS,SIX,launch,publish
        separate=[s for s in ok(self.admin.get(POLLS))['available'] if s['term']=='覆盖测试']
        self.assertEqual({s['code'] for s in separate},set(SIX))
        self.assertEqual(len(g['courses'])+len(separate),64)
        published=publish(self.admin,launch(self.admin,'覆盖测试',1,ratio=15.5),['B'])
        self.assertTrue(all(s['summary']['values']==[.8]*len(s['questions']) for s in published['courses']))
        rows=[dict(task=c['task'],percent=15.5) for c in g['courses']]
        f=self.launch(group=g['group'],stamp=g['stamp'],capacity=1,courses=rows)
        actor=self.person()
        data=ok(actor.post(CHECK,json={'ref':self.ref}))
        self.assertEqual({c['course'] for c in data['courses']},{c['code'] for c in g['courses']})
        total=sum(len(c['questions']) for c in data['courses'])
        self.assertEqual(total,sum(c['goals'] for c in g['courses']))
        self.assertEqual(total+sum(len(s['questions']) for s in separate),280)
        answers=[dict(course=c['course'],choices=['B']*len(c['questions'])) for c in data['courses']]
        self.assertEqual(ok(self.submit(actor,answers=answers[::-1]))['courses']+len(separate),len(catalog))
        result=ok(self.finish())
        self.assertEqual(len(result['courses']),len(f['courses']))
        self.assertTrue(all(c['received']==1 and c['published'] and c['percent']==15.5 for c in result['courses']))
        with db.connect() as conn:
            for c in g['courses']:
                self.assertEqual(reports.latest(conn,c['task'])['values'],[.8]*c['goals'])
