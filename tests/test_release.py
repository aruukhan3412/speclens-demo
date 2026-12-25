"""Behaviour added in 1.0: persistent findings, confirmations, ignore list and the wide-net detector."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools/speclens'))
import documents
import mentions

FIXTURE = ROOT / 'tests/fixture'
PRICE = dict(
    id='rule-6',
    scope='每月价格 · 专业版',
    policy='pro-price',
    sources=[dict(file='docs/pricing.md', line='| 每月价格 | {_} 元 | {value} 元 |', unit='元', column='专业版')],
)
TABLE = dict(schema=1, policies=[dict(id='pro-price', name='专业版每月价格', value=99, unit='元', reason='首次登记')])
DISK = '专业版最大磁盘为 60 TB。'
LONGER = '专业版最大磁盘为约 60 TB。'


class Project:
    """A base and a candidate copy of the fixture that can be edited separately."""

    def __init__(self, folder):
        self.top = Path(folder)
        self.sides = self.top / 'base', self.top / 'candidate'
        for side in self.sides:
            shutil.copytree(FIXTURE, side)
            config = json.loads((side / 'speclens.json').read_text(encoding='utf8'))
            config['rules'].append(PRICE)
            (side / 'speclens.json').write_text(json.dumps(config), encoding='utf8')
            (side / 'policies.json').write_text(json.dumps(TABLE), encoding='utf8')
        self.runs = 0

    def write(self, name, text, both=False):
        for side in self.sides if both else self.sides[1:]:
            (side / name).parent.mkdir(parents=True, exist_ok=True)
            (side / name).write_text(text, encoding='utf8')

    def replace(self, name, old, new):
        path = self.sides[1] / name
        text = path.read_text(encoding='utf8')
        assert old in text, (name, old)
        path.write_text(text.replace(old, new), encoding='utf8')

    def config(self, edit, both=False):
        for side in self.sides if both else self.sides[1:]:
            data = json.loads((side / 'speclens.json').read_text(encoding='utf8'))
            edit(data)
            (side / 'speclens.json').write_text(json.dumps(data), encoding='utf8')

    def check(self, base=True):
        self.runs += 1
        out = self.top / f'out{self.runs}'
        args = [sys.executable, '-B', str(ROOT / 'tools/speclens/docs_ci.py'), '--root', str(self.sides[1])]
        args += ['--out', str(out)] + (['--base', str(self.sides[0])] if base else [])
        env = dict(os.environ, PYTHONIOENCODING='utf8', GITHUB_ACTIONS='true')
        done = subprocess.run(args, capture_output=True, encoding='utf8', env=env)
        rows = json.loads((out / 'report.json').read_text(encoding='utf8')) if out.exists() else []
        return done.returncode, done.stdout + done.stderr, {r['id']: r for r in rows}


class Release(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.project = Project(folder.name)

    def hints(self, rows):
        return [(r, h['raw'], h['lifecycle']) for r, row in rows.items() for h in row['hints']]

    def test_contradiction_is_reported_until_resolved(self):
        self.project.write('docs/upgrade.md', DISK.replace('60', '64'))
        self.assertEqual(self.hints(self.project.check()[2]), [('rule-1', '64 TB', 'introduced')])
        self.assertEqual(self.hints(self.project.check(base=False)[2]), [('rule-1', '64 TB', 'observed')])
        self.project.write('docs/upgrade.md', DISK.replace('60', '64'), both=True)
        code, text, rows = self.project.check()
        self.assertEqual((code, self.hints(rows)), (0, [('rule-1', '64 TB', 'persistent')]))
        self.assertIn('此前已存在', text)

    def test_ignore_needs_the_exact_sentence(self):
        text = DISK.replace('60', '64')
        self.project.write('docs/upgrade.md', text)
        entry = dict(file='docs/upgrade.md', text=text, reason='旧活动页')
        self.project.config(lambda d: d.update(ignore=[entry]))
        self.assertEqual(self.hints(self.project.check()[2]), [])
        self.project.write('docs/upgrade.md', DISK.replace('60', '70'))
        code, text, rows = self.project.check()
        self.assertEqual(self.hints(rows), [('rule-1', '70 TB', 'introduced')])
        self.assertIn('ignore 中已失效的语句', text)

    def test_table_rule_is_compared_with_prose(self):
        for text in ('专业版每月价格为 129 元。', '专业版只要 129 元/月。', 'Pro costs ¥129 per month.'):
            with self.subTest(text=text):
                self.project.write('docs/buy.md', text)
                self.assertEqual([h[0] for h in self.hints(self.project.check()[2])], ['rule-6'])
        for text in ('专业版 ¥99/月。', '专业版按年付费为 999 元。', '专业版流量超出后每 GB 收取 0.5 元。'):
            with self.subTest(text=text):
                self.project.write('docs/buy.md', text)
                self.assertEqual(self.hints(self.project.check()[2]), [])

    def test_correct_summary_sentence_is_silent(self):
        self.project.write('docs/plans.md', '专业版：60 TB 磁盘、250 GB 流量、备份保留 7 天，每月 99 元。')
        self.assertEqual(self.hints(self.project.check()[2]), [])

    def new_wording(self):
        self.project.replace('docs/database-size.md', DISK, LONGER)

        def edit(d):
            source = next(s for s in d['rules'][0]['sources'] if s['file'] == 'docs/database-size.md')
            source['line'] = source['line'].replace('为 {value}', '为约 {value}')

        self.project.config(edit)

    def approve(self, rule, both=False):
        self.project.config(lambda d: d.update(approvals=[dict(rule=rule, reason='负责人已确认')]), both)

    def test_new_wording_can_be_confirmed_in_the_same_change(self):
        self.new_wording()
        code, text, _ = self.project.check()
        self.assertEqual(code, 1)
        self.assertIn('approvals', text)
        self.approve('rule-1')
        code, text, rows = self.project.check()
        self.assertEqual((code, rows['rule-1']['approved']), (0, '负责人已确认'))
        self.assertIn('已写明原因，尚未审核', text)
        self.assertEqual(self.coverage()['awaiting_review'], ['rule-1'])

    def test_confirmation_never_covers_wrong_numbers(self):
        self.new_wording()
        self.approve('rule-1')
        self.project.replace('docs/database-size.md', '60 TB', '64 TB')
        code, text, rows = self.project.check()
        self.assertEqual((code, rows['rule-1']['approved']), (1, None))
        self.assertIn('approvals 未生效', text)

    def test_confirmation_never_covers_the_same_wrong_number_everywhere(self):
        self.new_wording()
        self.approve('rule-1')
        for name in ('database-size', 'disk-types', 'pricing'):
            self.project.replace(f'docs/{name}.md', '60 TB', '64 TB')
        self.assertEqual(self.project.check()[0], 1)

    def test_old_confirmation_does_not_cover_a_later_change(self):
        self.approve('rule-1', both=True)
        self.new_wording()
        self.assertEqual(self.project.check()[0], 1)

    def test_rule_can_be_retired_or_unlinked(self):
        self.project.config(lambda d: d.update(rules=[r for r in d['rules'] if r['id'] != 'rule-4']))
        self.assertEqual(self.project.check()[0], 1)
        self.approve('rule-4')
        self.assertEqual(self.project.check()[0], 0)

    def mode(self, before, now):
        for side, value in zip(self.project.sides, (before, now)):
            data = json.loads((side / 'speclens.json').read_text(encoding='utf8'))
            (side / 'speclens.json').write_text(json.dumps(dict(data, mode=value)), encoding='utf8')

    def coverage(self):
        out = self.project.top / f'out{self.project.runs}/coverage.json'
        return json.loads(out.read_text(encoding='utf8'))

    def test_the_check_cannot_be_switched_off_without_a_reason(self):
        for before, now in (('standard', 'trial'), ('strict', 'trial'), ('strict', 'standard')):
            with self.subTest(before=before, now=now):
                self.project.config(lambda d: d.pop('approvals', None))
                self.mode(before, now)
                code, text, _ = self.project.check()
                self.assertEqual((code, self.coverage()['result']), (1, 'blocked'))
                self.assertIn('::error file=speclens.json', text)
                self.assertIn('❌ **检查设置的改动需要写明原因**', text)
                self.approve('检查设置')
                code, text, _ = self.project.check()
                self.assertEqual((code, self.coverage()['result']), (0, 'warning'))
                self.assertIn('程序不核实是否有人批准', text)
                self.assertIn('| 检查设置 | 检查设置或程序有改动 | 负责人已确认 |', text)
                self.assertIn('::warning file=speclens.json', text)
                self.assertEqual(self.coverage()['awaiting_review'], ['检查设置'])
                page = self.project.top / f'out{self.project.runs}/report.html'
                self.assertIn('程序不核实是否有人批准', page.read_text(encoding='utf8'))
                self.assertNotIn('未生效', text)

    def test_a_reason_without_a_change_to_the_settings_has_no_effect(self):
        self.approve('检查设置')
        code, text, _ = self.project.check()
        self.assertEqual((code, self.coverage()['awaiting_review']), (0, []))
        self.assertIn('approvals 未生效：检查设置', text)

    def test_raising_or_keeping_the_mode_needs_no_reason(self):
        for before, now in (('trial', 'standard'), ('standard', 'strict'), ('trial', 'trial'), ('strict', 'strict')):
            with self.subTest(before=before, now=now):
                self.mode(before, now)
                self.assertEqual((self.project.check()[0], self.coverage()['unconfirmed']), (0, []))

    def test_a_reason_for_settings_never_covers_wrong_numbers(self):
        self.mode('standard', 'trial')
        self.approve('检查设置')
        self.project.replace('docs/disk-types.md', '60 TB', '64 TB')
        self.assertEqual(self.project.check()[0], 1)

    def test_an_old_reason_for_settings_does_not_cover_a_later_change(self):
        self.approve('检查设置', both=True)
        self.mode('standard', 'trial')
        self.assertEqual(self.project.check()[0], 1)

    def test_strict_mode_holds_every_change_that_weakens_the_check(self):
        entry = dict(file='docs/x.md', text='专业版磁盘上限为 90 TB。', reason='x')
        cases = dict(
            ignore=lambda: self.project.config(lambda d: d.update(ignore=[entry])),
            scan=lambda: self.project.config(lambda d: d.update(scan=[])),
            plans=lambda: self.project.config(lambda d: d.update(plans={'pro': ['专业版']})),
            program=lambda: self.project.write('tools/speclens/docs_ci.py', '# changed'),
            workflow=lambda: self.project.write('.github/workflows/speclens.yml', 'on: push'),
            hints=lambda: self.project.write('tools/ai_hint/ai_hint.py', '# changed'),
        )
        setup = dict(scan=['blog/*.md'], plans={'pro': ['专业版', 'Pro 版']})
        for mode, expected in (('strict', 1), ('standard', 0)):
            for name, weaken in cases.items():
                with self.subTest(mode=mode, case=name), tempfile.TemporaryDirectory() as folder:
                    self.project = Project(folder)
                    self.project.config(lambda d: d.update(setup), both=True)
                    self.mode(mode, mode)
                    self.assertEqual(self.project.check()[0], 0)
                    weaken()
                    self.assertEqual(self.project.check()[0], expected)
                    self.assertTrue(self.coverage()['loosened'] or self.coverage()['guarded_changes'])
                    self.approve('检查设置')
                    self.assertEqual(self.project.check()[0], 0)

    def test_two_changes_that_pass_alone_are_caught_together(self):
        """One pull request raises the limit everywhere, another registers a new page with the old limit."""

        def raise_limit():
            for name in ('database-size', 'disk-types', 'pricing'):
                self.project.replace(f'docs/{name}.md', '60 TB', '64 TB')

        def new_page():
            self.project.write('docs/upgrade.md', '升级后，专业版磁盘可达 60 TB。')
            source = dict(file='docs/upgrade.md', line='升级后，专业版磁盘可达 {value} TB。', unit='TB')
            self.project.config(lambda d: d['rules'][0]['sources'].append(source))

        for change in (raise_limit, new_page):
            with self.subTest(change=change.__name__), tempfile.TemporaryDirectory() as folder:
                self.project = Project(folder)
                change()
                self.assertEqual(self.project.check()[0], 0)
        with tempfile.TemporaryDirectory() as folder:
            self.project = Project(folder)
            raise_limit()  # merged first, so it is the new base
            shutil.rmtree(self.project.sides[0])
            shutil.copytree(self.project.sides[1], self.project.sides[0])
            new_page()
            code, text, rows = self.project.check()
            self.assertEqual((code, rows['rule-1']['current']['state']), (1, 'conflict'))
            self.assertIn('docs/upgrade.md', text)

    def rebind(self, value, reason):
        """Point the price rule at another approved value."""
        table = json.loads(json.dumps(TABLE))
        table['policies'].append(dict(id='other', name='新价格', value=value, unit='元', reason=reason))
        self.project.write('policies.json', json.dumps(table))
        self.project.config(lambda d: next(r for r in d['rules'] if r['id'] == 'rule-6').update(policy='other'))

    def test_moving_to_another_approved_value(self):
        self.rebind(99, '首次登记')
        self.assertEqual(self.project.check()[0], 1)
        self.approve('rule-6')
        self.assertEqual(self.project.check()[0], 0)

    def test_moving_to_a_different_approved_value(self):
        self.project.replace('docs/pricing.md', '99 元', '129 元')
        self.rebind(129, '首次登记')
        self.approve('rule-6')
        self.assertEqual(self.project.check()[0], 1)  # the reason was only copied
        self.rebind(129, '2027 年调价')
        self.assertEqual(self.project.check()[0], 0)

    def test_moving_to_an_approved_value_the_page_does_not_give(self):
        self.rebind(129, '2027 年调价')
        self.approve('rule-6')
        self.assertEqual(self.project.check()[0], 1)

    def test_rule_with_a_new_id_keeps_its_history(self):
        def rename(d):
            rule = next(r for r in d['rules'] if r['id'] == 'rule-1')
            rule.update(id='disk', replaces='rule-1')

        self.project.config(rename)
        code, _, rows = self.project.check()
        self.assertEqual((code, rows['disk']['before']['state']), (0, 'match'))
        self.assertNotIn('rule-1', rows)
        self.project.replace('docs/database-size.md', '60 TB', '64 TB')
        code, _, rows = self.project.check()
        self.assertEqual((code, rows['disk']['status']), (1, 'contract_changed'))

    def test_repaired_conflict_is_named(self):
        wrong = (FIXTURE / 'docs/database-size.md').read_text(encoding='utf8').replace('60 TB', '64 TB')
        (self.project.sides[0] / 'docs/database-size.md').write_text(wrong, encoding='utf8')
        self.assertEqual(self.project.check()[2]['rule-1']['status'], 'aligned')

    def test_confirmations_are_validated(self):
        for bad in ([dict(rule='rule-1')], [dict(rule='rule-1', reason=' ')], 'rule-1', [dict(rule=1, reason='x')]):
            with self.subTest(bad=bad):
                self.project.config(lambda d, bad=bad: d.update(approvals=bad))
                self.assertEqual(self.project.check()[0], 2)

    def test_scan_adds_folders_and_gaps_are_stated(self):
        self.project.write('blog/launch.md', DISK.replace('60', '64'))
        code, text, rows = self.project.check()
        self.assertEqual(self.hints(rows), [])
        self.assertIn('扫描范围以外的文档：blog/launch.md', text)
        self.project.config(lambda d: d.update(scan=['blog/**/*.md']))
        self.assertEqual(self.hints(self.project.check()[2]), [('rule-1', '64 TB', 'introduced')])

    def test_changed_checker_is_flagged(self):
        self.project.write('.github/workflows/speclens.yml', 'jobs: {}')
        self.assertIn('检查程序或流程有改动', self.project.check()[1])

    def test_harmless_rewrites_do_not_block(self):
        for name, old, new in [
            ('docs/pricing.md', '7 天', '7 日'),
            ('docs/pricing.md', '99 元', '¥99'),
            ('docs/database-size.md', DISK, '专业版最大磁盘为 60 TB，约可存 1500 万张照片。'),
            ('docs/database-size.md', DISK, '专业版最大磁盘为 60 TB，新建时默认 100 GB。'),
        ]:
            with self.subTest(new=new):
                self.project.replace(name, old, new)
                self.assertEqual(self.project.check()[0], 0)
                self.project.replace(name, new, old)

    def test_similar_changes_that_matter_still_block(self):
        for name, old, new in [
            ('docs/pricing.md', '7 天', '8 日'),
            ('docs/pricing.md', '99 元', '¥89'),
            ('docs/pricing.md', '99 元', '$99'),
            ('docs/database-size.md', DISK, '专业版最大磁盘为 60 TB 左右。'),
            ('docs/database-size.md', DISK, '专业版最大磁盘为 50 TB，新建时默认 60 TB。'),
            ('docs/database-size.md', DISK, '专业版最大磁盘为 60 TB，现调整至 64 TB。'),
        ]:
            with self.subTest(new=new):
                self.project.replace(name, old, new)
                self.assertEqual(self.project.check()[0], 1)
                self.project.replace(name, new, old)


class Mentions(unittest.TestCase):
    def claims(self, text):
        found = mentions.Vocabulary().claims(list(documents.visible(text)))
        return [(c['topic'], c['plan'], c['raw']) for c in found]

    def test_layouts_and_languages(self):
        for text, expected in [
            ('| 套餐 | 最大磁盘 |\n| --- | --- |\n| 专业版 | 64 TB |', ('storage', 'pro', '64 TB')),
            (
                '<table>\n<tr><th>项目</th><th>专业版</th></tr>\n<tr><td>最大磁盘</td><td>64 TB</td></tr>\n</table>',
                ('storage', 'pro', '64 TB'),
            ),
            ('<Card\n  plan="专业版"\n  storage="64 TB"\n/>', ('storage', 'pro', '64 TB')),
            ('專業版磁碟上限為 64 TB。', ('storage', 'pro', '64 TB')),
            ('The Pro plan supports up to 64 TB of disk.', ('storage', 'pro', '64 TB')),
            ('# 专业版\n\n磁盘空间：70 TB', ('storage', 'pro', '70 TB')),
            ('专业版权益：\n\n- 磁盘空间 70 TB', ('storage', 'pro', '70 TB')),
        ]:
            with self.subTest(text=text):
                self.assertEqual(self.claims(text), [expected])

    def test_each_amount_keeps_its_own_topic(self):
        self.assertEqual(
            self.claims('专业版：60 TB 磁盘、250 GB 流量、备份保留 7 天，每月 99 元。'),
            [
                ('storage', 'pro', '60 TB'),
                ('traffic', 'pro', '250 GB'),
                ('backup', 'pro', '7 天'),
                ('price', 'pro', '99 元'),
            ],
        )

    def test_other_quantities_are_left_alone(self):
        for text in (
            '专业版磁盘吞吐为 500 MB/s。',
            '专业版磁盘每次扩容 10 GB。',
            '专业版磁盘剩余 5 GB 时会发送告警。',
            '专业版恢复备份通常需要 30 分钟。',
            '专业版每 12 小时自动备份一次。',
            '专业版单次导入文件最大 100 GB。',
            '2025 年时专业版磁盘上限曾为 40 TB。',
            '专业版短信费用为每条 0.05 元。',
        ):
            with self.subTest(text=text):
                self.assertEqual(self.claims(text), [])


if __name__ == '__main__':
    unittest.main()
