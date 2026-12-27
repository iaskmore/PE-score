"""第二轮 17 门课程复核。全程使用临时库及虚构核定，不向正式数据库写入。"""
from io import BytesIO
from unittest import TestCase
from collections import Counter
import openpyxl
import test_reports as base
from scoring import compute,fold_scores,CAT
from registry import build,REVIEW_OPTIONS,needs_check
from likert import questions
ok=base.ok

def decision(kind,mode):
    x=dict(mode=mode,reference='模拟审批记录',approved=True)
    if mode=='levels':x.update(strengths=['H'] if kind=='track' else ['L','M','H'])
    if mode=='reweight':x.update(rows=[[0,30,40,30],[35,0,30,35],[15,0,40,45]])
    return x

def calc(code,vs,mode=None):
    b=CAT[code]
    r=build(b,decision(b['review']['kind'],mode) if mode else None)
    return compute([dict(sid='01',name='模拟',values=vs)],r)['avg']

class ReviewRules(TestCase):
    def test_inventory_and_all_options(self):
        rules=[r for r in CAT.values() if r.get('review')]
        self.assertEqual(Counter(r['review']['group'] for r in rules),{'已核清':3,'考核口径':6,'指标归属':4,'支撑强度':4})
        self.assertEqual(sum(len(r['goals']) for r in rules),79)
        for b in rules:
            kind=b['review']['kind']
            self.assertEqual(len(questions(b)),len(b['goals']))
            for mode in REVIEW_OPTIONS.get(kind,{}):
                r=build(b,decision(kind,mode))
                self.assertEqual(questions(r),questions(b))
                self.assertFalse(needs_check(r))
                self.assertEqual(calc(b['code'],[72]*len(r['fields']),mode)['overall'],.72)
            self.assertEqual(build(b)['links'],b['links'])
    def test_components(self):
        for c in ['27D84840','SFDB2120']:
            r=CAT[c]
            self.assertEqual(r['grade'],[25,25,50])
            vals=fold_scores([100,50,90,70,90],r)
            self.assertEqual(vals,[80,80,90])
            self.assertEqual(calc(c,vals)['total'],85)
        r=CAT['27D6426c']
        self.assertEqual(r['links'][0][0][0],['7.2'])
        self.assertEqual(fold_scores([70,80,90,90,80,70,60],r),[70,80,90,72])
        self.assertEqual(fold_scores([80,90,70,60,70,80],CAT['27D63041']),[80,60,70,80])
    def test_no_guessed_strengths(self):
        for c in ('27D5874a','27D5876b','27D5876c'):
            r=CAT[c]
            self.assertEqual(r['links'][4],[[['11.1'],[]]])
            self.assertEqual(r['goals'][4],10)
        self.assertEqual(CAT['27D6426b']['links'][3],[[['5.1'],['H']],[['8.2'],['M']]])
        for strengths in [[],['M'],['M','M'],['M','M','X']]:
            with self.assertRaises(ValueError):build(CAT['27D6426a'],dict(mode='levels',strengths=strengths,reference='模拟核定'))
    def test_indicator_strength_must_have_evidence(self):
        base=CAT['27D57741']
        d=decision('psych','reflection')
        self.assertEqual(build(base,d)['links'][1][-1],[['10.1'],[]])
        r=build(base,{**d,'strengths':['M','']})
        self.assertEqual(r['links'][1][-1],[['10.1'],['M']])
        self.assertEqual(r['links'][3][-1],[['10.1'],[]])
        self.assertEqual(base['links'][1][-1],[['10.2'],['H']])
        for bad in [['H'],['H','X'],['M','M','M']]:
            with self.assertRaises(ValueError):build(base,{**d,'strengths':bad})
        with self.assertRaises(ValueError):build(base,{**d,'mode':'professional','strengths':['M']})
        r=build(CAT['27D60241'],{**decision('school','l3'),'strengths':['L']})
        self.assertEqual(r['links'][2][0],[['4.2'],['L']])
        r=build(CAT['27D6426b'],{**decision('football2','both'),'strengths':['M']})
        self.assertEqual(r['links'][3][0],[['4.1'],['M']])
    def test_distinct_achievement(self):
        vals=[100,90,50,80,60]
        a=calc('27DE6640',vals)
        self.assertEqual(a['total'],74)
        self.assertAlmostEqual(a['goals'][1],.10+.75*.6+.6*.3)
        b=calc('27DE6640',vals,'equipment')
        self.assertEqual(a['total'],b['total'])
        self.assertEqual(b['goals'][1],.82)
        self.assertEqual(b['goals'][4],.58)
        self.assertEqual(calc('27DE6640',vals+[50],'data')['goals'][2],.68)
        a=calc('27D6464d',[100,70,80,90])
        b=calc('27D6464d',[100,70,80,90],'items')
        self.assertEqual(b['total']-a['total'],1)
        self.assertEqual(b['goals'],a['goals'])
        for c in ('27D6406a','27D6406b','27D6406c'):
            a=calc(c,[80,60,90,70])
            b=calc(c,[80,60,90,70]+[55,60,65,70,75],'independent')
            self.assertEqual(a['total'],b['total'])
            self.assertEqual(b['goals'],[.55,.6,.65,.7,.75])
    def test_rejected_bad_rows(self):
        for rows in ([],[[25]*4]*3,[[0,30,30,39],[30,0,30,40],[30,0,30,40]],[[0,49.999,40,10.001],[30,0,30,40],[30,0,30,40]]):
            with self.assertRaises(ValueError):build(CAT['27D63041'],dict(mode='reweight',reference='模拟测试',rows=rows))

class ReviewAPI(TestCase):
    def setUp(self):
        q=self.q=base.TestReports();self.addCleanup(q.doCleanups);q.setUp()
        self.users={u['role']:u['id'] for u in ok(q.admin.get('/api/admin'))['users'] if u['role'] in ('teacher','office','dept')}
    def create(self,code,reviewed=True):
        q=self.q
        body={**self.users,'code':code,'term':'模拟学期','class_name':'模拟新班','reviewed':reviewed,'revision':0}
        t=ok(q.admin.post('/api/admin/tasks',json=body))['id']
        q.url=f'/api/tasks/{t}'
        self.endpoint=f'/api/admin/tasks/{t}/apply-rule'
        return t
    def test_revision_guard_and_publication(self):
        q=self.q
        tid=self.create('27D63041')
        rule=q.upload()
        path=base.close_survey(q.admin,tid,answers=[['A']*4])
        pub=ok(q.admin.post(path,json={}))
        url='/api/admin/rules/27D63041'
        payload=dict(**decision('training','reweight'),revision=0)
        self.assertEqual(q.teacher.post(url,json=payload).status_code,403)
        self.assertEqual(q.admin.post(url,json={**payload,'approved':False}).status_code,400)
        updated=ok(q.admin.post(url,json=payload))
        self.assertEqual(q.admin.post(url,json=payload).status_code,409)
        self.assertEqual(ok(q.teacher.get(q.url))['rule']['mat'],rule['rule']['mat'])
        req=dict(revision=updated['rev'],version=1,old_rule=rule['rule']['version'])
        changed=ok(q.admin.post(self.endpoint,json=req))
        self.assertEqual(changed['data']['avg']['total'],rule['data']['avg']['total'])
        self.assertNotEqual(changed['data']['avg']['goals'],rule['data']['avg']['goals'])
        self.assertEqual(changed['report']['publication'],pub)
        self.assertEqual(q.admin.post(self.endpoint,json=req).status_code,409)
        self.assertEqual(changed['rule']['mat'][1:],payload['rows'])
    def test_subscore_workbook(self):
        q=self.q
        self.create('27D84840',False)
        x=q.teacher.get(q.url+'/file/items')
        self.assertEqual(x.status_code,200)
        self.assertEqual(q.office.get(q.url+'/file/items').status_code,404)
        self.assertEqual(q.admin.get(q.url+'/file/items').status_code,403)
        w=openpyxl.load_workbook(BytesIO(x.content))
        for j,v in enumerate(['030','样本',100,50,90,70,90],1):w['成绩录入'].cell(2,j,v)
        buf=BytesIO();w.save(buf);w.close()
        t=ok(q.teacher.post(q.url+'/upload',data=dict(version=0),files={'file':('check.xlsx',buf.getvalue())}))
        self.assertEqual(t['data']['avg']['total'],85)
        f=q.teacher.get(q.url+'/file/excel').content
        w=openpyxl.load_workbook(BytesIO(f),data_only=True)
        self.assertEqual(w['分项原始分']['C3'].value,100)
        self.assertEqual(w['学生明细']['D3'].value,80)
        self.assertEqual(w['班级汇总']['B5'].value,85)
        w.close()
    def test_checklist(self):
        q=self.q
        url='/api/admin/review-sheet'
        self.assertEqual(q.teacher.get(url).status_code,403)
        w=openpyxl.load_workbook(BytesIO(q.admin.get(url).content),data_only=True)
        self.assertEqual(w['逐课复核'].max_row,20)
        self.assertEqual(w['79个目标'].max_row,82)
        self.assertEqual(w['学院确认'].max_row,17)
        w.close()

