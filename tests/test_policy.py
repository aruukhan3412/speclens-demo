"""Approved values, reasons for changing them, and trial mode."""
import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))  # so that one file can be run alone
from cases import ROOT, prepare, sync

LINKS = {'rule-1': 'pro-storage', 'rule-3': 'pro-traffic', 'rule-5': 'pro-backup'}
TABLE = [dict(id='pro-storage', name='专业版最大磁盘', value=60, unit='TB', owner='产品负责人', reason='首次登记'),
         dict(id='pro-traffic', name='专业版每月流量', value=250, unit='GB', owner='产品负责人', reason='首次登记'),
         dict(id='pro-backup', name='专业版备份保留', value=7, unit='天', owner='产品负责人', reason='首次登记')]


def table(**changes):
    rows = [dict(x) for x in TABLE]
    rows[0].update(changes)
    return rows


def run(edits=(), before=TABLE, after=TABLE, links=LINKS, old_links=LINKS, mode=None, old_mode=None, base=True, extra=None, raw=None):
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        prepare(t/'base', t/'candidate', list(edits))
        for side, rows, link, m in (('base', before, old_links, old_mode), ('candidate', after, links, mode)):
            f = t/side/'speclens.json'
            data = json.loads(f.read_text(encoding='utf8'))
            for rule in data['rules']:
                if rule['id'] in link:
                    rule['policy'] = link[rule['id']]
            if m:
                data['mode'] = m
            if extra and side == 'candidate':
                data['rules'].append(extra)
            f.write_text(json.dumps(data, ensure_ascii=False), encoding='utf8')
            if rows is not None:
                (t/side/'policies.json').write_text(raw if raw and side == 'candidate' else json.dumps(dict(schema=1, policies=rows), ensure_ascii=False), encoding='utf8')
        args = [sys.executable, '-B', str(ROOT/'tools/speclens/docs_ci.py'), '--root', str(t/'candidate'), '--out', str(t/'out')]
        if base:
            args += ['--base', str(t/'base')]
        p = subprocess.run(args, cwd=t, capture_output=True, encoding='utf8', env=dict(os.environ, GITHUB_ACTIONS='true', PYTHONIOENCODING='utf8'))
        if p.returncode == 2:
            return 'input', p.stderr, {}
        if p.returncode not in (0, 1):
            raise AssertionError(p.stderr)
        files = {f.name: f.read_text(encoding='utf8') for f in (t/'out').iterdir()}
        return 'block' if p.returncode else 'warn' if '⚠️' in files['report.md'] else 'pass', p.stdout, files


def everywhere(new):
    return [(f, '60 TB', new) for f, *_ in sync]


class Policy(unittest.TestCase):
    def test_unchanged_documents_pass(self):
        self.assertEqual(run()[0], 'pass')
        self.assertEqual(run(base=False)[0], 'pass')
        self.assertEqual(run(everywhere('60000 GB'), base=False)[0], 'pass')

    def test_all_documents_wrong_together(self):
        for value in ('80 TB', '50 TB', '60 TiB'):
            for base in (True, False):
                with self.subTest(value=value, base=base):
                    got, out, files = run(everywhere(value), base=base)
                    self.assertEqual(got, 'block')
                    for name in ('report.md', 'report.html'):
                        self.assertIn('与标准值', files[name], name)
                    row = next(r for r in json.loads(files['report.json']) if r['id'] == 'rule-1')
                    self.assertEqual(len(row['policy']['pending']), 3)
                    self.assertIn('标准值为 60 TB', out)
        # Without an approved value the same edit still passes, as before.
        self.assertEqual(run(everywhere('80 TB'), before=None, after=None, links={}, old_links={})[0], 'pass')

    def test_the_wrong_page_is_named(self):
        got, _, files = run(everywhere('80 TB')[:2])
        self.assertEqual(got, 'block')
        self.assertEqual(files['report.md'].count('**与标准值不符**'), 2)
        self.assertIn('与标准值一致', files['report.md'])
        self.assertNotIn('遗漏更新', files['report.md'])

    def test_approved_change(self):
        new = table(value=80, reason='专业版扩容')
        got, out, files = run(everywhere('80 TB'), after=new)
        self.assertEqual(got, 'warn')
        self.assertIn('3 / 3 已更新', out)
        self.assertIn('专业版扩容', files['report.html'])
        got, out, _ = run(everywhere('80 TB')[:1], after=new)
        self.assertEqual(got, 'block')
        self.assertIn('1 / 3 已更新', out)
        self.assertEqual(run(after=new)[0], 'block')

    def test_change_needs_a_new_reason(self):
        for reason in ('', '首次登记', '  首次登记 '):
            with self.subTest(reason=reason):
                got, out, _ = run(everywhere('80 TB'), after=table(value=80, reason=reason))
                self.assertEqual(got, 'block')
                self.assertIn('未在 reason 中写明', out)
        self.assertEqual(run(after=table(value=60000, unit='GB'))[0], 'pass')

    def test_policy_cannot_be_dropped_or_swapped_quietly(self):
        rest = {k: v for k, v in LINKS.items() if k != 'rule-1'}
        self.assertEqual(run(everywhere('80 TB'), links=rest)[0], 'block')
        self.assertEqual(run(everywhere('80 TB'), links={}, after=None)[0], 'block')
        self.assertEqual(run(after=TABLE[1:])[0], 'input')
        other = TABLE + [dict(TABLE[0], id='other', value=80)]
        self.assertEqual(run(everywhere('80 TB'), after=other, links=dict(LINKS, **{'rule-1': 'other'}))[0], 'block')

    def test_first_registration(self):
        self.assertEqual(run(before=None, old_links={})[0], 'pass')
        self.assertEqual(run(before=None, old_links={}, after=table(value=64))[0], 'block')

    def test_other_checks_still_apply(self):
        self.assertEqual(run([('faq', '专业版每月', '专业版每天')])[0], 'block')
        self.assertEqual(run([('database-size', '60 TB。', '60 TB。\n\n该上限已提升至 64 TB。')])[0], 'block')

    def test_a_single_page_can_be_checked(self):
        rule = dict(id='price', scope='每月价格 · 专业版', policy='pro-price',
                    sources=[dict(file='docs/pricing.md', line='| 每月价格 | {_} 元 | {value} 元 |', unit='元', column='专业版')])
        price = TABLE + [dict(id='pro-price', name='专业版月费', value=99, unit='元', reason='首次登记')]
        self.assertEqual(run(after=price, extra=rule)[0], 'pass')
        self.assertEqual(run([('pricing', '99 元', '89 元')], after=price, extra=rule)[0], 'block')
        self.assertEqual(run(extra={k: v for k, v in rule.items() if k != 'policy'})[0], 'input')

    def test_bad_files(self):
        for raw in ('{', '[]', '{"schema":1}', '{"schema":2,"policies":[]}', '{"schema":1,"policies":[1]}',
                    json.dumps(dict(schema=1, policies=table(value='60'))), json.dumps(dict(schema=1, policies=table(value=-1))),
                    json.dumps(dict(schema=1, policies=table(value=True))), json.dumps(dict(schema=1, policies=table(unit=''))),
                    json.dumps(dict(schema=1, policies=table(unit='天'))), json.dumps(dict(schema=1, policies=TABLE*2)),
                    json.dumps(dict(schema=1, policies=table(approved=True))), '{"schema":1,"policies":[],"policies":[]}',
                    json.dumps(dict(schema=1, policies=table())).replace('60', 'NaN')):
            with self.subTest(raw=raw[:60]):
                self.assertEqual(run(raw=raw)[0], 'input')

    def test_text_is_escaped(self):
        _, out, files = run(everywhere('80 TB'), after=table(value=80, reason='<script>x</script>\n::error::y | z', name='A|B<b>'))
        self.assertNotIn('<script>', files['report.html'] + files['report.md'])
        self.assertFalse([x for x in out.splitlines() if x.startswith('::error::')])


class Trial(unittest.TestCase):
    def test_reports_without_blocking(self):
        got, out, files = run(everywhere('80 TB'), mode='trial', old_mode='trial')
        self.assertEqual(got, 'warn')
        self.assertIn('试运行模式', files['report.html'])
        self.assertNotIn('::error', out)
        self.assertFalse(json.loads(files['coverage.json'])['enforced'])
        self.assertTrue(any(r['blocking'] for r in json.loads(files['report.json'])))
        self.assertEqual(run(mode='trial', old_mode='trial')[0], 'pass')

    def test_a_change_cannot_switch_off_its_own_check(self):
        self.assertEqual(run(everywhere('80 TB'), mode='trial')[0], 'block')
        self.assertEqual(run(everywhere('80 TB'), old_mode='trial')[0], 'block')
        self.assertEqual(run(mode='trial')[0], 'block')  # 关闭检查须写明原因

    def test_input_errors_are_still_errors(self):
        self.assertEqual(run(raw='{', mode='trial', old_mode='trial')[0], 'input')

    def test_a_page_that_agrees_with_the_approved_value_is_not_marked_as_an_error(self):
        result, out, _ = run([('pricing', '60 TB', '80 TB')])
        marks = [x for x in out.splitlines() if x.startswith('::')]
        self.assertEqual(result, 'block')
        self.assertTrue([x for x in marks if x.startswith('::error file=docs/pricing.md')])
        self.assertFalse([x for x in marks if x.startswith('::error') and '与标准值一致' in x])



def one_rule(edits=(), now=None, before=None, change=None):
    """rule-1 with its own trial mark in the earlier and in the new version. `change` may alter the new settings."""
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        prepare(t/'base', t/'candidate', list(edits))
        for side, mark in (('base', before), ('candidate', now)):
            f = t/side/'speclens.json'
            data = json.loads(f.read_text(encoding='utf8'))
            if mark is not None:
                data['rules'][0]['trial'] = mark
            if side == 'candidate' and change:
                change(data)
            f.write_text(json.dumps(data, ensure_ascii=False), encoding='utf8')
        args = [sys.executable, '-B', str(ROOT/'tools/speclens/docs_ci.py'), '--root', str(t/'candidate'), '--base', str(t/'base'), '--out', str(t/'out')]
        p = subprocess.run(args, cwd=t, capture_output=True, encoding='utf8', env=dict(os.environ, GITHUB_ACTIONS='true', PYTHONIOENCODING='utf8'))
        files = {f.name: f.read_text(encoding='utf8') for f in (t/'out').iterdir()} if p.returncode != 2 else {}
        return p.returncode, p.stdout + p.stderr, files


class OneRuleOnTrial(unittest.TestCase):
    wrong = [(sync[0][0], '60 TB', '80 TB')]

    def test_a_rule_on_trial_reports_and_does_not_block(self):
        self.assertEqual(one_rule(self.wrong)[0], 1)
        code, out, files = one_rule(self.wrong, now=True, before=True)
        self.assertEqual(code, 0, out)
        self.assertIn('试用规则', files['report.md'])
        self.assertIn('80 TB', files['report.md'])
        self.assertIn('试用规则', files['report.html'])
        self.assertIn('::warning file=', out)
        self.assertNotIn('::error', out)
        self.assertEqual(json.loads(files['coverage.json'])['trial_rules'], ['rule-1'])

    def test_other_rules_still_block(self):
        self.assertEqual(one_rule(self.wrong + [(sync[0][0], '250 GB', '300 GB')], now=True, before=True)[0], 1)

    def test_a_change_cannot_put_an_active_rule_on_trial_to_pass(self):
        code, out, _ = one_rule(self.wrong, now=True)
        self.assertEqual(code, 1)
        self.assertIn('改为试用', out)
        self.assertEqual(one_rule(now=True)[0], 1)  # 须写明原因
        reason = lambda d: d.update(approvals=[dict(rule='检查设置', reason='误报太多，先观察')])
        self.assertEqual(one_rule(now=True, change=reason)[0], 0)
        self.assertEqual(one_rule(self.wrong, now=True, change=reason)[0], 1)  # 本次仍按原规则拦截

    def test_renaming_does_not_help(self):
        rename = lambda d: d['rules'][0].update(id='other', replaces='rule-1')
        code, out, _ = one_rule(self.wrong, now=True, change=rename)
        self.assertEqual(code, 1, out)

    def test_ending_the_trial_blocks_at_once(self):
        self.assertEqual(one_rule(now=False, before=True)[0], 0)
        self.assertEqual(one_rule(self.wrong, before=True)[0], 1)

    def test_a_new_rule_can_start_on_trial(self):
        def add(d):
            d['rules'].append(dict(d['rules'][0], id='fresh', trial=True))
        code, _, files = one_rule(change=add)
        self.assertEqual(code, 0)
        self.assertIn('fresh', json.loads(files['coverage.json'])['trial_rules'])

    def test_the_mark_is_true_or_false(self):
        self.assertEqual(one_rule(now='yes')[0], 2)


if __name__ == '__main__':
    unittest.main()
