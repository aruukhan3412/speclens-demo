"""How amounts may be written, and where they may be registered."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools/speclens'))
import docs_ci
import units
from contracts import contracts
from draft import compile_draft


def write(folder, files, rules, **extra):
    for name, text in files.items():
        if text is not None:
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).write_text(text, encoding='utf8')
    policies = extra.pop('policies', None)
    (folder / 'speclens.json').write_text(json.dumps(dict(schema=1, rules=rules, **extra)), encoding='utf8')
    if policies:
        (folder / 'policies.json').write_text(json.dumps(dict(schema=1, policies=policies)), encoding='utf8')


class Case(unittest.TestCase):
    def compare(self, before, after, rules, **extra):
        with tempfile.TemporaryDirectory() as tmp:
            base, candidate = Path(tmp) / 'a', Path(tmp) / 'b'
            write(base, before, rules, **extra)
            write(candidate, {**before, **after}, rules, **extra)
            rows = docs_ci.compare(candidate, base)
            hints = docs_ci.hints(candidate, base, rows, contracts(candidate), [])
            return rows[0], hints

    def pair(self, line, unit, old, new, scope='额度 · 专业版'):
        files = {f'docs/{n}.md': line.replace('{value}', old) + '\n' for n in 'xy'}
        rule = dict(id='r', scope=scope, sources=[dict(file=f, line=line, unit=unit) for f in files])
        row, _ = self.compare(files, {'docs/x.md': line.replace('{value}', new) + '\n'}, [rule])
        return row


class Amounts(Case):
    def check(self, line, unit, old, different=(), same=()):
        for texts, expected in ((different, True), (same, False)):
            for new in texts:
                with self.subTest(old=old, new=new):
                    self.assertEqual(docs_ci.failing(self.pair(line, unit, old, new)), expected)

    def test_counts(self):
        self.check(
            'Pro allows {value} requests',
            'requests',
            '10',
            '10k,10K,10 thousand,10 million,10M,10bn,10 hundred,10 dozen,10+,10-20,~10,10x,10%,10.5,100,20'.split(','),
            ['10', '10.0', '１０'],
        )
        self.check('Pro allows {value} requests', 'requests', '1,000', ['1M', '1'], ['1000', '1k', '1 thousand'])
        self.check(
            '专业版每月 {value} 次请求',
            '次',
            '10',
            '10万,10 万,10千,10亿,10 百万,10多,10余,10几,近10,数10,约10,10至20,第10,20'.split(','),
            ['10'],
        )
        self.check('专业版每月 {value} 次请求', '次', '100000', ['10', '1 万', '10 亿'], ['10 万', '10万', '100 千'])

    def test_money(self):
        self.check(
            'Pro costs ${value} per month',
            'USD',
            '20',
            ['$20'.replace('$', '') + 'k', '20 million', '20-30', '20+', '0.20'],
            ['20', '20.00'],
        )
        for new in ('€20', 'S$20', 'HK$20', 'from $20', '20%', '$20–$30'):
            files = {f'docs/{n}.md': 'Pro costs $20 per month\n' for n in 'xy'}
            rule = dict(
                id='r',
                scope='Price · Pro',
                sources=[dict(file=f, line='Pro costs ${value} per month', unit='$') for f in files],
            )
            with self.subTest(new=new):
                row, _ = self.compare(files, {'docs/x.md': f'Pro costs {new} per month\n'}, [rule])
                self.assertTrue(docs_ci.failing(row))
        self.check(
            '专业版每月 {value}', '元', '99 元'.split()[0], ['99 万元', '99 美元', '99 元起', '99 港元', '99-199 元']
        )
        self.check('专业版每月 {value} 元', '元', '99', ['9.9', '990'], ['99.00'])

    def test_sizes_and_times(self):
        self.check('专业版磁盘为 {value} TB', 'TB', '60', ['600', '6'], ['60.0'])
        self.assertEqual(units.measure('太字节'), units.measure('TB'))
        self.assertEqual(units.measure('万次'), ('次', 10000))
        self.assertEqual(units.measure('万元'), ('CNY', 10000))
        self.assertEqual(units.measure('USD/GB'), ('USD/GB', 1))

    def test_a_wrong_multiplier_stays_visible_and_fails_the_approved_value(self):
        line = '专业版每月 {value} 次请求'
        wrong = {'docs/x.md': '专业版每月 10 万次请求\n', 'docs/y.md': '专业版每月 10 次请求\n'}
        rule = dict(id='r', scope='请求 · 专业版', sources=[dict(file=f, line=line, unit='次') for f in wrong])
        self.assertTrue(docs_ci.failing(self.compare(wrong, {}, [rule])[0]))
        both = dict.fromkeys(wrong, '专业版每月 10 万次请求\n')
        policy = [dict(id='p', name='请求', value=10, unit='次', reason='x')]
        row, _ = self.compare(both, {}, [dict(rule, policy='p')], policies=policy)
        self.assertTrue(docs_ci.failing(row))
        self.assertEqual(row['current']['evidence'][0]['raw'], '10 万次')

    def test_approved_value_may_use_another_name_for_the_unit(self):
        for line, unit, value, other in [
            ('专业版每月 {value} 元', '元', 99, '¥'),
            ('Pro costs ${value}', 'USD', 20, '$'),
            ('专业版每月 {value} 万次', '万次', 100000, '次'),
            ('专业版每月 {value} 万次', '次', 10, '万次'),
            ('专业版备份保留 {value} 天', '天', 1, '周'),
        ]:
            shown = {'万次': '10', '次': '10', '天': '7'}.get(unit, str(value))
            files = {'docs/x.md': line.replace('{value}', shown) + '\n'}
            rule = dict(id='r', scope='x', policy='p', sources=[dict(file='docs/x.md', line=line, unit=unit)])
            policy = [dict(id='p', name='x', value=value, unit=other, reason='x')]
            with self.subTest(unit=unit, other=other):
                self.assertFalse(docs_ci.failing(self.compare(files, {}, [rule], policies=policy)[0]))

    def test_nearby_correction_of_a_count(self):
        line = '专业版最多 {value} 个项目'
        files = {f'docs/{n}.md': '专业版最多 10 个项目。\n' for n in 'xy'}
        rule = dict(id='r', scope='项目数 · 专业版', sources=[dict(file=f, line=line, unit='个') for f in files])
        for note, expected in [
            ('该上限已提升至 20 个项目。', True),
            ('该上限现为 10 万个项目。', True),
            ('该上限仍为 10 个项目。', False),
            ('该上限已包含 5 个模板。', False),
        ]:
            with self.subTest(note=note):
                row, _ = self.compare(files, {'docs/x.md': files['docs/x.md'] + '\n' + note + '\n'}, [rule])
                self.assertEqual(docs_ci.failing(row), expected)

    def test_new_pages_with_counts(self):
        line = '专业版最多 {value} 个项目'
        files = {f'docs/{n}.md': '专业版最多 10 个项目\n' for n in 'xy'}
        rule = dict(
            id='r',
            scope='项目数 · 专业版',
            terms=['项目', 'project'],
            sources=[dict(file=f, line=line, unit='个') for f in files],
        )
        for text, expected in [
            ('专业版最多 10 万个项目', 1),
            ('Pro supports 10k projects', 1),
            ('专业版可建十五个项目', 1),
            ('专业版不限项目数', 1),
            ('专业版可建十个项目', 0),
            ('专业版每个项目最多 5 个分支', 0),
            ('专业版已有 3000 个项目上线', 0),
        ]:
            with self.subTest(text=text):
                self.assertEqual(len(self.compare(files, {'docs/z.md': text + '\n'}, [rule])[1]), expected)

    def test_new_pages_in_english(self):
        line = 'Pro includes {value} GB of storage'
        files = {f'docs/{n}.md': 'Pro includes 100 GB of storage\n' for n in 'xy'}
        rule = dict(id='r', scope='Storage · Pro', sources=[dict(file=f, line=line, unit='GB') for f in files])
        for text, expected in [
            ('Pro gives you half a terabyte of storage.', 1),
            ('Pro gives you up to 500 gigabytes of storage.', 1),
            ('Pro comes with a 200-GB disk.', 1),
            ('Pro gives you 100 gigabytes of storage.', 0),
            ('On Pro, each bucket is limited to 50 GB of storage.', 0),
        ]:
            with self.subTest(text=text):
                self.assertEqual(len(self.compare(files, {'docs/z.md': text + '\n'}, [rule])[1]), expected)


class Wording(Case):
    """Phrases that were once missed, or wrongly stopped."""

    def judge(self, line, unit, value, blocked=(), allowed=()):
        files = {f'docs/{n}.md': line.replace('{value}', value) + '\n' for n in 'xy'}
        rule = dict(id='r', scope='额度', sources=[dict(file=f, line=line, unit=unit) for f in files])
        for texts, expected in ((blocked, True), (allowed, False)):
            for text in texts:
                with self.subTest(text=text):
                    row, _ = self.compare(files, {'docs/x.md': text + '\n'}, [rule])
                    self.assertEqual(docs_ci.failing(row), expected)

    def test_change_of_meaning(self):
        self.judge(
            'Pro has 5 TB of traffic every month and {value} GB of disk every month',
            'GB',
            '10',
            ['Pro has 5 TB of traffic every year and 10 GB of disk every year'],
            ['Pro has 5 TB of traffic each month and 10 GB of disk per month'],
        )
        self.judge(
            '专业版最短合同期为 {value} 个月', '个月', '12', ['专业版最长合同期为 12 个月', '专业版最短合同期为一年半']
        )
        self.judge(
            'Pro has a term of {value} months',
            'months',
            '12',
            ['Pro has a term of 2 years'],
            ['Pro has a term of one year'],
        )
        self.judge('购买后 {value} 天内可以退款', '天', '14', ['购买后 14 天后可以退款'], ['购买后两周内可以退款'])
        self.judge(
            'Refunds are possible within {value} days of purchase',
            'days',
            '14',
            ['Refunds are possible after 14 days of purchase'],
        )
        self.judge('专业版提供 {value} GB 存储空间', 'GB', '500', ['专业版每名成员提供 500 GB 存储空间'])

    def test_equal_amounts_in_other_words(self):
        self.judge(
            '专业版每月回收 {value} 份答卷',
            '份',
            '100000',
            ['专业版每月回收一万份答卷'],
            ['专业版每月回收十万份答卷', '专业版每月回收 10w 份答卷'],
        )
        self.judge('专业版最多 {value} 名成员', '名', '25', ['专业版最多二十名成员'], ['专业版最多二十五名成员'])
        self.judge('数据保留 {value} 天', '天', '365', ['数据保留 2 年', '数据保留 1 个月'], ['数据保留 1 年'])
        self.judge(
            'API accepts {value} requests per minute',
            'requests',
            '600',
            ['API accepts 600 requests/second'],
            ['API accepts 600 requests/minute'],
        )
        self.judge('Uptime target: {value}%', '%', '99.9', ['Uptime target: 99.5 %'], ['Uptime target: 99.90 %'])

    def test_date_of_a_nearby_change(self):
        line = '专业版提供 {value} GB 存储空间'
        sentence = '专业版提供 500 GB 存储空间。'
        self.judge(
            line,
            'GB',
            '500',
            [
                sentence + '自 2025 年 3 月 1 日起，存储上限调整为 800 GB。',
                sentence + '该上限已调整为 800 GB，2025 年 3 月 1 日起生效。',
                sentence + '该上限现为 800 GB。',
            ],
            [
                sentence + '自 2091 年 1 月 1 日起，存储上限调整为 800 GB。',
                sentence + '该上限将调整为 800 GB，2091 年 1 月 1 日起生效。',
                sentence + ' Starting January 1, 2091, this limit changes to 800 GB.',
            ],
        )
        self.judge('最短合同期为 {value} 个月', '个月', '12', allowed=['自 2025 年 3 月 1 日起，最短合同期为 12 个月'])

    def test_statements_on_new_pages(self):
        files = {f'docs/{n}.md': '专业版提供 500 GB 存储空间，最多 25 名成员\n' for n in 'xy'}
        rules = [
            dict(
                id='a',
                scope='存储空间 · 专业版',
                sources=[
                    dict(file=f, line='专业版提供 {value} GB 存储空间，最多 {_} 名成员', unit='GB') for f in files
                ],
            ),
            dict(
                id='b',
                scope='成员 · 专业版',
                sources=[
                    dict(file=f, line='专业版提供 {_} GB 存储空间，最多 {value} 名成员', unit='名') for f in files
                ],
            ),
        ]
        for text, expected in [
            ('- 专业版\n  - 存储空间 300 GB\n', {'a'}),
            ('**专业版**\n\n- 300 GB 存储空间\n- 40 名成员\n', {'a', 'b'}),
            ('### 专业版最多能邀请多少成员？\n\n50 名。\n', {'b'}),
            ('**专业版的存储空间有多大？**\n\n500 GB。\n', set()),
            ('<TabItem label="Pro">\n\n- Storage: 300 GB\n\n</TabItem>\n', {'a'}),
            ('专业版的存储空间没有上限。\n', {'a'}),
            ('Pro has no storage limit.\n', {'a'}),
            ('2023 年时专业版提供 200 GB 存储空间。\n', set()),
        ]:
            with self.subTest(text=text):
                self.assertEqual({h['id'] for h in self.compare(files, {'docs/z.md': text}, rules)[1]}, expected)
        self.assertTrue(self.compare(files, {'docs/z.markdown': '专业版提供 300 GB 存储空间\n'}, rules)[1])

    def test_title_names_the_measure_and_the_plan(self):
        """No `terms` and no `plans`: the title "席位 · 启动版" is enough."""
        files = {f'docs/{n}.md': '启动版最多 10 个席位\n' for n in 'xy'}
        rule = dict(
            id='r',
            scope='席位 · 启动版',
            sources=[dict(file=f, line='启动版最多 {value} 个席位', unit='个') for f in files],
        )
        for text, expected in [
            ('席位：启动版最多可以加 9 个成员席位。', 1),
            ('启动版可以添加 9 个席位。', 1),
            ('启动版最多可以加 10 个成员席位。', 0),
            ('旗舰版可以添加 90 个席位。', 0),
        ]:
            with self.subTest(text=text):
                self.assertEqual(len(self.compare(files, {'docs/z.md': text + '\n'}, [rule])[1]), expected)

    def test_registered_plan_name_that_is_also_a_known_one(self):
        files = {f'docs/{n}.md': 'Business includes 5 TB of storage\n' for n in 'xy'}
        rule = dict(
            id='r',
            scope='Storage · Business',
            sources=[dict(file=f, line='Business includes {value} TB of storage', unit='TB') for f in files],
        )
        _, hints = self.compare(
            files,
            {'docs/z.md': 'The Business plan gives you 8 TB of storage.\n'},
            [rule],
            plans={'business': ['Business', '商务版']},
        )
        self.assertEqual(len(hints), 1)


class SourceFiles(Case):
    CODE = (
        "const free = {\n  size: '1 TB',\n}\n// size: '99 TB',\n/* size: '98 TB',\n   size: '97 TB', */\n"
        "const pro = {\n  size: '16 TB',\n}\n"
    )
    LINE = "size: '{value} TB',"

    def code(self, name, old, new, line=LINE, after='const pro = {'):
        source = dict(file=name, line=line, unit='TB', **({'after': after} if after else {}))
        guide = dict(file='docs/a.md', line='Pro includes {value} TB of disk', unit='TB')
        files = {'docs/a.md': 'Pro includes 16 TB of disk.\n', name: old}
        return self.compare(files, {name: new}, [dict(id='r', scope='Disk · Pro', sources=[guide, source])])

    def test_component(self):
        for new, expected in [
            (self.CODE, False),
            (self.CODE.replace("'16 TB'", '"16 TB"'), False),
            (self.CODE.replace("'1 TB'", "'2 TB'"), False),
            (self.CODE.replace('16', '64'), True),
            (self.CODE.replace("'16 TB'", 'MAX'), True),
            (self.CODE.replace("  size: '16", "  // size: '16"), True),
            (self.CODE.replace('const pro', 'const plus'), True),
            (self.CODE + 'const pro = {\n', True),
        ]:
            with self.subTest(new=new):
                self.assertEqual(docs_ci.failing(self.code('web/p.tsx', self.CODE, new)[0]), expected)

    def test_ambiguous_without_anchor(self):
        self.assertTrue(docs_ci.failing(self.code('web/p.tsx', self.CODE, self.CODE, after=None)[0]))

    def test_other_formats(self):
        for name, text, line in [
            ('web/p.json', '{\n  "disk": 16\n}\n', '"disk": {value}'),
            ('web/p.yaml', '# disk: 99 TB\ndisk: 16 TB\n', 'disk: {value} TB'),
            ('web/p.html', '<!-- <td>99 TB</td> -->\n<td>16 TB</td>\n', '<td>{value} TB</td>'),
            ('web/p.vue', '<!--\n<b>99 TB</b>\n-->\n<b>16 TB</b>\n', '<b>{value} TB</b>'),
        ]:
            with self.subTest(name=name):
                self.assertFalse(docs_ci.failing(self.code(name, text, text, line, None)[0]))
                self.assertTrue(docs_ci.failing(self.code(name, text, text.replace('16', '64'), line, None)[0]))

    def test_code_is_not_searched_for_statements(self):
        _, hints = self.code('docs/p.tsx', self.CODE, self.CODE + '<p>Pro includes 99 TB of disk</p>\n')
        self.assertEqual(hints, [])

    def test_anchor_in_a_document(self):
        page = '## Free\n\nDisk is 1 TB.\n\n## Pro\n\nDisk is 16 TB.\n'
        row, hints = self.code('docs/b.md', page, page, 'Disk is {value} TB', '## Pro')
        self.assertEqual((docs_ci.failing(row), hints), (False, []))
        row, _ = self.code('docs/b.md', page, page.replace('16', '64'), 'Disk is {value} TB', '## Pro')
        self.assertTrue(docs_ci.failing(row))

    def test_bad_settings(self):
        ok = dict(file='docs/a.md', line='x {value} TB', unit='TB')
        for change in (
            dict(file='web/p.py'),
            dict(file='../p.ts'),
            dict(after=''),
            dict(after=[1]),
            dict(line=['x {value} 次', 'x {value} 万次'], unit='次'),
            dict(line='x {value} GB'),
            dict(unit=''),
            dict(unit='GB'),
        ):
            with self.subTest(change=change), self.assertRaises((ValueError, KeyError)):
                docs_ci.validate(dict(id='r', scope='x', sources=[dict(ok, file='docs/b.md'), dict(ok, **change)]))


class Draft(unittest.TestCase):
    def test_rejections(self):
        packet = json.loads((ROOT / 'tests/example.json').read_text(encoding='utf8'))
        fixture = ROOT / 'tests/fixture'
        self.assertTrue(compile_draft(fixture, packet)['rules'])
        first = packet['items'][0]
        for change in (
            dict(quote=first['quote'] + ' {x}'),
            dict(unit='光年'),
            dict(op='le'),
            dict(scope={}),
            dict(metric='?'),
        ):
            bad = json.loads(json.dumps(packet))
            bad['items'][0].update(change)
            with self.subTest(change=change), self.assertRaises((ValueError, KeyError)):
                compile_draft(fixture, bad)
        for edit in (
            lambda p: p['pages'].append(p['pages'][0]),
            lambda p: p.update(items=[]),
            lambda p: p['pages'][0].update(status='partial'),
            lambda p: p['items'].append(p['items'][0]),
        ):
            bad = json.loads(json.dumps(packet))
            edit(bad)
            with self.assertRaises(ValueError):
                compile_draft(fixture, bad)


if __name__ == '__main__':
    unittest.main()
