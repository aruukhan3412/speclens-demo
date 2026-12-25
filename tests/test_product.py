"""Lifecycle, evidence import and cross-plan attribution."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))  # so that one file can be run alone
from cases import FIXTURE, ROOT, prepare
from test_context import after, note
from test_checker import run

sys.path.insert(0, str(ROOT/'tools/speclens'))
import docs_ci as ci
from draft import compile_draft


class Product(unittest.TestCase):
    def test_persistent_until_cleared(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp)/'a', Path(tmp)/'b'
            prepare(a,b,[after('请注意。\n\n该上限已提升至 64 TB')])
            identifiers = set()
            for base, state in [(a,'introduced'),(None,'observed'),(b,'persistent')]:
                row = ci.compare(b,base)[0]
                self.assertTrue(ci.failing(row))
                finding, = row['context']
                self.assertEqual(finding['lifecycle'], state)
                identifiers.add(finding['fingerprint'])
            self.assertEqual(len(identifiers),1)
            row = ci.compare(a,b)[0]
            self.assertFalse(ci.failing(row))
            self.assertEqual(row['history'][0]['lifecycle'],'cleared')
            (a/'docs/database-size.md').unlink()
            self.assertEqual(ci.compare(a,b)[0]['history'][0]['lifecycle'],'unverified')

    def test_distinguish_metrics(self):
        for edit in [note('专业版流量现为 250 GB，免费版现为 5 GB。'),
                     note('免费版流量现为 5 GB，专业版流量现为 250 GB。'),
                     note('专业版流量现为 250 GB，磁盘现为 60 TB。'),
                     after('该上限仍为 60 TB，剩余容量为 10 TB'),
                     after('如果该上限改为 80 TB，则另行通知'),
                     after('该上限未改为 64 TB'), note('注：优惠活动已终止。')]:
            with self.subTest(edit=edit):
                self.assertEqual(run([edit],strict=True)[0],'pass')
        for edit, expected in [(note('专业版流量现为 310 GB，磁盘现为 60 TB。'),'rule-3'),
                               (after('Pro storage is capped at 72 TB'),'rule-1'),
                               (after('该上限已提升至七十二 TB'),'rule-1'),
                               (after('本条已撤销'),'rule-1')]:
            got, _, files = run([edit])
            self.assertEqual(got, 'block')
            self.assertEqual([r['id'] for r in json.loads(files['report.json']) if r['blocking']], [expected])

    def test_draft_roundtrip_and_rejections(self):
        packet = json.loads((ROOT/'skills/speclens/example.json').read_text(encoding='utf8'))
        config = compile_draft(FIXTURE,packet)
        with tempfile.TemporaryDirectory() as tmp:
            a,b = Path(tmp)/'a',Path(tmp)/'b'
            prepare(a,b,[('disk-types','60 TB','70 TB')])
            for root in a,b:
                (root/'speclens.json').write_text(json.dumps(config),encoding='utf8')
            self.assertFalse(ci.failing(ci.compare(a)[0]))
            self.assertTrue(ci.failing(ci.compare(b,a)[0]))
        for change in [dict(value=61),dict(unit='GB'),dict(quote='invented'),
                       dict(scope={'product':'云舟数据库','plan':'free'}),
                       dict(binding_checked=False),dict(exact=False)]:
            bad=copy.deepcopy(packet)
            bad['items'][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                compile_draft(FIXTURE,bad)

    def test_unseen_wording_and_future_effective_dates(self):
        for expected, statements in [
            ('pass', ['目前已用 12 TB', '本套餐最多可用 60 TB，已用 12 TB', '截至今天还剩 32 TB',
                      '最大磁盘仍为 60 TB，申请扩容需提交工单', '本套餐的可用余额为 10 TB',
                      '本条仍有效，旧下载链接已失效']),
            ('block', ['该上限已提高到 90 TB', '专业版磁盘限额为 70 TB', 'The Pro storage limit is 72 TB']),
            ('warn', ['该上限将于 2099 年提升至 80 TB'])]:
            for text in statements:
                with self.subTest(text=text):
                    self.assertEqual(run([after(text)])[0], expected)
