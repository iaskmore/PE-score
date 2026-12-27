"""按任课账号独立统计、签批和归档。全程使用隔离的模拟库。"""
from io import BytesIO
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile
import openpyxl
import database as db
from test_reports import ok,close_survey,INK,NOTES
from test_course_books import enter,freeze,send
import test_semester as semester

PATH='/api/course-runs/'
TERM='教学分工验证学期'
OTHER=[[[x,y+.05] for x,y in INK[0]]]

class Teaching(TestCase):
    def setUp(self):
        w=self.w=semester.ImportSemester()
        self.addCleanup(w.doCleanups)
        w.setUp()
        self.a=w.teacher;self.admin=w.admin
        self.b=w.client()
        ok(self.b.post('/api/try',json={'role':'office'}))
        self.b.headers['X-Session']=ok(self.b.get('/api/me'))['session']
        ok(self.b.post('/api/role',json={'role':'teacher'}))
        del self.b.headers['X-Session']
        self.b.headers['X-Session']=ok(self.b.get('/api/me'))['session']
        self.sizes=[1,2,3,2,3]
        self.values=[40,70,100,50,90]
        self.opts=['A','BB','C','DE','C']
        self.raw=w.sheet(*[[TERM if not i else '',semester.PING,'2026级',str(i+1)+'班',
                       'teacher' if i<3 else 'office',*(['teacher','office','dept'] if not i else ['','','']),n]
                    for i,n in enumerate(self.sizes)])
        plan=w.preview(self.raw)
        ok(w.send(self.raw,plan['stamp']))
        rows=self.tasks(self.admin)
        self.ids=[r['id'] for r in rows]
        self.full=PATH+str(rows[0]['course']['id'])
        self.A=PATH+rows[0]['course']['teaching_id']
        self.B=PATH+rows[-1]['course']['teaching_id']
    def tasks(self,client):
        return [r for r in ok(client.get('/api/tasks')) if r['term']==TERM]
    def runs(self,client):
        return [r for r in ok(client.get('/api/course-runs')) if r['term']==TERM]
    def put(self,user,indices):
        ids=[self.ids[i] for i in indices]
        url=f'/api/teacher/course-book/{ids[0]}/template'
        book=openpyxl.load_workbook(BytesIO(user.post(url,json={'ids':ids,'blank':True}).content))
        self.assertEqual(book.sheetnames,[str(i+1)+'班' for i in indices])
        for sh,i in zip(book,indices):
            for j in range(self.sizes[i]):
                enter(sh,[self.values[i]]*4,f'00{i}{j}','模拟学生',7+j)
        raw=freeze(book)
        preview=ok(send(self.w,ids[0],raw,actor=user))
        return ok(send(self.w,ids[0],raw,preview['stamp'],actor=user))
    def publish(self,indices):
        for i in indices:
            path=close_survey(self.admin,self.ids[i],answers=[[o]*4 for o in self.opts[i]])
            ok(self.admin.post(path,json={'student_percent':20}))
    def post(self,actor,path,action,ink=INK,token=None):
        data=dict(token=token or ok(actor.get(path))['report']['token'])
        if action=='analysis':data['answers']=[path[-2:]+s for s in NOTES]
        else:data.update(action=action,note='模拟签批',signature=ink)
        return actor.post(path+('/analysis' if action=='analysis' else '/action'),json=data)
    def test_five_classes_own_scope_and_two_reports(self):
        self.assertEqual([len(self.tasks(a)) for a in (self.a,self.b)],[3,2])
        self.assertEqual([self.runs(a)[0]['class_count'] for a in (self.a,self.b)],[3,2])
        self.assertEqual(self.b.get(self.full).status_code,404)
        for actor,path in [(self.b,self.A),(self.a,self.B)]:
            self.assertEqual(actor.get(path).status_code,404)
            self.assertEqual(actor.get(path+'/pdf').status_code,404)
            self.assertEqual(self.post(actor,path,'analysis',token='x').status_code,404)
        self.assertEqual(self.a.post(f'/api/teacher/course-book/{self.ids[0]}/template',json={'ids':self.ids}).status_code,400)
        self.put(self.a,[0,1,2]);self.publish([0,1,2])
        a=ok(self.a.get(self.A))
        self.assertEqual(a['count'],6)
        self.assertEqual(a['report']['template_version'],'V1.0')
        self.assertEqual(a['total'],80)
        self.assertTrue(a['can_write'])
        self.assertIsNone(ok(self.admin.get(self.full))['total'])
        self.assertAlmostEqual(a['overall'],.8*.8+.8*.2)
        self.assertEqual(a['report']['publication']['counts'],[[1,2,1,0,0]]*4)
        self.assertEqual(self.post(self.a,self.full,'analysis').status_code,403)
        saved=ok(self.post(self.a,self.A,'analysis'))['report']['token']
        self.put(self.b,[3,4])
        before=ok(self.b.get(self.B))
        self.assertEqual(before['assessment']['avg']['total'],74)
        self.assertIsNone(before['report']['automatic'])
        self.assertNotIn('rows',before['assessment'])
        self.assertEqual(self.post(self.a,self.A,'submit',None).status_code,400)
        ok(self.post(self.a,self.A,'submit',token=saved))
        self.assertEqual(self.runs(self.w.office)[0]['class_count'],3)
        self.assertEqual([t['state'] for t in self.tasks(self.b)],['draft']*2)
        self.assertFalse(ok(self.b.get(self.B))['can_write'])
        ok(self.post(self.w.office,self.A,'approve'))
        ok(self.post(self.w.dept,self.A,'confirm'))
        self.assertEqual(ok(self.a.get(self.A))['report']['template_version'],'V1.0')
        pdf=self.a.get(self.A+'/pdf').content
        self.assertTrue(pdf.startswith(b'%PDF'))
        self.assertEqual(self.admin.get(self.full+'/pdf').status_code,400)
        self.assertEqual(self.admin.post('/api/admin/tasks',json=dict(code='27D53141',teacher=1,
              office=2,dept=3,term=TERM,grade='2026级',class_name='新增班',reviewed=True)).status_code,400)
        self.publish([3,4])
        b=ok(self.b.get(self.B))
        self.assertEqual(b['total'],74)
        self.assertEqual(b['report']['publication']['received'],3)
        self.assertAlmostEqual(b['overall'],.74*.8+.4*.2)
        ok(self.post(self.b,self.B,'analysis'))
        ok(self.post(self.b,self.B,'submit'))
        self.assertEqual(self.post(self.w.office,self.B,'approve').status_code,400)
        ok(self.post(self.w.office,self.B,'return',OTHER))
        self.assertEqual(ok(self.b.get(self.B))['version'],2)
        self.assertEqual([t['state'] for t in self.tasks(self.a)],['filed']*3)
        ok(self.post(self.b,self.B,'analysis'))
        ok(self.post(self.b,self.B,'submit'))
        ok(self.post(self.w.office,self.B,'approve',OTHER))
        with patch('report_pdf.render',side_effect=ValueError('测试回滚')):
            self.assertEqual(self.post(self.w.dept,self.B,'confirm').status_code,400)
        self.assertEqual(ok(self.b.get(self.B))['state'],'dept')
        ok(self.post(self.w.dept,self.B,'confirm'))
        db.init_db()
        t=ok(self.admin.get(self.full))
        self.assertTrue(t['is_summary'] and not t['can_write'])
        self.assertEqual(t['state'],'archived')
        self.assertEqual(t['count'],11)
        self.assertEqual(t['report']['template_version'],'V1.0')
        self.assertEqual(t['report']['publication']['received'],7)
        self.assertAlmostEqual(t['overall'],.8*(480+370)/1100+.2*(3.2+1.2)/7)
        self.assertNotAlmostEqual(t['overall'],(b['overall']+a['overall'])/2)
        self.assertEqual([len(q['comments']) for q in t['faculty']],[3,3])
        self.assertTrue(self.admin.get(self.full+'/pdf').content.startswith(b'%PDF'))
        # 即使模板引擎升级或暂时不可用，下载仍必须直接返回保存的文件。
        with patch('pilot_pdf.render',side_effect=AssertionError('历史文件不能重排')):
            self.assertEqual(self.a.get(self.A+'/pdf').content,pdf)
            self.assertTrue(self.admin.get(self.full+'/pdf').content.startswith(b'%PDF'))
        ids=[self.A.split('/')[-1],self.B.split('/')[-1],int(self.full.split('/')[-1])]
        batch=self.admin.post('/api/admin/course-archives',json=dict(ids=ids,include_grades=True))
        with ZipFile(BytesIO(batch.content)) as z:
            self.assertEqual(len(z.namelist()),8)
            self.assertEqual(sum('成绩明细/' in n for n in z.namelist()),5)
        self.assertEqual(len(self.tasks(self.a)),3)
    def test_admin_moves_empty_classes_only(self):
        a=ok(self.admin.get(self.full))
        self.assertEqual(sorted(r['class_count'] for r in a['faculty']),[2,3])
        args=dict(leader=1,office=2,dept=3,rev=a['rev'],teachers={str(self.ids[2]):2})
        self.assertEqual(self.a.post(self.full+'/staff',json=args).status_code,403)
        ok(self.admin.post(self.full+'/staff',json=args))
        self.assertEqual(self.admin.post(self.full+'/staff',json=args).status_code,409)
        self.assertEqual([len(self.tasks(a)) for a in (self.a,self.b)],[2,3])
        self.put(self.b,[2,3,4])
        args.update(rev=ok(self.admin.get(self.full))['rev'],teachers={str(self.ids[2]):1})
        self.assertEqual(self.admin.post(self.full+'/staff',json=args).status_code,400)
        self.assertTrue(all(t['state']=='draft' for t in self.tasks(self.b)))
        self.assertEqual(self.a.get('/api/tasks/'+str(self.ids[2])).status_code,404)
    def test_stale_and_missing_data(self):
        self.put(self.a,[0,1])
        self.publish([0,1,2])
        self.assertFalse(ok(self.a.get(self.A))['can_write'])
        self.put(self.a,[2])
        saved=ok(self.post(self.a,self.A,'analysis'))
        self.values[0]=80
        self.put(self.a,[0])
        self.assertEqual(self.post(self.a,self.A,'submit',token=saved['report']['token']).status_code,409)
        self.assertTrue(ok(self.a.get(self.A))['report']['stale'])
        self.assertFalse(ok(self.b.get(self.B))['report']['stale'])
