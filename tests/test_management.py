"""独立临时正式库，覆盖任命边界与年度码制卡的完整生命周期。"""
from contextlib import ExitStack
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile
from fastapi.testclient import TestClient
from PIL import Image
import openpyxl
import course_runs
import secrets
import database as db
import admin_authority as admins
import faculty_access as auth
import faculty_batch as batch
import login_cards as cards
from pilot_helpers import ok,grant,login,ENTRY
from server import app

ADMIN='/api/admin/administrators'
PEOPLE='/api/admin/users'
BASE=batch.BASE
CARDS=BASE+'/cards'
URL='https://school.example.edu.cn:9443/'


class Management(TestCase):
    def client(self):
        c=TestClient(app,headers={'X-Course-App':'1'})
        self.addCleanup(c.close)
        return c

    def account(self,user,password,replacement=None):
        c=self.client()
        payload=dict(username=user,password=password)
        if replacement:
            self.assertTrue(ok(c.post('/api/login',json=payload))['activate'])
            self.assertEqual(c.get('/api/me').status_code,401)
            payload['new_password']=replacement
        self.assertTrue(ok(c.post('/api/login',json=payload))['ok'])
        c.headers['X-Session']=ok(c.get('/api/me'))['session']
        return c

    def setUp(self):
        stack=ExitStack()
        self.addCleanup(stack.close)
        root=Path(stack.enter_context(TemporaryDirectory()))
        stack.enter_context(patch.multiple(db,ROOT=root,DB=root/'formal.sqlite3',PASSFILE=root/'initial',
                                          DEMO=False,WIFI=False,PUBLIC_URL=URL))
        db.init_db()
        self.year=auth.school_year()
        self.term=f'{self.year}–{self.year+1} 学年第一学期'
        self.password=secrets.token_urlsafe(18)
        with db.connect(True) as c:
            self.first=admins.bootstrap(c)
            self.ids=[db.add_user(c,'person'+str(i),'教师甲' if i<2 else '审批人员'+str(i),r,self.password)
                      for i,r in enumerate(('teacher','teacher','office','dept'))]
        self.a,self.b,self.office,self.dept=self.ids
        self.admin=self.account('admin',db.PASSFILE.read_text().splitlines()[4].split('\t')[2])

    def add(self,who,course=0,cls='1',term=None):
        with db.connect(True) as c:
            tid=db.add_task(c,auth.SIX[course],term or self.term,'体育教育 '+cls+' 班',[who,self.office,self.dept],[])
            course_runs.enroll(c,tid,self.a,'2026级',20)
        return tid

    def root(self):return self.account('superadmin',self.first['code'],self.password)

    def scope(self):
        g=next(q for q in ok(self.admin.get(BASE))['groups'] if q['key']=='year-'+str(self.year))
        return dict(key=g['key'],revision=g['revision'])

    def test_only_superadmin_can_delegate(self):
        admin=self.admin
        self.assertFalse(ok(admin.get('/api/me'))['user']['superadmin'])
        new=dict(name='管理人员',username='ops.new')
        for c in (admin,self.account('person2',self.password),self.client()):
            self.assertIn(c.get(ADMIN).status_code,(401,403))
            self.assertIn(c.post(ADMIN,json=new).status_code,(401,403))
            self.assertIn(c.post(ADMIN+'/1',json={'action':'disable','revision':0}).status_code,(401,403))
        for body in [dict(role='admin'),dict(roles=['admin']),dict(role='teacher',roles=['admin']),dict(role='superadmin')]:
            self.assertFalse(admin.post(PEOPLE,json=dict(new,password=self.password,**body)).is_success)
        self.assertFalse(admin.post(PEOPLE+f'/{self.a}/roles',json={'roles':['admin']}).is_success)
        for uid in [self.first['id'],1]:
            self.assertEqual(admin.post(PEOPLE+'/'+str(uid),json={'active':False}).status_code,403)
            self.assertFalse(admin.post(PEOPLE+'/'+str(uid)+'/issue-setup',json={}).is_success)
        owner=self.root()
        self.assertTrue(ok(owner.get('/api/me'))['user']['superadmin'])
        self.assertEqual(owner.post(ADMIN,json={**new,'superadmin':True}).status_code,422)
        self.assertEqual(owner.post(ADMIN,json={**new,'username':'person0'}).status_code,400)
        result=ok(owner.post(ADMIN,json=new))
        self.assertNotIn('code',ok(owner.get(ADMIN)))
        self.assertNotIn(result['code'],owner.get(ADMIN).text)
        person=self.account(new['username'],result['code'],self.password)
        self.assertEqual(person.get(BASE).status_code,200)
        self.assertEqual(person.get(ADMIN).status_code,403)
        self.assertEqual(person.post(PEOPLE+'/1',json=dict(active=False)).status_code,403)
        self.assertNotIn('admin',[p['role'] for p in ok(person.get('/api/admin'))['users']])
        with db.connect(True) as c:
            with self.assertRaises(ValueError):admins.bootstrap(c)

    def test_lifecycle_and_recovery(self):
        owner=self.root()
        def change(uid,action,rev=None):
            user=next(p for p in ok(owner.get(ADMIN))['items'] if p['id']==uid)
            return owner.post(ADMIN+'/'+str(uid),json=dict(action=action,revision=user['revision'] if rev is None else rev))
        self.assertEqual(change(self.first['id'],'disable').status_code,403)
        self.assertEqual(owner.post(ADMIN+'/'+str(self.a),json=dict(action='reset',revision=0)).status_code,403)
        ok(change(1,'disable'))
        self.assertEqual(self.admin.get('/api/me').status_code,401)
        self.assertEqual(change(1,'enable',0).status_code,409)
        self.assertEqual(change(1,'reset').status_code,409)
        new=ok(change(1,'enable'))
        c=self.account('admin',new['code'],self.password)
        key=ok(change(1,'reset'))
        self.assertEqual(c.get(BASE).status_code,401)
        with db.connect(True) as sql:sql.execute('UPDATE account_setup SET expires=1 WHERE user_id=1')
        self.assertFalse(self.client().post('/api/login',json=dict(username='admin',password=key['code'])).is_success)
        with db.connect(True) as sql:
            replacement=admins.bootstrap(sql,reset=True)
            self.assertEqual(sql.execute('SELECT count(*) FROM admin_owner').fetchone()[0],1)
        self.assertEqual(owner.get(ADMIN).status_code,401)
        renewed=self.account('superadmin',replacement['code'],self.password)
        self.assertEqual(renewed.get(ADMIN).status_code,200)

    def test_full_annual_scope_and_individual_png(self):
        self.add(self.a)
        self.add(self.b,cls='2')
        self.add(self.a,1,cls='3',term=self.term.replace('第一','第二'))
        self.add(self.a,1,cls='5',term=self.term.replace('第一','第二'))
        self.add(self.b,3,term=f'{self.year-1}–{self.year} 学年第一学期')
        admin=self.admin
        self.assertEqual(admin.post(CARDS,json=self.scope()).status_code,400)
        with patch.object(auth.secrets,'randbelow',side_effect=[345,7943]):
            res=admin.post(BASE+'/keys',json=dict(self.scope(),year=self.year,mode='issue',ids=[self.a,self.b],confirmed=True))
        sheet=openpyxl.load_workbook(BytesIO(res.content)).active
        self.assertEqual(sheet['E5'].value,'0345')
        self.assertEqual(sheet['E6'].value,'7943')
        staff=self.client()
        login(staff,'0345')
        g=self.scope()
        for c in (self.client(),staff,self.account('person2',self.password)):
            self.assertIn(c.post(CARDS,json=g).status_code,(401,403))
        self.assertEqual(admin.post(CARDS,json=dict(g,teacher=self.dept)).status_code,400)
        self.assertEqual(admin.post(CARDS,json=dict(g,url='https://example.org')).status_code,422)
        preview=ok(admin.get(BASE))
        self.assertEqual(preview['card_url'],URL)
        self.assertNotIn('card_box',str(preview))
        self.assertNotIn('code_tag',str(preview))
        old=next(v for v in preview['groups'] if v['year']==self.year-1)
        self.assertEqual(admin.post(CARDS,json=dict(key=old['key'],revision=old['revision'])).status_code,400)
        with patch.object(cards,'render',wraps=cards.render) as render:
            res=admin.post(CARDS,json=g)
            self.assertEqual(res.status_code,200)
            self.assertEqual(res.headers['cache-control'],'no-store')
            self.assertEqual(res.headers['content-type'],'application/zip')
            self.assertEqual(render.call_count,2)
            a,b=[call.args for call in render.call_args_list]
            self.assertEqual([i['class_name'] for i in a[1]],['体育教育 1 班','体育教育 3 班','体育教育 5 班'])
            self.assertEqual([i['class_name'] for i in b[1]],['体育教育 2 班'])
            self.assertEqual(a[3:],('0345',URL))
            self.assertEqual(b[3:],('7943',URL))
        with ZipFile(BytesIO(res.content)) as z:
            self.assertEqual(len(z.namelist()),2)
            self.assertIsNone(z.testzip())
            self.assertTrue(all(n.endswith('.png') for n in z.namelist()))
            self.assertIn('person0',z.namelist()[0])
            first=z.read(z.namelist()[0])
            self.assertGreater(Image.open(BytesIO(first)).height,1962)
        single=self.root().post(CARDS,json=dict(g,teacher=self.a))
        self.assertEqual(single.headers['content-type'],'image/png')
        self.assertEqual(single.content,first)
        self.assertEqual(self.scope(),g)
        self.assertEqual(staff.get('/api/me').status_code,200)
        self.assertEqual(login(self.client(),'0345')['user']['id'],self.a)
        with db.connect() as sql:
            self.assertEqual(sql.execute('SELECT count(*) FROM issued_year_codes').fetchone()[0],2)
            self.assertEqual(sql.execute("SELECT count(*) FROM management_log WHERE action='下载教师登录卡'").fetchone()[0],2)
            self.assertTrue(all(r[0] and r[0]!=b'0345' for r in sql.execute('SELECT card_box FROM staff_keys')))

    def test_migration_replacement_freeze_and_revocation(self):
        self.add(self.a)
        self.add(self.b,cls='2')
        pin=grant(self.admin,self.a)['pin']
        with db.connect(True) as c:
            c.execute('UPDATE staff_keys SET card_box=NULL WHERE uid=?',(self.a,))
            row=c.execute('SELECT * FROM staff_keys WHERE uid=?',(self.a,)).fetchone()
            with self.assertRaises(ValueError):auth.import_card_code(c,row,'0000')
        self.assertEqual(self.admin.post(CARDS,json=self.scope()).status_code,400)
        with db.connect(True) as c:auth.import_card_code(c,row,pin)
        payload=self.scope()
        with patch.object(db,'PUBLIC_URL',''):
            self.assertFalse(self.admin.post(CARDS,json=self.scope()).is_success)
        self.assertEqual(self.admin.post(CARDS,json=dict(payload,teacher=self.b)).status_code,400)
        grant(self.admin,self.a)
        self.assertEqual(self.admin.post(CARDS,json=payload).status_code,409)
        old=self.scope()
        def during(*args):
            grant(self.admin,self.a)
            return b'not released'
        with patch.object(cards,'render',side_effect=during):
            self.assertEqual(self.admin.post(CARDS,json=old).status_code,409)
        with db.connect(True) as c:c.execute('UPDATE staff_keys SET failures=5')
        self.assertEqual(self.admin.post(CARDS,json=self.scope()).status_code,400)
        grant(self.admin,self.a)
        grant(self.admin,self.b)
        with db.connect(True) as c:
            c.execute('UPDATE staff_keys SET card_box=(SELECT card_box FROM staff_keys WHERE uid=?) WHERE uid=?',(self.a,self.b))
        self.assertEqual(self.admin.post(CARDS,json=dict(self.scope(),teacher=self.b)).status_code,409)
        grant(self.admin,self.a,'revoke')
        with db.connect() as c:
            self.assertIsNone(c.execute('SELECT card_box FROM staff_keys WHERE uid=?',(self.a,)).fetchone()[0])
        self.assertEqual(self.admin.post(CARDS,json=dict(self.scope(),teacher=self.a)).status_code,400)
