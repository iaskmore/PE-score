"""仅供本机与同网模拟版。每次启动保留已有进度，不读正式库。"""
import secrets
import database as db
from faculty_access import SIX
import course_runs,registry

TERM='2026–2027 学年第一学期（学年码试用）'
STAFF=[([1,2,2,2,3],2),([4,4,5,6,6],5),([7,7,7,8,8],14),
       ([9,9,10,11,10],9),([12]*5,12),([13]*5,13)]
def prepare():
    if not db.DEMO:return
    db.init_db()
    with db.connect(True) as c:
        if c.execute('SELECT 1 FROM course_runs WHERE term=?',(TERM,)).fetchone():return
        roles={r['username']:r['id'] for r in c.execute("SELECT * FROM users WHERE active=1 AND username=role")}
        if not all(n in roles for n in ['office','dept','admin']):return
        existing=c.execute("SELECT 1 FROM course_runs WHERE term LIKE '%（六课联测）'").fetchone()
        staff={}
        for i in range(1,15):
            code=('sim26t' if existing else 'try26t')+f'{i:02}'
            person=c.execute('SELECT id,active FROM users WHERE username=?',(code,)).fetchone()
            if person and (not person['active'] or 'teacher' not in db.role_list(c,person['id'])):return
            staff[i]=person['id'] if person else db.add_user(c,code,f'模拟教师{i:02}','teacher',secrets.token_urlsafe(32))
        if not registry.latest(c,SIX[3]):
            dec=dict(mode='rows',reference='仅用于模拟，篮球目标四临时按 10%、90%、0% 试算，待学院核定。',rows=[[10,90,0]],record='',strengths=[])
            registry.build(db.CAT[SIX[3]],dec)
            c.execute('INSERT INTO course_decisions(code,decision,author,name,at) VALUES(?,?,?,?,?)',
                (SIX[3],db.dump(dec),roles['admin'],'模拟试算',db.now()))
        for code,(assign,leader) in zip(SIX,STAFF):
            for j,teacher in enumerate(assign,1):
                tid=db.add_task(c,code,TERM,f'体育教育 {j} 班',[staff[teacher],roles['office'],roles['dept']],[],f'ANNUAL-{code}-{j}')
                course_runs.enroll(c,tid,staff[leader],'2026级',20+int(j==5))
