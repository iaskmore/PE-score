"""在临时库验证正式入口，从年度码、选课到独立发布与签批。"""
import unittest
from unittest.mock import patch
import database as db
import faculty_access as auth
import test_pilot
from pilot_helpers import ok,ready,login,grant,signed,change,POLLS,ENTRY,SIX

LIST='/api/student/whole/courses'
SUBMIT='/api/student/whole/submit'
OPEN=POLLS+'/direct'

class Direct(unittest.TestCase):
    def setUp(self):
        p=self.p=test_pilot.Pilot()
        self.addCleanup(p.doCleanups)
        p.setUp()
        self.admin=p.admin
        self.tasks=[p.add(i,n=2) for i in range(6)]
        scope=patch.object(db,'DEMO',False)
        scope.start()
        self.addCleanup(scope.stop)

    def plan(self):
        rows=ok(self.admin.get(POLLS))['available']
        return dict(term=test_pilot.TERM,ratio=20,courses=[
            {k:r[k] for k in ('id','grade','capacity')} for r in rows if r['term']==test_pilot.TERM])

    def launch(self):
        payload=self.plan()
        res=ok(self.admin.post(OPEN,json=payload))
        self.assertEqual(res['created'],len(payload['courses']))
        self.assertTrue(res['first']['direct'])
        self.assertTrue(res['first']['url'].endswith('/self.html'))
        self.assertNotIn('tickets',res['first'])
        return payload

    def groups(self):
        return {x['courses'][0]['code']:x for x in ok(self.admin.get(POLLS))['groups']}

    def answer(self,course,letter='A'):
        return dict(ref=course['ref'],answers=[letter]*len(course['questions']))

    def test_choose_one_publish_and_submit(self):
        p=self.p
        student=p.anon
        self.assertEqual(ok(student.get(LIST)),{'courses':[]})
        payload=self.launch()
        self.assertEqual(self.admin.get(LIST).status_code,403)
        self.assertEqual(self.admin.post(OPEN,json=payload).status_code,400)
        courses=ok(student.get(LIST))['courses']
        self.assertEqual({x['code'] for x in courses},set(SIX))
        self.assertTrue(all(set(x)=={'ref','title','code','questions','submitted','grade','term'} for x in courses))
        self.assertTrue(all(not x['submitted'] for x in courses))
        x=self.answer(courses[0],'B')
        for change_data in [dict(answers=['A']),dict(answers=['Z']*len(x['answers'])),dict(name='test')]:
            self.assertFalse(student.post(SUBMIT,json={**x,**change_data}).is_success)
        self.assertFalse(p.b.post(SUBMIT,json=x).is_success)
        ok(student.post(SUBMIT,json=x))
        self.assertEqual(student.post(SUBMIT,json=x).status_code,409)
        self.assertEqual([i['submitted'] for i in ok(student.get(LIST))['courses']],[True]+[False]*5)
        ok(student.post(SUBMIT,json=self.answer(courses[1])))
        with db.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM shared_tickets').fetchone()[0],0)
            self.assertEqual(c.execute('SELECT count(DISTINCT marker) FROM shared_seen').fetchone()[0],2)
        row=self.groups()[SIX[0]]
        self.assertEqual(row['received'],1)
        self.assertIsNone(row['courses'][0]['summary'])
        tid,path,whole=self.tasks[0]
        pin=ready(self.admin,p.a,1)
        p.put(p.a,[tid],90)
        self.assertFalse(ok(p.a.get(path))['can_write'])
        closed=change(self.admin,row,'close',True)
        self.assertEqual(student.post(SUBMIT,json=x).status_code,409)
        self.assertEqual(len(ok(student.get(LIST))['courses']),5)
        published=change(self.admin,closed,'publish')
        self.assertEqual(published['courses'][0]['summary']['values'],[.8]*len(x['answers']))
        self.assertEqual(self.groups()[SIX[1]]['status'],'open')
        with db.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM shared_seen').fetchone()[0],1)
        for who,url in ((p.a,path),(self.admin,whole)):
            self.assertAlmostEqual(ok(who.get(url))['overall'],.88)
        p.save(p.a,path)
        ok(p.a.post(path+'/action',json=signed(p.a,path,pin)))
        ok(p.action(p.w.office,path,'approve',test_pilot.OTHER))
        ok(p.action(p.w.dept,path,'confirm'))
        self.assertEqual(ok(self.admin.get(whole))['state'],'archived')

    def test_limit_permissions_and_rollback(self):
        p=self.p
        payload=self.plan()
        self.assertEqual(len(payload['courses']),6)
        self.assertEqual(p.w.office.post(OPEN,json=payload).status_code,403)
        payload['courses'][-1]['capacity']+=1
        self.assertEqual(self.admin.post(OPEN,json=payload).status_code,400)
        self.assertEqual(self.groups(),{})
        self.launch()
        for who in (p.anon,p.a,p.b):
            target=ok(who.get(LIST))['courses'][0]
            if who is p.anon:stale=self.answer(target)
            else:ok(who.post(SUBMIT,json=self.answer(target)))
        self.assertEqual(p.anon.post(SUBMIT,json=stale).status_code,409)
        self.assertEqual(len(ok(p.anon.get(LIST))['courses']),5)
        self.assertEqual(self.groups()[SIX[0]]['received'],2)
        self.assertEqual(self.groups()[SIX[1]]['received'],0)

    def test_general_course_and_reissue(self):
        p=self.p
        task=dict(code='27D53141',term=test_pilot.TERM,grade='2026级',class_name='一班',
                  teacher=1,leader=1,office=2,dept=3,expected=2,reviewed=True)
        ok(self.admin.post('/api/admin/tasks',json=task))
        self.launch()
        student=p.anon
        extra=next(x for x in ok(student.get(LIST))['courses'] if x['code']==task['code'])
        ok(student.post(SUBMIT,json=self.answer(extra,'C')))
        pub=change(self.admin,change(self.admin,self.groups()[task['code']],'close',True),'publish')
        self.assertEqual(pub['courses'][0]['summary']['values'],[.6]*len(extra['questions']))
        with patch.object(auth.secrets,'randbelow',side_effect=[347,347,7581,347,7581,9053]):
            self.assertEqual(grant(self.admin,1)['pin'],'0347')
            self.assertEqual(grant(self.admin,2)['pin'],'7581')
            self.assertEqual(grant(self.admin,1)['pin'],'9053')
        self.assertEqual(p.a.post(ENTRY,json=dict(pin='0347')).status_code,403)
        self.assertEqual(login(p.a,'9053')['user']['id'],1)
        self.assertEqual(login(p.b,'7581')['user']['id'],2)
