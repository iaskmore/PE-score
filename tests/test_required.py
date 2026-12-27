"""2026 级第一学期必修课。仅通过测试数据库验证。"""
from unittest import TestCase
import database as db
import registry
from scoring import compute
from likert import questions
import test_semester
from test_reports import ok

class Required(TestCase):
    def test_fall_rules(self):
        for key,name,count in [('27D52941','武术',4),('27D5874a','田径（1）',5),('27D5484a','体操（1）',4),
                ('27D52580','篮球',5),('27D81040','体育概论',5),('27D51340','健康教育学',5)]:
            r=registry.build(db.CAT[key])
            self.assertEqual(r['title'],name)
            self.assertEqual(len(questions(r)),count)
            self.assertTrue(all(q['title'].startswith('我能') for q in questions(r)))
        def calc(key,scores,decision=None):
            return compute([dict(name='模拟学生',sid='t001',values=scores)],registry.build(db.CAT[key],decision))['avg']
        self.assertEqual(calc('27D52941',[90,80,70,60])['total'],71.5)
        self.assertEqual(calc('27D81040',[80,100,70])['total'],76)
        key='27D52580';scores=[90,70,80]
        before=calc(key,scores)
        self.assertEqual(before['total'],78)
        self.assertIsNone(before['goals'][3]);self.assertIsNone(before['overall'])
        for invalid in [[10,80,0],[10,80,10],[100,0]]:
            with self.assertRaises(ValueError):calc(key,scores,dict(mode='rows',reference='仅验证',rows=[invalid]))
        after=calc(key,scores,dict(mode='rows',reference='仅验证',rows=[[10,90,0]]))
        self.assertEqual(after['total'],before['total'])
        self.assertEqual(after['goals'],[.87,.74,.78,.72,.86])
        self.assertIsNone(calc(key,scores)['overall'])

    def test_unassigned_approver_not_a_login(self):
        w=test_semester.ImportSemester();self.addCleanup(w.doCleanups);w.setUp()
        row=['角色边界测试','武术','2026级','1班','teacher','teacher','待指定（vacant.office）','dept',20]
        w.apply(w.sheet(row),authorize=True)
        with db.connect(True) as c:
            idx=c.execute("SELECT id FROM users WHERE username='vacant.office'").fetchone()[0]
            c.execute('UPDATE account_setup SET expires=-1 WHERE user_id=?',(idx,))
        self.assertEqual(w.admin.post(f'/api/admin/users/{idx}/issue-setup',json={}).status_code,400)
        people=ok(w.admin.get('/api/admin'))['users']
        self.assertTrue(next(p for p in people if p['id']==idx)['vacancy'])
        row=next(r for r in ok(w.admin.get('/api/course-runs')) if r['term']=='角色边界测试')
        self.assertTrue(row['vacant'])
        path='/api/course-runs/'+str(row['id'])
        x=ok(w.admin.get(path))
        ok(w.admin.post(path+'/staff',json=dict(leader=x['leader'],office=2,dept=x['dept'],rev=x['rev'])))
        self.assertFalse(ok(w.admin.get(path))['vacant'])

