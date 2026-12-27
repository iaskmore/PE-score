from fastapi.testclient import TestClient
from server import app
from test_reports import ok, INK
from faculty_access import SIX,school_year
ENTRY='/api/teacher/enter'
SIGN='/api/teacher/autograph'
POLLS='/api/admin/whole-polls'
CHECK='/api/student/whole/check'
ANSWER='/api/student/whole/answer'
def client():
    return TestClient(app,headers={'X-Course-App':'1'})
def grant(admin,uid,mode='issue'):
    return ok(admin.post('/api/admin/faculty/'+str(uid),json=dict(year=school_year(),mode=mode)))
def login(who,pin,activation=''):
    ok(who.post(ENTRY,json=dict(pin=pin,activation=activation)))
    who.headers.pop('X-Session',None)
    me=ok(who.get('/api/me'));who.headers['X-Session']=me['session']
    return me
def ready(admin,teacher,uid):
    issued=grant(admin,uid)
    login(teacher,issued['pin'],issued['activation'])
    ok(teacher.post(SIGN,json=dict(ink=INK,consent=True)))
    return issued['pin']
def signed(who,root,pin):
    token=ok(who.get(root))['report']['token']
    rid=root.split('/t')[-1]
    p=ok(who.post('/api/teacher/confirm-sign/'+rid,json=dict(revision=token,pin=pin)))
    return dict(token=token,action='submit',consent=True,**p)
def change(admin,g,op,partial=False):
    return ok(admin.post(POLLS+'/'+str(g['id']),json=dict(action=op,revision=g['revision'],received=g['received'],partial=partial)))
def launch(admin,term,capacity,grade='2026级',keys=None,ratio=20):
    rows=ok(admin.get(POLLS))['available']
    ids=[r['id'] for r in rows if r['term']==term and (keys is None or r['id'] in keys)]
    return ok(admin.post(POLLS,json=dict(ids=ids,term=term,grade=grade,capacity=capacity,ratio=ratio)))
def publish(admin,g,ans):
    for ticket,choice in zip(g['tickets'],ans):
        with client() as anon:
            entry=dict(ref=g['url'].split('#')[1],ticket=ticket)
            data=ok(anon.post(CHECK,json=entry))
            answers={r['code']:[choice]*len(r['questions']) for r in data['courses']}
            ok(anon.post(ANSWER,json=dict(**entry,answers=answers)))
    before=next(x for x in ok(admin.get(POLLS))['groups'] if x['id']==g['id'])
    return change(admin,change(admin,before,'close',True),'publish')
