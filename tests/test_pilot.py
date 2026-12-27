"""六课流程，全部使用隔离的临时库和模拟笔迹。"""
import unittest
from unittest.mock import patch
from io import BytesIO
from zipfile import ZipFile
import openpyxl
import database as db
import faculty_access as auth
import test_semester
from pilot_helpers import (grant,ready,login,signed,launch,publish,change,
    ENTRY,SIGN,POLLS,CHECK,ANSWER,ok,INK,SIX)
from test_reports import NOTES
from test_course_books import enter,freeze,send

TERM='测试学期 · 教师授权'
BASE='/api/course-runs/'
TASK='/api/tasks/'
OTHER=[[[x,y+.05] for x,y in INK[0]]]

class Pilot(unittest.TestCase):
    def setUp(self):
        w=self.w=test_semester.ImportSemester()
        self.addCleanup(w.doCleanups)
        w.setUp()
        self.admin=w.admin
        self.a=w.client()
        self.b=w.client()
        self.anon=w.client()
    def add(self,course=0,cls='一班',teacher=1,n=1):
        data=dict(code=SIX[course],term=TERM,grade='2026级',class_name=cls,teacher=teacher,leader=1,office=2,dept=3,expected=n,reviewed=True)
        tid=ok(self.admin.post('/api/admin/tasks',json=data))['id']
        t=ok(self.admin.get(TASK+str(tid)))['course']
        return tid,BASE+t['teaching_id'],BASE+str(t['id'])
    def put(self,who,ids,score=80):
        res=who.post(f'/api/teacher/course-book/{ids[0]}/template',json={'ids':ids,'blank':True})
        self.assertEqual(res.status_code,200)
        book=openpyxl.load_workbook(BytesIO(res.content))
        for i,sh in zip(ids,book):
            t=ok(who.get(TASK+str(i)))
            for j in range(t['course']['expected']):
                enter(sh,[score]*len(t['rule']['fields']),f'00{i}{j}','模拟学生甲',7+j)
        raw=freeze(book)
        stamp=ok(send(self.w,ids[0],raw,actor=who))['stamp']
        ok(send(self.w,ids[0],raw,stamp,actor=who))
        return raw
    def save(self,who,root,notes=NOTES):
        t=ok(who.get(root))
        self.assertTrue(t['can_write'],t['issues'])
        return ok(who.post(root+'/analysis',json={'answers':notes,'token':t['report']['token']}))
    def action(self,actor,root,action,ink=INK):
        token=ok(actor.get(root))['report']['token']
        return actor.post(root+'/action',json=dict(token=token,action=action,note='模拟审批',signature=ink))
    def revise(self,path,mode):
        t=ok(self.a.get(path))
        return self.a.post(path+'/change',json=dict(token=t['report']['token'],mode=mode,reason='复核教学技能成绩'))
    def review(self,approve):
        url='/api/office/changes'
        w=self.w
        req=ok(w.office.get(url))
        self.assertEqual(len(req),1)
        self.assertEqual(w.dept.get(url).status_code,403)
        target=url+'/'+str(req[0]['id'])
        data=dict(approve=approve,note='已核对原始凭证' if approve else '请补充依据')
        self.assertNotEqual(w.office.post(target,json=dict(**data,signature=[])).status_code,200)
        ok(w.office.post(target,json=dict(**data,signature=OTHER)))
        self.assertEqual(w.office.post(target,json=dict(**data,signature=OTHER)).status_code,409)
    def test_personal_download_tracks_current_assignment(self):
        a,_,_=self.add(0,'体育教育 3 班')
        b,_,_=self.add(0,'体育教育 2 班',2)
        self.add(1,'体育教育 1 班')
        pin=ready(self.admin,self.a,1)
        ready(self.admin,self.b,2)
        ok(self.a.post('/api/logout'))
        login(self.a,pin)
        def mine(who,tid):
            return who.post(f'/api/teacher/course-book/{tid}/mine',json={})
        def check(who,tid,names):
            response=mine(who,tid)
            self.assertEqual(response.status_code,200)
            book=openpyxl.load_workbook(BytesIO(response.content))
            self.assertEqual(book.sheetnames,names)
            for sheet in book:
                self.assertEqual(sheet['A1'].value,'学号')
                self.assertEqual(sheet['B1'].value,'姓名')
                self.assertIsNone(sheet['A2'].value)
        self.assertEqual(mine(self.admin,a).status_code,403)
        self.assertEqual(mine(self.a,b).status_code,404)
        self.assertEqual(mine(self.b,a).status_code,404)
        check(self.a,a,['体育教育 3 班'])
        check(self.b,b,['体育教育 2 班'])
        self.add(0,'体育教育 1 班')
        check(self.a,a,['体育教育 1 班','体育教育 3 班'])
        check(self.b,b,['体育教育 2 班'])
    def test_first_upload_plain_grade_book(self):
        tid,_,_=self.add()
        self.add(0,'二班',2)
        ready(self.admin,self.a,1)
        def download():
            res=self.a.post(f'/api/teacher/course-book/{tid}/template',json={'ids':[tid],'blank':True,'simple':True})
            self.assertEqual(res.status_code,200)
            return openpyxl.load_workbook(BytesIO(res.content))
        book=download()
        self.assertEqual(book.sheetnames,['一班'])
        first=book.active
        self.assertEqual(first['A1'].value,'学号')
        self.assertEqual(first['A2'].number_format,'@')
        self.assertIn('A2',send(self.w,tid,freeze(book),actor=self.a).text)
        other=book.copy_worksheet(first);other.title='二班'
        enter(first,[0,100,93.5,80],line=2)
        enter(other,[100]*4,sid='0003',line=2)
        self.assertIn('本人所教',send(self.w,tid,freeze(book),actor=self.a).text)
        for cell in other[2]:cell.value=None
        first['C2']=101
        self.assertIn('C2',send(self.w,tid,freeze(book),actor=self.a).text)
        first['C2']=0
        raw=freeze(book)
        prev=ok(send(self.w,tid,raw,actor=self.a))
        self.assertEqual([r['id'] for r in prev['classes']],[tid])
        self.assertEqual(prev['classes'][0]['total'],75.7)
        ok(send(self.w,tid,raw,prev['stamp'],actor=self.a))
        self.assertIn('已有记录',send(self.w,tid,raw,actor=self.a).text)
        self.assertEqual(download().active['A5'].value,'学号')
    def test_entry_renew_loss_and_role_boundaries(self):
        w=self.w
        a=self.a
        self.add(0,'一班',2)
        grant1=grant(self.admin,2)
        pin=grant1['pin']
        self.assertEqual(len(pin),4)
        self.assertNotIn('activation',grant1)
        me=login(a,pin)['user']
        self.assertFalse(me['signed'])
        self.assertEqual(me['roles'],['teacher'])
        self.assertEqual(a.get('/api/tasks').status_code,403)
        self.assertEqual(a.post(SIGN,json=dict(ink=[],consent=True)).status_code,400)
        ok(a.post(SIGN,json=dict(ink=INK,consent=True)))
        self.assertFalse(a.post(SIGN,json=dict(ink=OTHER,consent=True)).is_success)
        self.assertFalse(self.b.post(ENTRY,json=dict(pin=pin,activation='retired')).is_success)
        self.assertEqual(a.post('/api/role',json=dict(role='office')).status_code,403)
        self.assertEqual(a.get('/api/office/changes').status_code,403)
        self.assertEqual(w.office.post('/api/role',json=dict(role='teacher')).status_code,403)
        ok(a.post('/api/logout',json={}))
        self.assertTrue(login(a,pin)['user']['signed'])
        with patch.object(auth,'school_year',return_value=grant1['year']+1):
            self.assertEqual(a.get('/api/tasks').status_code,401)
            current=ok(self.admin.post('/api/admin/faculty/2',json=dict(year=grant1['year']+1,mode='issue')))
            self.assertNotEqual(pin,current['pin'])
            self.assertNotIn('activation',current)
            self.assertTrue(login(a,current['pin'])['user']['signed'])
            new=login(self.b,current['pin'])['user']
            self.assertTrue(new['signed'])
            self.assertFalse(new['can_reuse'])
            self.assertEqual(a.get('/api/me').status_code,401)
            for i in range(5):self.assertFalse(a.post(ENTRY,json=dict(pin=pin)).is_success)
            self.assertFalse(a.post(ENTRY,json=dict(pin=current['pin'])).is_success)
        with db.connect(True) as c:c.execute('DELETE FROM failed')
        r=grant(self.admin,2,'replace')
        self.assertFalse(login(self.b,r['pin'])['user']['signed'])
        grant(self.admin,2,'revoke')
        self.assertEqual(self.b.get('/api/me').status_code,401)
    def test_six_courses_anonymous_and_once_only(self):
        paths=[self.add(i,n=2) for i in range(6)]
        ready(self.admin,self.a,1)
        self.assertEqual(len([t for t in ok(self.a.get('/api/course-runs')) if t['term']==TERM]),6)
        self.assertEqual(self.a.get(POLLS).status_code,403)
        g=launch(self.admin,TERM,2,ratio=25)
        self.assertTrue(self.admin.get(POLLS+'/'+str(g['id'])+'/qr').content.startswith(b'\x89PNG'))
        old=g['tickets'][0]
        g=change(self.admin,g,'reissue')
        self.assertFalse(self.anon.post(CHECK,json=dict(ref='',ticket=old)).is_success)
        x=dict(ref='',ticket=g['tickets'][0])
        courses=ok(self.anon.post(CHECK,json=x))['courses']
        self.assertEqual(sum(len(c['questions']) for c in courses),28)
        for d in courses:self.assertEqual(set(d),{'title','code','questions'})
        answers={c['code']:['B']*len(c['questions']) for c in courses}
        self.assertFalse(self.anon.post(ANSWER,json=dict(**x,answers={SIX[0]:answers[SIX[0]]})).is_success)
        self.assertFalse(self.anon.post(ANSWER,json=dict(**x,answers=answers,sid='001')).is_success)
        ok(self.anon.post(ANSWER,json=dict(**x,answers=answers)))
        self.assertFalse(self.anon.post(ANSWER,json=dict(**x,answers=answers)).is_success)
        self.assertFalse(ok(self.a.get(paths[0][1]))['report']['publication'])
        g=ok(self.admin.get(POLLS))['groups'][0]
        self.assertTrue(all(c['summary'] is None for c in g['courses']))
        result=change(self.admin,change(self.admin,g,'close',True),'publish')
        for item in result['courses']:
            p=item['summary']
            self.assertEqual((p['scope'],p['received'],p['student_percent']),('course',1,25))
            self.assertEqual(set(p['values']),{.8})
    def test_shared_grades_signatures_unlock_archive(self):
        a,b,w=self.a,self.b,self.w
        tid,path,whole=self.add()
        tid2,_,_=self.add(cls='二班')
        tid3,path2,_=self.add(cls='三班',teacher=2,n=2)
        p=ready(self.admin,a,1)
        p2=ready(self.admin,b,2)
        self.assertEqual(a.get(path2).status_code,404)
        self.assertEqual(b.get(TASK+str(tid)).status_code,404)
        raw=self.put(a,[tid,tid2],80)
        self.put(b,[tid3],60)
        student=TASK+str(tid)
        t=ok(self.admin.get(student))
        self.assertNotIn('rows',t['data'])
        self.assertNotIn('模拟学生甲',str(t))
        self.assertEqual(self.admin.get(student+'/file/excel').status_code,403)
        self.assertFalse(ok(a.get(path))['can_write'])
        publish(self.admin,launch(self.admin,TERM,4),'AABC')
        for actor,key,avg in [(a,path,.8),(b,path2,.6),(self.admin,whole,.7)]:
            t=ok(actor.get(key))
            self.assertEqual(t['report']['publication']['received'],4)
            self.assertAlmostEqual(t['overall'],avg*.8+.85*.2)
        self.save(b,path2)
        ok(b.post(path2+'/action',json=signed(b,path2,p2)))
        self.assertFalse(self.action(w.office,path2,'approve').is_success)
        ok(self.action(w.office,path2,'approve',OTHER))
        ok(self.action(w.dept,path2,'confirm'))
        self.save(a,path)
        self.assertFalse(self.action(a,path,'submit').is_success)
        for k in range(4):
            self.save(a,path)
            proof=signed(a,path,p)
            ok(a.post(path+'/action',json=proof))
            self.assertFalse(a.post(path+'/action',json=proof).is_success)
            t=ok(a.get(path))
            self.assertFalse(t['can_write'])
            self.assertEqual(t['changes']['left'],3-k)
            self.assertNotIn('signature',t['events'][-1])
            self.assertFalse(send(w,tid,raw,actor=a).is_success)
            if k<3:
                ok(self.revise(path,'self'))
                self.assertFalse(self.revise(path,'self').is_success)
        self.assertEqual(self.revise(path,'self').status_code,409)
        ok(self.revise(path,'request'))
        self.assertFalse(self.revise(path,'request').is_success)
        self.assertFalse(self.action(w.office,path,'approve').is_success)
        self.review(False)
        self.assertFalse(ok(a.get(path))['can_write'])
        ok(self.revise(path,'request'));self.review(True)
        self.put(a,[tid,tid2],90)
        self.save(a,path)
        ok(a.post(path+'/action',json=signed(a,path,p)))
        ok(self.action(w.office,path,'approve',OTHER));ok(self.action(w.dept,path,'confirm'))
        before=a.get(path+'/pdf').content
        old=self.admin.get(whole+'/pdf').content
        self.assertTrue(before.startswith(b'%PDF') and old.startswith(b'%PDF'))
        t=ok(a.get(path))
        self.assertFalse(t['changes']['can_unlock'])
        self.assertTrue(t['changes']['can_request'])
        ok(self.revise(path,'request'));self.review(True)
        self.assertNotEqual(ok(self.admin.get(whole))['state'],'archived')
        past='/api/past/'+path.split('/')[-1]+'/'+str(t['version'])
        self.assertEqual(self.admin.get(past).content,before)
        with ZipFile(BytesIO(a.get(past).content)) as z:
            self.assertEqual(len(z.namelist()),3)
            self.assertEqual(z.read('教师报告.pdf'),before)
        self.assertEqual(self.admin.get('/api/past/'+whole.split('/')[-1]+'/1').content,old)
        self.save(a,path)
        ok(a.post(path+'/action',json=signed(a,path,p)))
        ok(self.action(w.office,path,'approve',OTHER));ok(self.action(w.dept,path,'confirm'))
        self.assertEqual(ok(self.admin.get(whole))['state'],'archived')
        self.assertNotEqual(a.get(path+'/pdf').content,before)
        self.assertEqual(self.admin.get(past).content,before)

    def test_all_instructors_101_students(self):
        import demo_six
        demo_six.prepare()
        demo_six.prepare()
        adm=self.admin
        classes=[t for t in ok(adm.get('/api/tasks')) if t['term']==demo_six.TERM]
        self.assertEqual(len(classes),30)
        self.assertEqual(len({t['teacher_name'] for t in classes}),13)
        group=launch(adm,demo_six.TERM,101)
        self.assertEqual(len(group['courses']),6)
        choices='ABCDE'*20+'A'
        results=publish(adm,group,choices)
        self.assertEqual(results['received'],101)
        self.assertEqual(len(results['courses']),6)
        teachers=[u for u in ok(adm.get('/api/admin/faculty'))['items'] if any(t['term']==demo_six.TERM for t in u['loads'])]
        self.assertEqual(len(teachers),13)
        all_scores={k:[] for k in SIX}
        for person in teachers:
            who=self.w.client()
            p=ready(adm,who,person['id'])
            assigned=[t for t in ok(who.get('/api/tasks')) if t['term']==demo_six.TERM]
            ids=[t['id'] for t in assigned]
            code=assigned[0]['code']
            book=who.post(f'/api/teacher/course-book/{ids[0]}/template',json=dict(ids=ids,blank=True,sample=True))
            self.assertEqual(book.status_code,200)
            wb=openpyxl.load_workbook(BytesIO(book.content),read_only=True)
            self.assertEqual(len(wb.sheetnames),len(ids))
            for sh in wb:
                for row in sh.iter_rows(min_row=7,values_only=True):
                    if row[0]:all_scores[code].append(row[2:2+len(db.CAT[code]['fields'])])
            wb.close()
            preview=ok(send(self.w,ids[0],book.content,actor=who))
            self.assertFalse(any(x['count_issue'] for x in preview['classes']))
            ok(send(self.w,ids[0],book.content,preview['stamp'],actor=who))
            path=BASE+assigned[0]['course']['teaching_id']
            t=self.save(who,path)
            self.assertEqual(t['report']['publication']['received'],101)
            ok(who.post(path+'/action',json=signed(who,path,p)))
            ok(self.action(self.w.office,path,'approve',OTHER))
            ok(self.action(self.w.dept,path,'confirm'))
            self.assertTrue(who.get(path+'/pdf').content.startswith(b'%PDF'))
        courses=[x for x in ok(adm.get('/api/course-runs')) if x['term']==demo_six.TERM]
        self.assertEqual(len(courses),6)
        for c in courses:
            path=BASE+str(c['id'])
            t=ok(adm.get(path))
            self.assertEqual(t['state'],'archived')
            self.assertEqual(t['count'],101)
            pub=t['report']['publication']
            self.assertEqual(pub['received'],101)
            self.assertTrue(all(v==[21,20,20,20,20] for v in pub['counts']))
            rule=t['rule']
            marks=all_scores[c['code']]
            self.assertEqual(len(marks),101)
            means=[sum(column)/101 for column in zip(*marks)]
            direct=[sum((a or 0)*b for a,b in zip(row,means))/10000 for row in rule['mat']]
            scores=[g*.8+.2*61/101 for g in direct]
            expected=sum(w*x for w,x in zip(rule['goals'],scores))/100
            self.assertAlmostEqual(t['overall'],expected,places=7)
            self.assertAlmostEqual(t['report']['automatic']['fusion']['minimum'],min(scores),places=7)
            self.assertTrue(adm.get(path+'/pdf').content.startswith(b'%PDF'))
        with db.connect() as conn:
            n=conn.execute("""SELECT count(*) FROM teaching_reports r JOIN course_runs a ON a.id=r.course
                    WHERE a.term=? AND r.pdf IS NOT NULL""",(demo_six.TERM,)).fetchone()[0]
            self.assertEqual(n,13)
            self.assertFalse(conn.execute('SELECT 1 FROM shared_tickets').fetchone())

    def test_pilot_report_long_reflection_and_shared_poll(self):
        """只有完整签批才生成新版报告。长文本保留原文，目标并列且自评比例可调。"""
        import pilot_pdf
        from copy import deepcopy
        tid,path,whole=self.add()
        pin=ready(self.admin,self.a,1)
        self.put(self.a,[tid],80)
        publish(self.admin,launch(self.admin,TERM,1,ratio=15),'A')
        comments=[v*400 for v in ('甲','乙','丙')]
        t=self.save(self.a,path,comments)
        self.assertAlmostEqual(t['overall'],.83)
        ok(self.a.post(path+'/action',json=signed(self.a,path,pin)))
        ok(self.action(self.w.office,path,'approve',OTHER))
        self.assertNotEqual(self.admin.get(path+'/pdf').status_code,200)
        with patch.object(pilot_pdf,'render',wraps=pilot_pdf.render) as generate:
            ok(self.action(self.w.dept,path,'confirm'))
            self.assertEqual(generate.call_count,2)
            t,signs,at=generate.call_args_list[0].args
            full=generate.call_args_list[1].args[0]
            self.assertEqual(full['faculty'][0]['comments'],comments)
            self.assertEqual(full['report']['publication']['received'],1)
            self.assertTrue(t['is_teaching'] and full['is_summary'])
            self.assertEqual(set(signs),{'teacher','office','dept'})
            self.assertEqual(t['report']['automatic']['fusion']['student_percent'],15)
            for link in (path,whole):
                pdf=self.admin.get(link+'/pdf').content
                self.assertTrue(pdf.startswith(b'%PDF'))
                self.assertEqual(pdf,self.admin.get(link+'/pdf').content)
            self.assertEqual(generate.call_count,2)
        doc=pilot_pdf.Report(t,signs,at)
        doc.build()
        self.assertGreater(doc.pages,4)
        # 缺少签名或签批记录时不允许绕过原校验。
        import report_pdf
        for old in (t,full):
            broken=deepcopy(old)
            if broken.get('is_teaching'):broken['events'][-1]['signature']=None
            else:broken['faculty'][0]['approvals'].pop()
            with self.assertRaisesRegex(ValueError,"签"):
                report_pdf.render(broken)

    def test_employee_number_and_promoting_director(self):
        uid=ok(self.admin.post('/api/admin/users',json=dict(username='pe26t09',name='测试授课人员',role='teacher')))['id']
        tid,root,_=self.add(teacher=uid)
        ready(self.admin,self.a,uid)
        url='/api/admin/faculty/'+str(uid)+'/number'
        data={'current':'pe26t09','name':'测试授课人员','number':'000091'}
        self.assertFalse(self.a.post(url,json=data).is_success)
        self.assertFalse(self.admin.post(url,json=dict(data,name='错误人员')).is_success)
        ok(self.admin.post(url,json=data))
        self.assertFalse(self.a.get(root).is_success)
        self.assertFalse(self.admin.post(url,json=data).is_success)
        pin=ready(self.admin,self.a,uid)
        self.assertEqual(ok(self.a.get('/api/me'))['user']['username'],'000091')
        self.assertEqual(ok(self.a.get(root))['classes'][0]['id'],tid)
        user='/api/admin/users/'+str(uid)
        self.assertFalse(self.admin.post(user+'/issue-setup',json={}).is_success)
        ok(self.admin.post(user+'/roles',json={'roles':['teacher','office']}))
        code=ok(self.admin.post(user+'/issue-setup',json={}))['code']
        ok(self.b.post('/api/login',json=dict(username='000091',password=code,new_password='test-office-password--')))
        who=ok(self.b.get('/api/me'))['user']
        self.assertEqual(who['roles'],['office'])
        self.assertEqual(who['role'],'office')
        # 首次设置管理口令会让同一人员的旧会话失效。设备与签名仍可用。
        restored=login(self.a,pin)['user']
        self.assertTrue(restored['signed'])
        self.assertEqual(restored['roles'],['teacher'])
    def test_archived_with_unused_allowance(self):
        tid,path,whole=self.add()
        pin=ready(self.admin,self.a,1)
        self.put(self.a,[tid])
        publish(self.admin,launch(self.admin,TERM,1),'A')
        self.save(self.a,path)
        ok(self.a.post(path+'/action',json=signed(self.a,path,pin)))
        self.assertEqual(ok(self.a.get(path))['changes']['left'],3)
        ok(self.action(self.w.office,path,'approve',OTHER))
        ok(self.action(self.w.dept,path,'confirm'))
        self.assertEqual(self.revise(path,'self').status_code,409)
        ok(self.revise(path,'request'));self.review(True)
        self.save(self.a,path)
        ok(self.a.post(path+'/action',json=signed(self.a,path,pin)))
        self.assertEqual(self.revise(path,'self').status_code,409)
        self.assertTrue(ok(self.a.get(path))['changes']['can_request'])
