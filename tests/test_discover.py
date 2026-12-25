"""Finding contradictions without rules, quoted variables, vague corrections and the unread list."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))
sys.path.insert(0, str(ROOT / 'tools/speclens'))
import discover
import docs_ci

sys.path.insert(0, str(Path(__file__).resolve().parent))  # so that one file can be run alone
from test_amounts import Case
from test_release import DISK, FIXTURE, Project


def write(root, files):
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding='utf8')


class Discover(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def sample(self):
        write(self.root, {f'docs/{p.name}': p.read_text(encoding='utf8') for p in (FIXTURE / 'docs').iterdir()})

    def test_the_hand_written_rules_are_found(self):
        self.sample()
        result = discover.discover(self.root)
        self.assertEqual((result['disputed'], len(result['rules'])), ([], 5))
        (self.root / 'speclens.json').write_text(json.dumps(dict(schema=1, rules=result['rules'])), encoding='utf8')
        rows = docs_ci.compare(self.root)
        self.assertEqual([docs_ci.failing(r) for r in rows], [False] * 5)
        again = discover.discover(self.root)
        self.assertEqual((again['rules'], again['registered']), ([], 5))
        page = self.root / 'docs/pricing.md'
        page.write_text(page.read_text(encoding='utf8').replace('60 TB', '64 TB'), encoding='utf8')
        self.assertEqual(sum(map(docs_ci.failing, docs_ci.compare(self.root))), 1)

    def test_contradiction_without_any_rule(self):
        self.sample()
        write(self.root, {'blog/launch.md': '专业版最大磁盘为 64 TB。\n'})
        result = discover.discover(self.root)
        self.assertEqual([x['about'] for x in result['disputed']], ['存储 · 专业版 / Pro'])
        text = discover.report(result)
        for part in ('64 TB', '60 TB', 'blog/launch.md', '不知道哪一处正确'):
            self.assertIn(part, text)
        self.assertEqual(len(result['rules']), 5)  # the pages that agree can still be registered

    def test_parts_of_an_amount_are_not_contradictions(self):
        write(
            self.root,
            {
                'docs/a.md': 'The Free plan has a limit of 10 GB of bandwidth (5 GB cached + 5 GB uncached).\n',
                'docs/b.md': 'The Free plan includes 10 GB of bandwidth.\n',
            },
        )
        result = discover.discover(self.root)
        self.assertEqual((result['disputed'], len(result['rules'])), ([], 1))

    def test_example_tables(self):
        table = '| 项目 | 专业版 |\n| --- | --- |\n| 最大磁盘 | 5 TB |\n'
        self.sample()
        write(self.root, {'docs/x.md': '以下是一个虚构的定价示例：\n\n' + table})
        self.assertEqual(discover.discover(self.root)['disputed'], [])
        write(self.root, {'docs/x.md': '各套餐如下：\n\n' + table})
        self.assertEqual(len(discover.discover(self.root)['disputed']), 1)

    def test_own_plans_and_leads_in_code(self):
        write(
            self.root,
            {
                'docs/a.md': 'Launch includes 50 GB of storage.\n',
                'docs/b.md': 'On Launch you get 50 GB of storage.\n',
                'web/ProDisk.tsx': "const pro = { maxDisk: '16 TB' }\n",
                'docs/c.md': 'Pro includes 64 TB of storage.\n',
                'node_modules/x/readme.md': 'Launch includes 9 GB of storage.\n',
            },
        )
        result = discover.discover(self.root, plans={'launch': ['Launch']}, code=True)
        self.assertEqual((len(result['rules']), result['disputed']), (1, []))
        self.assertEqual(
            [(x['file'], x['raw'], x['known']) for x in result['code']], [('web/ProDisk.tsx', '16 TB', False)]
        )

    def test_command_never_overwrites(self):
        self.sample()
        run = lambda *a: subprocess.run(
            [sys.executable, '-B', str(ROOT / 'tools/speclens/discover.py'), '--root', str(self.root), *a],
            capture_output=True,
            encoding='utf8',
            cwd=self.root,
        )
        self.assertEqual(run('--out', 'speclens.json').returncode, 2)
        self.assertEqual(run().returncode, 0)
        self.assertEqual(run().returncode, 2)
        self.assertFalse((self.root / 'speclens.json').exists())


class Variables(Case):
    RULE = dict(
        id='r',
        scope='磁盘 · 专业版',
        policy='p',
        sources=[
            dict(file='docs/a.md', line='专业版磁盘最大 {value} TB', unit='TB'),
            dict(file='docs/b.md', line='专业版磁盘最大 {value} TB', unit='TB'),
        ],
    )
    FILES = {
        'docs/a.md': '专业版磁盘最大 {limits.pro.disk} TB。\n',
        'docs/b.md': '专业版磁盘最大 60 TB。\n',
        'data/limits.json': '{"pro": {"disk": 60, "sizes": [1, 2]}}',
    }
    EXTRA = dict(
        variables={'limits': 'data/limits.json'}, policies=[dict(id='p', name='x', value=60, unit='TB', reason='x')]
    )

    def failing(self, change):
        return docs_ci.failing(self.compare(self.FILES, change, [self.RULE], **self.EXTRA)[0])

    def test_quoted_value(self):
        self.assertFalse(self.failing({}))
        self.assertTrue(self.failing({'data/limits.json': '{"pro": {"disk": 64}}'}))
        self.assertTrue(self.failing({'data/limits.json': '{"pro": {}}'}))
        self.assertFalse(self.failing({'docs/a.md': '专业版磁盘最大 {{ limits.pro["disk"] }} TB。\n'}))

    def test_new_page_quoting_a_wrong_value(self):
        change = {'docs/z.md': '专业版磁盘最大 {limits.pro.sizes[1]} TB。\n'}
        _, hints = self.compare(self.FILES, change, [self.RULE], **self.EXTRA)
        self.assertEqual([h['raw'] for h in hints], ['2 TB'])

    def test_bad_settings(self):
        for bad in ({'x': 'data/none.json'}, {'x': '../a.json'}, {'x': 'docs/a.md'}, ['x'], {'x': 1}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.compare(self.FILES, {}, [self.RULE], **dict(self.EXTRA, variables=bad))


class Vague(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.project = Project(folder.name)

    def after(self, text):
        self.project.replace('docs/database-size.md', DISK, DISK + '\n\n' + text + '\n\n')
        code, out, rows = self.project.check()
        self.project.replace('docs/database-size.md', DISK + '\n\n' + text + '\n\n', DISK)
        return out, [(k, h['raw']) for k, r in rows.items() for h in r['hints']]

    def test_correction_belongs_to_the_sentence_next_to_it(self):
        for text, raw in [
            ('勘误：应为 64 TB。', '64 TB'),
            ('以上数值有误，正确值为 64 TB。', '64 TB'),
            ('香港节点最高只有 20 TB。', '20 TB'),
            ('十二月起容量翻倍。', '未写明新数值'),
            ('本页内容已过期，请以定价页为准。', '未写明新数值'),
        ]:
            with self.subTest(text=text):
                self.assertEqual(self.after(text)[1], [('rule-1', raw)])

    def test_english_correction_blocks(self):
        self.project.replace('docs/database-size.md', DISK, DISK + '\n\nCorrection: it should be 64 TB.\n\n')
        self.assertEqual(self.project.check()[0], 1)

    def test_ordinary_remarks(self):
        for text in (
            '在控制台可以看到已用空间，例如 12 TB。',
            '磁盘低于 5 TB 时会发邮件。',
            '2023 年时这一上限是 30 TB。',
            '也就是说，最多 60000 GB。',
            '企业版最高 500 TB。',
            '旧的文档链接已失效。',
            '该上限没有调整。',
        ):
            with self.subTest(text=text):
                self.assertEqual(self.after(text)[1], [])

    def test_a_correction_stays_in_the_report(self):
        text = (
            (FIXTURE / 'docs/database-size.md')
            .read_text(encoding='utf8')
            .replace(DISK, DISK + '\n\n勘误：应为 64 TB。\n\n')
        )
        self.project.write('docs/database-size.md', text, both=True)
        _, _, rows = self.project.check()
        self.assertEqual([h['lifecycle'] for h in rows['rule-1']['hints']], ['persistent'])

    def test_what_was_not_understood_is_listed(self):
        self.project.write('docs/new.md', '它的上限是 80 TB。\n\n欢迎使用。\n')
        code, out, _ = self.project.check()
        self.assertEqual(code, 0)
        self.assertIn('程序未能判断的语句（1 条', out)
        self.assertIn('它的上限是 80 TB', out)

    def test_pictures_are_counted(self):
        self.project.write('docs/new.md', '![a](a.png)\n<img src="b.png">\n')
        self.assertIn('2 张图片', self.project.check()[1])


if __name__ == '__main__':
    unittest.main()
