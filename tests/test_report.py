"""What a reader without programming knowledge sees in the HTML report and next to the changed lines."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # so that one file can be run alone
from test_policy import run, table

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools/speclens'))
import reporting


class Report(unittest.TestCase):
    def test_the_problem_and_its_solution_come_first(self):
        _, _, files = run([('pricing', '60 TB', '80 TB')])
        page = files['report.html']
        self.assertLess(page.index('<b>处理方法</b>：请将标明“与标准值不符”的数值改为 60 TB'), page.index('产品规则覆盖情况'))
        self.assertIn('**处理方法**：请将标明“与标准值不符”的数值改为 60 TB', files['report.md'])
        self.assertEqual(page.count('<details open>'), 1)  # only the failing rule is unfolded

    def test_a_page_that_is_no_longer_checked_is_named(self):
        result, _, files = run([('disk-types', '标准磁盘最大 **60 TB**', '标准磁盘请咨询客服')])
        self.assertEqual(result, 'warn')
        self.assertIn('不再检查 docs/disk-types.md', files['report.html'])

    def test_sentences_that_were_not_understood_are_listed(self):
        page = reporting.report([], unclear=[dict(file='docs/a.md', line=3, excerpt='<b>约 9 个</b>')])
        self.assertIn('docs/a.md 第 3 行：&lt;b&gt;约 9 个', page)

    def test_a_mark_names_the_approved_value_when_every_page_differs(self):
        _, out, _ = run([('pricing', '60 TB', '80 TB')], after=table(value=70, reason='扩容'))
        marks = [x for x in out.splitlines() if x.startswith('::error file=docs/')]
        self.assertEqual(len(marks), 3)
        self.assertTrue(all('标准值为 70 TB' in x for x in marks), marks)


if __name__ == '__main__':
    unittest.main()
