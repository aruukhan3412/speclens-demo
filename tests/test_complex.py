"""A larger fictional project: 22 rules over tables, prose, MDX, English, traditional Chinese and a code file."""

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / 'tests/complex'
sys.path.insert(0, str(ROOT / 'tools/speclens'))
import mentions
import wording

BILLING, MEMBERS, PRICING = 'docs/guide/billing.md', 'docs/guide/members.md', 'docs/pricing.md'


def check(*edits):
    """(exit code, hints, text of the report) after (file, old, new) edits; old None creates the file."""
    with tempfile.TemporaryDirectory() as tmp:
        top = Path(tmp)
        for side in ('base', 'candidate'):
            shutil.copytree(PROJECT, top / side)
        for name, old, new in edits:
            path = top / 'candidate' / name
            text = path.read_bytes().decode() if old is not None else ''
            assert old is None or old in text, (name, old)
            path.write_bytes((text.replace(old, new, 1) if old is not None else new).encode())
        args = [sys.executable, '-B', str(ROOT / 'tools/speclens/docs_ci.py'), '--root', str(top / 'candidate')]
        run = subprocess.run([*args, '--base', str(top / 'base'), '--out', str(top / 'out')], capture_output=True, encoding='utf8')
        assert run.returncode < 2, run.stderr
        report = (top / 'out/report.md').read_text(encoding='utf8')
        hints = [x for x in report.splitlines() if x.startswith('| docs') and '本次新增' in x]
        return run.returncode, hints, report


class Complex(unittest.TestCase):
    def test_the_project_passes_without_any_hint(self):
        code, _, report = check()
        self.assertEqual(code, 0)
        self.assertNotIn('⚠️', report)

    def test_every_registered_number_is_guarded(self):
        jobs = []
        for rule in json.loads((PROJECT / 'speclens.json').read_text(encoding='utf8'))['rules']:
            for s in rule['sources']:
                text = (PROJECT / s['file']).read_bytes().decode()
                start = text.index(s['after']) if s.get('after') else 0
                line = re.escape(s['line']).replace(r'\{value\}', r'([\d.,]+)').replace(r'\{_\}', r'[\d.,]+')
                m = re.compile(line).search(text, start)
                self.assertTrue(m, s)
                new = str(int(m[1].replace(',', '')) + 1)
                lead = text[max(0, m.start() - 60) : m.start(1)]
                jobs.append((s['file'], lead + m[1] + text[m.end(1) : m.end()], lead + new + text[m.end(1) : m.end()]))
        with ThreadPoolExecutor(4) as pool:
            codes = list(pool.map(lambda j: check(j)[0], jobs))
        self.assertEqual([j for j, code in zip(jobs, codes) if code != 1], [])
        self.assertGreater(len(jobs), 50)

    def test_harmless_edits_pass(self):
        table = (PROJECT / PRICING).read_text(encoding='utf8')
        rows = [x for x in table.splitlines() if x.startswith('| ')]
        moved = '\n'.join(
            '| ' + ' | '.join([c[0], *c[:0:-1]]) + ' |' if len(c := x.strip('| ').split(' | ')) == 4 and x.startswith('| ') else x
            for x in table.splitlines()
        )
        refund = '年付套餐在付款后 30 天内可以申请全额退款。'
        for edit in (
            (PRICING, table, moved + '\n'),
            (PRICING, f'{rows[3]}\n{rows[4]}', f'{rows[4]}\n{rows[3]}'),
            (PRICING, '1 万次/月', '10,000 次/月'),
            (BILLING, refund, f'<Note type="info">{refund}</Note>'),
            (BILLING, refund, f'<details><summary>年付退款</summary>{refund}</details>'),
            ('docs/new.md', None, '# 选套餐\n\n团队版每人每月 68 元，包含 1 TB 文件存储，最多 50 位访客。\n'),
        ):
            code, hints, _ = check(edit)
            self.assertEqual((code, hints), (0, []), edit)

    def test_reversed_meaning_is_blocked(self):
        for edit in (
            (BILLING, '天内可以申请全额退款', '天内不能申请全额退款'),
            (MEMBERS, '团队版最多邀请', '团队版至少邀请'),
            (BILLING, '每人每月 68 元', '每人每年 68 元'),
            (PRICING, '入门版 | 团队版 | 企业版', '入门版 | 企业版 | 团队版'),
        ):
            self.assertEqual(check(edit)[0], 1, edit)

    def test_wrong_statements_on_new_pages_are_hinted_once(self):
        for text, expected in (
            ('The Team plan includes 2 TB of storage.', '1 TB'),
            ('团队版包含 500 GB 文件存储。', '1 TB'),
            ('团队版每月可以运行 5,000 次自动化。', '10000'),
            ('团队版可以找回 90 天内的历史版本。', '180 天'),
        ):
            _, hints, _ = check(('docs/new.md', None, text + '\n'))
            self.assertEqual(len(hints), 1, (text, hints))
            self.assertIn(expected, hints[0])


class Words(unittest.TestCase):
    def test_equivalent_limits_and_real_denials(self):
        for line, text, changed in (
            ('单个文件最大 {value} GB', '单个文件不能超过 5 GB', False),
            ('单个文件不能超过 {value} GB', '单个文件最大 5 GB', False),
            ('最多邀请 {value} 位访客', '不能邀请超过 50 位访客', False),
            ('Files up to {value} GB', 'Files cannot exceed 5 GB', False),
            ('保留 {value} 天，之后无法恢复', '保留 30 天，之后不可恢复', False),
            ('付款后 {value} 天内可以退款', '付款后 30 天内不支持退款', True),
            ('refunded within {value} days', 'cannot be refunded within 30 days', True),
            ('最多邀请 {value} 位访客', '不能邀请 50 位访客', True),
        ):
            m = re.search(r'\d+', text)
            self.assertEqual(bool(wording.shift(line, text, *m.span())), changed, (line, text))

    def test_a_registered_name_may_repeat_a_known_one(self):
        rule = dict(id='a', scope='文件存储 · 团队版', terms=['storage', '存储'], sources=[dict(file='a.md', line='{value} TB', unit='TB')])
        words = mentions.Vocabulary({'a': rule}, {'team': ['团队版', 'Team']})
        self.assertEqual(words.subject(rule)[1], 'plan:team')
        found = words.claims([(1, 'The Team plan includes 2 TB of storage.')])
        self.assertEqual([words.subject(rule)], [(c['topic'], c['plan'], c['kind']) for c in found])


if __name__ == '__main__':
    unittest.main()
