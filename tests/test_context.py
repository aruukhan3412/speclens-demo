"""Regression tests for changes outside registered sentences."""
import json
import unittest

from test_checker import run
from cases import db, disk


def heading(title):
    return ('faq', '## 流量用完了怎么办？', '## ' + title)


def note(text):
    return ('pricing', '7 天 |', '7 天 |\n\n' + text)


def after(text):
    return db(disk + '。\n\n' + text)


class Context(unittest.TestCase):
    def test_correction_has_its_own_line_and_all_reports_agree(self):
        text = '该上限已提升至 64 TB'
        got, stdout, files = run([after(text)])
        self.assertEqual(got, 'block')
        self.assertIn('::error file=docs/database-size.md,line=7', stdout)
        for file in ('report.md', 'report.json', 'report.html'):
            self.assertIn(text, files[file])
        rows = json.loads(files['report.json'])
        self.assertEqual([r['id'] for r in rows if r['blocking']], ['rule-1'])
        self.assertEqual(rows[0]['context'][0]['reference'], 5)

    def test_scoped_table_note(self):
        got, _, files = run([note('注：本月起，专业版流量增至 300 GB。')])
        self.assertEqual(got, 'block')
        rows = json.loads(files['report.json'])
        self.assertEqual([r['id'] for r in rows if r['context']], ['rule-3'])

    def test_review_levels(self):
        for edit in (heading('仅适用于美国用户'), heading('2024 年之前的历史规则'),
                     heading('企业版'), note('注：上表流量按每名成员计算。'),
                     ('faq','## 流量用完了怎么办？','## 流量用完了怎么办？\n\n以下条款仅适用于企业版，不适用于专业版。')):
            with self.subTest(edit=edit):
                self.assertEqual(run([edit])[0], 'warn')
                self.assertEqual(run([edit], strict=True)[0], 'block')

    def test_withdrawal_and_qualifiers(self):
        for edit in (heading('已废止条款'), heading('Deprecated'),
                     db(disk+'（本条已废止）'), db(disk+'/集群'),
                     ('faq','专业版每月包含','专业版包含'),
                     ('pricing','250 GB','250 GB / 工作区'),
                     ('pricing','250 GB','250 GB / 设备')):
            with self.subTest(edit=edit):
                self.assertEqual(run([edit])[0], 'block')

    def test_ordinary_changes_are_allowed(self):
        for edit in (heading('流量怎么算？'), note('联系我们了解更多信息。'),
                     after('请留意维护窗口'), note('更正：企业版流量增至 800 GB。'),
                     note('~~~\n更正：专业版流量增至 800 GB。\n~~~')):
            with self.subTest(edit=edit):
                self.assertEqual(run([edit], strict=True)[0], 'pass')

    def test_numeric_equivalence(self):
        got, stdout, _ = run([db('专业版最大磁盘为 0.06 PB')])
        self.assertEqual(got,'pass')
        self.assertNotIn('各文档已同步更新', stdout)

    def test_setext_heading_and_unrelated_section(self):
        self.assertEqual(run([('faq','## 流量用完了怎么办？','历史条款\n------')])[0], 'warn')
        self.assertEqual(run([('faq','## 免费版够用吗？','## 已废止')])[0], 'block')
        rows = json.loads(run([('faq','## 免费版够用吗？','## 已废止')])[2]['report.json'])
        self.assertEqual([r['id'] for r in rows if r['blocking']], ['rule-4'])

    def test_duplicates_and_billing(self):
        for edit in [('pricing', '免费版 | 专业版', '专业版 | 专业版'),
                     ('faq','超出后按量计费','不再收取超额费用'),
                     ('pricing','每月流量','每月流量（含赠送）')]:
            with self.subTest(edit=edit):
                self.assertEqual(run([edit])[0], 'block')
