"""学院统一模板。用隔离库核对全部大纲、样张权限与签批保存。"""
from io import BytesIO
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

import pilot_pdf
import registry
import reports
import test_semester as semester


class CollegeTemplate(TestCase):
    def test_current_catalogue(self):
        # 新增目标或项目后允许自动续页，但不可漏掉章节、课程目标或待核原因。
        self.assertEqual(reports.TEMPLATE_VERSION,'V1.0')
        lengths=set()
        for code,entry in registry.CAT.items():
            with self.subTest(code=code):
                rule=registry.build(entry)
                sample=pilot_pdf.TemplatePreview(rule)
                lengths.add(sample.n)
                self.assertEqual(sample.n,len(rule['goals']))
                self.assertEqual([q['weight'] for q in sample.goals],rule['goals'])
                with patch.object(sample,'text',wraps=sample.text) as traced:
                    self.assertTrue(sample.build().startswith(b'%PDF'))
                words=''.join(str(call.args[2]) for call in traced.call_args_list)
                for word in ('课程目标与毕业要求','考核依据与总评构成','各考核环节对目标的权重',
                             '认证综合达成度与班级对照','教学分析与持续改进','未签批'):
                    self.assertIn(word,words)
                self.assertEqual('待学院核定' in words,bool(rule.get('pending')))
                self.assertGreaterEqual(sample.pages,4)
                self.assertGreaterEqual(words.count('V1.0'),sample.pages)
        self.assertTrue({2,3,4,5,6}.issubset(lengths))

    def test_only_admin_can_export_current_templates(self):
        w=semester.ImportSemester()
        self.addCleanup(w.doCleanups)
        w.setUp()
        url='/api/admin/report-templates'
        for client in (w.teacher,w.office,w.dept):
            self.assertEqual(client.get(url).status_code,403)
            self.assertEqual(client.get(url+'?code=27D53141').status_code,403)
        self.assertEqual(w.admin.get(url+'?code=unknown').status_code,400)
        self.assertEqual(w.admin.get('/api/admin').json()['report_template'],reports.TEMPLATE_VERSION)
        res=w.admin.get(url)
        self.assertEqual(res.status_code,200)
        with ZipFile(BytesIO(res.content)) as files:
            self.assertEqual(len(files.namelist()),len(registry.CAT))
            self.assertIsNone(files.testzip())
            for k,entry in registry.CAT.items():
                folder='02 规则待核定/' if registry.build(entry).get('pending') else '01 规则完整/'
                matches=[n for n in files.namelist() if '_'+k+'_' in n]
                self.assertEqual(len(matches),1)
                name=matches[0]
                self.assertTrue(name.startswith(folder) and name.endswith('.pdf'))
                self.assertIn(reports.TEMPLATE_VERSION,name)
                self.assertTrue(files.read(name).startswith(b'%PDF'))
            for code in ('27D53141','27D6416a'):
                pdf=w.admin.get(url+'?code='+code)
                self.assertEqual(pdf.status_code,200)
                self.assertEqual(pdf.content,files.read(next(n for n in files.namelist() if code in n)))
