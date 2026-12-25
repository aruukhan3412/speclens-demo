"""Cross-layout, effective-date, price and binding regressions on offline fixtures."""
from datetime import date
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))  # so that one file can be run alone
from cases import ROOT, db, disk, prepare
from test_policy import LINKS, TABLE, run
sys.path.insert(0, str(ROOT/'tools/speclens'))
import docs_ci as ci
import policy
import wording


class CurrentClaims(unittest.TestCase):
    def storage(self, suffix):
        with tempfile.TemporaryDirectory() as tmp:
            base, candidate = Path(tmp)/'old', Path(tmp)/'new'
            prepare(base, candidate, [db(disk + '。' + suffix)])
            return ci.compare(candidate, base)[0]

    def test_same_claim_same_decision(self):
        for layout in ('', '\n\n', '\n\n已使用 10 TB。\n\n', '\n\n注：'):
            for claim in ('自即日起调整为 80 TB', '现为 **80 TB**', '新上限为 80 TB'):
                with self.subTest(layout=layout, claim=claim):
                    row = self.storage(layout + claim)
                    self.assertTrue(ci.failing(row))
                    self.assertEqual(row['status'], 'context_review')

    def test_unrelated_usage_and_examples(self):
        for claim in ('企业版现为 80 TB', '示例：现为 80 TB', '未调整为 80 TB', '调整为 60000 GB'):
            with self.subTest(claim=claim):
                self.assertFalse(ci.failing(self.storage(claim)))

    def test_date_boundary(self):
        for day in (23, 24, 25):
            with patch.object(wording, "date", wraps=date) as clock:
                clock.today.return_value = date(2026, 12, day)
                for stamp in ('自 2026 年 12 月 24 日起', '自2026-12-24起'):
                    with self.subTest(day=day, stamp=stamp):
                        row = self.storage('该上限' + stamp + '提升至 80 TB')
                        self.assertEqual(ci.failing(row), day >= 24)
                        if day < 24:
                            self.assertIn('2026-12-24', row['context'][0]['reason'])

    def test_prices(self):
        with tempfile.TemporaryDirectory() as tmp:
            base, candidate = Path(tmp)/'old', Path(tmp)/'new'
            prepare(base, candidate, [])
            for folder in (base, candidate):
                f = folder/'speclens.json'
                config = json.loads(f.read_text(encoding='utf8'))
                config['rules'].append(dict(id='price', scope='每月价格 · 专业版', policy='monthly',
                    sources=[dict(file='docs/pricing.md', line='| 每月价格 | {_} 元 | {value} 元 |',
                                  unit='元', column='专业版')]))
                f.write_text(json.dumps(config), encoding='utf8')
                (folder/'policies.json').write_text(json.dumps(dict(schema=1, policies=[
                    dict(id='monthly', name='专业版月费', unit='元', value=99)])), encoding='utf8')
            name = 'docs/pricing.md'
            for price, block in [('129 元', True), ('129 RMB', True), ('¥129', True),
                                 ('99 美元', True), ('99 元', False), ('CNY 99', False)]:
                with self.subTest(price=price):
                    text = (base/name).read_text(encoding='utf8') + '\n注：专业版月费现为 ' + price + '。'
                    (candidate/name).write_text(text, encoding='utf8')
                    rows = ci.compare(candidate, base)
                    self.assertEqual([r['id'] for r in rows if ci.failing(r)], ['price'] if block else [])

    def test_same_value_rebinding(self):
        other = TABLE + [dict(TABLE[0], id='copy')]
        status, stdout, files = run(after=other, links=dict(LINKS, **{'rule-1': 'copy'}))
        self.assertEqual(status, 'block')
        self.assertIn('pro-storage → copy', stdout)
        self.assertIn('rule-1', json.loads(files['coverage.json'])['blocking_rules'])

    def test_schema_is_an_integer(self):
        for raw in ('true', '1.0', '1e0', '"1"'):
            with self.assertRaises(ValueError):
                policy.load('{"schema":' + raw + ',"policies":[]}')

    def test_reports_distinguish_warning(self):
        status, _, files = run([('faq', '## 流量用完了怎么办？', '## 仅适用于美国用户')])
        self.assertEqual(status, 'warn')
        for key in ('report.html', 'report.md'):
            self.assertIn('未发现阻断项，仍有提示需要确认', files[key])
            self.assertNotIn('全部通过', files[key])
        self.assertEqual(json.loads(files['coverage.json'])['result'], 'warning')
