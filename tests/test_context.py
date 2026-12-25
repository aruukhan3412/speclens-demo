"""Regression tests for changes outside registered sentences."""
import json
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/speclens"))
import doc_context

sys.path.insert(0, str(Path(__file__).resolve().parent))  # so that one file can be run alone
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


class ContextBoundaries(unittest.TestCase):
    def check_edits(self, expected, edits, strict=False):
        for edit in edits:
            with self.subTest(edit=edit, strict=strict):
                self.assertEqual(run([edit], strict=strict)[0], expected)

    def test_corrections(self):
        self.check_edits('block', [
            after('该上限已提升至 **64 TB**'), after('更正：专业版上限改为 **64** TB'),
            after('该上限已提升至\n64 TB'), after('该上限已提升至 64\nTB'),
            after('说明如下。\n\n更正：专业版上限改为 64 TB'),
            db(disk+'。更正：该上限已提升至 64 TB'), after('该上限不再适用'),
            after('此条款已废止'), note('注：专业版流量现为 300 GB。'),
            note('注：流量额度更新如下。\n\n专业版流量增至 300 GB。'),
            ('faq','250 GB 流量','250 GB 流量（不再有效）'),
            ('faq','250 GB 流量','250 GB 流量（已终止）'),
            ('faq','250 GB 流量','250 GB 流量（每台服务器）')])

    def test_scope_and_location(self):
        for edit, target, line in [(after('说明：该上限现为 64 TB'), 'rule-1', 7),
                                   (after('该上限已提升至\n64 TB'), 'rule-1', 7),
                                   (after('说明如下。\n\n更正：专业版上限改为 64 TB'), 'rule-1', 9),
                                   (note('注：专业版流量改为 300 GB，免费版不变。'), 'rule-3', 12),
                                   (note('注：Pro traffic increased to 300 GB.'), 'rule-3', 12)]:
            with self.subTest(edit=edit):
                got, _, reports = run([edit])
                self.assertEqual(got, 'block')
                rows = json.loads(reports['report.json'])
                self.assertEqual([(r['id'], c['line']) for r in rows for c in r['context']],
                                 [(target, line)])

    def test_unrelated_or_unchanged(self):
        self.check_edits('pass', [
            after('~~该上限已提升至 64 TB~~'), after('密码失效后，请重新登录'),
            after('This limit has not been deprecated.'), after('本条款未被废止'),
            note('注：企业版流量改为 300 GB，专业版不变。'),
            after('该条款尚未失效'), after('下载链接已失效'),
            after('Enterprise storage now 80 TB'), after('This limit is not deprecated.'),
            after('本套餐实际示例：导入 80 TB 数据。'), after('示例：该上限已提升至 64 TB'),
            note('注：Pro traffic increased to 250 GB.'),
            note('Note: Enterprise traffic increased to 300 GB.'),
            heading('如何处理失效的登录链接？'), heading('如何查看历史账单？')], strict=True)

    def test_scope_changes(self):
        title = '## 流量用完了怎么办？'
        edits = [('faq', title, title+'\n\n仅适用于欧洲市场。'), heading('仅面向付费客户'),
                 heading('For EU customers only'), note('注：专业版流量现为 250 GB，每台服务器。'),
                 note('注：所有流量均按工作区计费。')]
        self.check_edits('warn', edits)
        self.check_edits('block', edits, strict=True)

    def test_duplicate_evidence(self):
        self.check_edits('pass', [db(disk+'。\n\n专业版最大磁盘为 60.0 TB'),
            ('pricing','60 TB |','60 TB |\n| 最大磁盘 | 2 GB | 60.00 TB |')])
        self.check_edits('block', [
            ('pricing','60 TB |','60 TB |\n| 最大磁盘 | 免费 | 70 TB |'),
            ('pricing','60 TB |','60 TB |\n| 最大磁盘 | 2 GB | 70000 GB |'),
            ('pricing','250 GB |','250 GB |\n| 每月流量 | 5 GB | 不限 |')])

    def test_removing_one_of_two_scope_headings(self):
        old = doc_context.Page([(1, '# 仅限老客户'), (2, '## 专业版'), (3, '60 TB')])
        new = doc_context.Page([(2, '## 专业版'), (3, '60 TB')])
        hit = dict(file='disk.md', line=3, raw='60 TB')
        notes = list(doc_context.changes(old, new, hit, hit, '专业版'))
        self.assertEqual([(n['text'], n['removed']) for n in notes], [('仅限老客户', True)])
