"""在隔离的模拟库中使用独立电脑和手机会话，覆盖不同意、重复、过期及重签。"""
import base64
from unittest import TestCase
from unittest.mock import patch
import database as db
import test_pilot
from pilot_helpers import grant,login,launch,publish,ready,ok,INK

API='/api/sign/'
SECOND=[[[x,y+.02] for x,y in INK[0]]]
THIRD=[[[x,y+.04] for x,y in INK[0]]]

class MobileSign(TestCase):
    def setUp(self):
        p=self.p=test_pilot.Pilot()
        self.addCleanup(p.doCleanups)
        p.setUp()
        self.w=p.w
        self.phone=p.anon
        mock=patch.object(db,'PUBLIC_URL','https://grades.college.test/')
        mock.start()
        self.addCleanup(mock.stop)
        self.tid,self.path,self.whole=p.add()
        self.pwd={r[1]:r[2] for r in (line.split('\t') for line in db.PASSFILE.read_text().splitlines()[4:]) if len(r)==3}
    def begin(self,actor,action):
        r=ok(actor.get(self.path))
        body=dict(kind='teaching',ref=int(self.path.split('/t')[-1]),revision=r['report']['token'],
                  version=r['version'],action=action)
        doc=ok(actor.post(API+'create',json=body))
        self.assertTrue(base64.b64decode(doc['qr'].split(',')[1]).startswith(b'\x89PNG'))
        return dict(ticket=doc['ticket'])
    def verify(self,t,role):
        proof=ok(self.phone.post(API+'verify',json=dict(t,username=role,password=self.pwd[role])))
        return dict(t,proof=proof['proof'],ink=INK,consent=True)
    def data(self):
        self.p.put(self.p.a,[self.tid],84)
        publish(self.p.admin,launch(self.p.admin,test_pilot.TERM,1),'A')
        self.p.save(self.p.a,self.path)
    def test_phone_all_stages(self):
        p=self.p
        g=grant(p.admin,1)
        login(p.a,g['pin'],g['activation'])
        self.pwd['pin']=g['pin']
        info=ok(p.a.post(API+'create',json=dict(kind='enroll',ref=0,action='enroll',version=0)))
        ticket={'ticket':info['ticket']}
        auth=self.verify(ticket,'pin')
        self.assertEqual(ok(self.phone.post(API+'submit',json=auth))['state'],'transfer')
        self.assertEqual(ok(p.a.post(API+'status',json=ticket))['state'],'done')
        self.assertTrue(ok(p.a.get('/api/me'))['user']['signed'])
        self.data()
        for actor,act,role,ink in [(p.a,'submit','pin',INK),(p.w.office,'approve','office',SECOND),(p.w.dept,'confirm','dept',THIRD)]:
            t=self.begin(actor,act)
            meta=ok(self.phone.post(API+'info',json=t))
            self.assertNotIn('title',meta)
            self.assertFalse(p.admin.post(API+'status',json=t).is_success)
            self.assertFalse(self.phone.post(API+'verify',json=dict(t,username='admin',password=self.pwd['admin'])).is_success)
            auth=self.verify(t,role)
            self.assertFalse(self.phone.post(API+'verify',json=dict(t,username=role,password=self.pwd[role])).is_success)
            self.assertEqual(ok(actor.post(API+'status',json=t))['state'],'verified')
            for invalid in [dict(ink=[]),dict(consent=False),dict(proof='x'*44),dict(action='return')]:
                self.assertFalse(self.phone.post(API+'submit',json={**auth,**invalid}).is_success)
            reply=ok(self.phone.post(API+'submit',json=dict(auth,ink=ink,note='已核对测试材料')))
            self.assertEqual(reply['state'],'done')
            self.assertFalse(self.phone.post(API+'submit',json=auth).is_success)
            self.assertFalse(p.admin.post(API+'status',json=t).is_success)
            receipt=ok(actor.post(API+'status',json=t))
            self.assertEqual(receipt['state'],'done')
            self.assertEqual(receipt['receipt'],[[[round(x,5),round(y,5)] for x,y in path] for path in ink])
            self.assertNotIn('receipt',ok(actor.post(API+'status',json=t)))
            self.assertFalse(self.phone.get('/api/me').is_success)
        for url in [self.path,self.whole]:
            self.assertTrue(p.admin.get(url+'/pdf').content.startswith(b'%PDF'))
        with db.connect() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM teaching_history WHERE report=? AND signature IS NOT NULL",
                                       (int(self.path.split('/t')[-1]),)).fetchone()[0],3)
    def test_invalidated_and_changed(self):
        a=self.p.a
        self.pwd['pin']=ready(self.p.admin,a,1)
        self.data()
        old=self.begin(a,'submit')
        t=self.begin(a,'submit')
        self.assertFalse(self.phone.post(API+'info',json=old).is_success)
        ok(a.post(API+'cancel',json=t))
        self.assertFalse(self.phone.post(API+'info',json=t).is_success)
        t=self.begin(a,'submit')
        with db.connect(True) as c:c.execute('UPDATE mobile_signs SET expires=0')
        self.assertFalse(self.phone.post(API+'info',json=t).is_success)
        auth=self.verify(self.begin(a,'submit'),'pin')
        self.p.save(a,self.path)
        self.assertEqual(self.phone.post(API+'submit',json=auth).status_code,409)
        auth=self.verify(self.begin(a,'submit'),'pin')
        ok(a.post('/api/logout',json={}))
        self.assertFalse(self.phone.post(API+'submit',json=auth).is_success)

    def test_review_and_one_time_upload(self):
        from pilot_helpers import signed
        p=self.p
        pin=ready(p.admin,p.a,1)
        self.data()
        with db.connect() as c:before=c.execute('SELECT ink FROM staff_keys WHERE uid=1').fetchone()[0]
        form=signed(p.a,self.path,pin)
        ok(p.a.post(self.path+'/action',json=dict(form,signature=SECOND)))
        with db.connect() as c:self.assertEqual(before,c.execute('SELECT ink FROM staff_keys WHERE uid=1').fetchone()[0])
        ok(p.action(p.w.office,self.path,'approve',THIRD))
        ok(p.action(p.w.dept,self.path,'confirm'))
        old=p.admin.get(self.path+'/pdf').content
        ok(p.revise(self.path,'request'))
        row=ok(p.w.office.get('/api/office/changes'))[0]
        start=dict(kind='change',ref=row['id'],version=row['version'],action='allow')
        t=ok(p.w.office.post(API+'create',json=start))
        auth=self.verify(dict(ticket=t['ticket']),'office')
        self.assertFalse(self.phone.post(API+'submit',json=dict(auth,ink=SECOND)).is_success)
        ok(self.phone.post(API+'submit',json=auth))
        self.assertEqual(ok(p.a.get(self.path))['version'],2)
        self.assertEqual(old,p.admin.get('/api/past/'+self.path.split('/')[-1]+'/1').content)

    def test_return_note_and_lockout(self):
        p=self.p
        self.pwd['pin']=ready(p.admin,p.a,1)
        self.data()
        att=self.verify(self.begin(p.a,'submit'),'pin')
        ok(self.phone.post(API+'submit',json=att))
        ret=self.verify(self.begin(p.w.office,'return'),'office')
        self.assertFalse(self.phone.post(API+'submit',json=ret).is_success)
        ok(self.phone.post(API+'submit',json=dict(ret,note='补充说明')))
        self.assertEqual(ok(p.a.get(self.path))['state'],'returned')
        p.save(p.a,self.path)
        qr=self.begin(p.a,'submit')
        for i in range(5):
            self.assertFalse(self.phone.post(API+'verify',json=dict(qr,password='not-a-pin')).is_success)
        self.assertFalse(self.phone.post(API+'info',json=qr).is_success)

    def test_legacy_class_phone(self):
        import test_reports
        b=test_reports.TestReports()
        self.addCleanup(b.doCleanups)
        b.setUp()
        self.pwd={r[1]:r[2] for r in (line.split('\t') for line in db.PASSFILE.read_text().splitlines()[4:]) if len(r)==3}
        b.upload()
        test_reports.prepare(b.teacher,b.admin,1)
        for role,act in [('teacher','submit'),('office','approve'),('dept','confirm')]:
            actor=getattr(b,role)
            data=ok(actor.get(b.url))
            req=dict(kind='task',ref=1,action=act,version=data['version'],revision=data['report']['token'])
            t=ok(actor.post(API+'create',json=req))
            payload=self.verify(dict(ticket=t['ticket']),role)
            ok(self.phone.post(API+'submit',json=payload))
        self.assertEqual(ok(b.admin.get(b.url))['state'],'archived')
