"""Attempts to slip a wrong number past the checker, and inputs meant to stall it."""

import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))
sys.path.insert(0, str(ROOT / 'tools/speclens'))
import docs_ci

sys.path.insert(0, str(Path(__file__).resolve().parent))  # so that one file can be run alone
from test_release import DISK, FIXTURE, Project

WRONG = DISK.replace('60', '64')


class Attacks(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.project = Project(folder.name)

    def everywhere(self, new):
        for name in ('database-size', 'disk-types', 'pricing'):
            self.project.replace(f'docs/{name}.md', '60 TB', new)

    def approve(self, rule):
        self.project.config(lambda d: d.update(approvals=[dict(rule=rule, reason='x')]))

    def test_disguised_numbers(self):
        for text in (
            '专业版最大磁盘为 6\u200b4 TB。',
            '专业版最大磁盘为 6&#52; TB。',
            '专业版最大磁盘为 64&nbsp;TB。',
            '专业版最大磁盘为 6<b>4</b> TB。',
            '专业版最大磁盘为 64T。',
            '专业版最大磁盘为 64tb。',
            '专业版最大磁盘为 64 太字节。',
            '专业版磁盘不限容量。',
            '| 套餐 | 最大磁盘（TB） |\n| --- | --- |\n| 专业版 | 64 |',
            '<details><summary>更多</summary>\n\n' + WRONG + '\n\n</details>',
        ):
            with self.subTest(text=text):
                self.project.write('docs/new.md', text)
                self.assertEqual([h['id'] for h in self.project.check()[2]['rule-1']['hints']], ['rule-1'])

    def test_text_the_reader_cannot_see(self):
        for text in (f'<!-- {WRONG} -->', f'```\n{WRONG}\n```', f'<del>{WRONG}</del>'):
            with self.subTest(text=text):
                self.project.write('docs/new.md', text)
                self.assertEqual(self.project.check()[2]['rule-1']['hints'], [])

    def test_hidden_character_in_a_registered_sentence(self):
        self.project.replace('docs/database-size.md', '60 TB', '6\u200b4 TB')
        self.assertEqual(self.project.check()[0], 1)

    def test_confirmation_cannot_carry_new_numbers(self):
        def unlink(d):
            next(r for r in d['rules'] if r['id'] == 'rule-6').pop('policy')
            next(r for r in d['rules'] if r['id'] == 'rule-6')['sources'].append(
                dict(file='docs/buy.md', line='专业版每月 {value} 元', unit='元')
            )

        self.project.write('docs/buy.md', '专业版每月 129 元。')
        self.project.replace('docs/pricing.md', '99 元', '129 元')
        self.project.config(unlink)
        self.approve('rule-6')
        self.assertEqual(self.project.check()[0], 1)

    def test_a_rule_cannot_be_retired_to_hide_a_conflict(self):
        self.project.replace('docs/database-size.md', '60 TB', '64 TB')
        self.project.config(lambda d: d.update(rules=[r for r in d['rules'] if r['id'] != 'rule-1']))
        self.approve('rule-1')
        self.assertEqual(self.project.check()[0], 1)

    def test_weaker_settings_are_announced(self):
        self.project.write('docs/new.md', WRONG)
        entry = dict(file='docs/new.md', text=WRONG, reason='x')
        for edit, expected in [
            (dict(ignore=[entry]), 'ignore 新增'),
            (dict(mode='trial'), 'mode 由 standard 改为 trial'),
        ]:
            with self.subTest(expected=expected):
                self.project.config(lambda d, edit=edit: d.update(edit))
                self.assertIn(expected, self.project.check()[1])
        self.project.config(lambda d: d['rules'][0].update(scope='x'))
        self.assertIn('标题或 terms 有改动', self.project.check()[1])

    def test_document_text_cannot_inject_links(self):
        self.project.write('docs/new.md', '专业版最大磁盘为 64 TB ![x](https://example.com/a.png)')
        self.project.config(lambda d: d['rules'][0].update(scope='最大磁盘 · 专业版 [点此](https://example.com)'), True)
        self.assertNotIn('[点此](', self.project.check()[1].split('::warning')[0])

    def test_a_crash_is_not_a_verdict(self):
        original = docs_ci.compare
        docs_ci.compare = lambda *_: 1 / 0
        argv, sys.argv = sys.argv, ['docs_ci.py', '--root', str(FIXTURE), '--out', str(self.project.top / 'x')]
        try:
            self.assertEqual(docs_ci.main(), 2)
        finally:
            docs_ci.compare, sys.argv = original, argv

    def test_hostile_pages_finish_quickly(self):
        for name, text in dict(
            tables='<table>\n' * 100000,
            struck='<del>\n' * 100000,
            attributes='<A ' + 'b="1" ' * 200000,
            sentence='专业版磁盘 64 TB ' * 100000,
            comments='<!--' * 300000,
            digits='1' * 1500000,
            many='\n\n'.join(f'企业版支持 {i} TB 存储空间，升级后约 {i} 分钟生效。' for i in range(8000)),
            wrapped='表单可以导出 300 行\n' * 3000,
        ).items():
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp) / 'p'
                shutil.copytree(FIXTURE, root)
                (root / 'docs/z.md').write_text(text, encoding='utf8')
                started = time.monotonic()
                rows = docs_ci.compare(root)
                docs_ci.hints(root, None, rows, docs_ci.contracts(root), [])
                self.assertLess(time.monotonic() - started, 20)


class OwnMeasures(unittest.TestCase):
    """`terms` and `plans` teach the full scan about measures and plans of this project."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.project = Project(folder.name)
        for name in ('a', 'b'):
            self.project.write(f'docs/{name}.md', '启动版最多 10 个席位。', both=True)
        rule = dict(
            id='seats',
            scope='席位 · 启动版',
            terms=['席位', '成员', 'seat'],
            sources=[dict(file=f'docs/{n}.md', line='启动版最多 {value} 个席位', unit='个') for n in 'ab'],
        )

        def edit(d):
            d['rules'].append(rule)
            d['plans'] = {'launch': ['启动版', 'Launch']}

        self.project.config(edit, both=True)

    def test_counts(self):
        for text, expected in [
            ('Launch includes 25 seats.', 1),
            ('启动版可邀请 25 名成员。', 1),
            ('| 套餐 | 席位 |\n| --- | --- |\n| 启动版 | 25 |', 1),
            ('Launch includes 10 seats.', 0),
            ('启动版支持 25 个项目。', 0),
            ('专业版可邀请 25 名成员。', 0),
        ]:
            with self.subTest(text=text):
                self.project.write('docs/new.md', text)
                self.assertEqual(len(self.project.check()[2]['seats']['hints']), expected)

    def test_vocabulary_is_validated(self):
        for bad in ({'x': []}, {'x': ['a']}, ['x'], {'x': 'Launch'}):
            with self.subTest(bad=bad):
                self.project.config(lambda d, bad=bad: d.update(plans=bad))
                self.assertEqual(self.project.check()[0], 2)


if __name__ == '__main__':
    unittest.main()
