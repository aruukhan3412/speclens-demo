"""The AI step with a stand-in for the network: no key and no cost."""

import contextlib
import http.client
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools/ai_hint'))
import ai_hint

KEY = 'test-key-that-must-not-appear'
FAQ = '专业版支持随时降级，剩余费用按天退还。'
PRICING = '专业版一经购买不支持退款。'


def hint(*places, problem='退款说法不一致', suggestion='先确认哪个是对的'):
    return dict(problem=problem, suggestion=suggestion, places=[dict(file=f, quote=q) for f, q in places])


REAL = hint(('docs/faq.md', FAQ), ('docs/pricing.md', PRICING))


class Hints(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base, self.root = Path(folder.name) / 'base', Path(folder.name) / 'candidate'
        for side in (self.base, self.root):
            shutil.copytree(ROOT / 'tests/fixture', side)
        self.write('docs/pricing.md', PRICING, self.base)
        self.write('docs/pricing.md', PRICING)
        self.write('docs/faq.md', FAQ)

    def write(self, name, text, side=None):
        with open((side or self.root) / name, 'a', encoding='utf8') as f:
            f.write(f'\n\n{text}\n')

    def run_it(self, hints=(), key=KEY, stop='stop', error=None, old=(), pr=True, blank=0, code=0):
        self.calls = []

        def send(url, body, headers, method='POST', tries=3, until=None):
            self.calls.append((method, url, body, headers))
            if 'deepseek' in url:
                if error:
                    raise error
                text = json.dumps(dict(hints=list(hints)), ensure_ascii=False)
                if len(self.asked()) <= blank:
                    text = '   '
                message = dict(content=text, reasoning_content='…')
                return dict(choices=[dict(finish_reason=stop, message=message)], usage={})
            return list(old) if method == 'GET' else {}

        env = dict(SPECLENS_AI_STEPS='none', DEEPSEEK_API_KEY=key, GITHUB_REPOSITORY='a/b', GITHUB_TOKEN='t', PR_NUMBER='7' if pr else '')
        out = io.StringIO()
        with mock.patch.object(ai_hint, 'send', send), mock.patch.dict(os.environ, env), contextlib.redirect_stdout(out):
            os.environ.pop('GITHUB_STEP_SUMMARY', None)
            with mock.patch.object(sys, 'argv', ['x', '--root', str(self.root), '--base', str(self.base)]):
                self.assertEqual(ai_hint.main(), code)
        self.assertNotIn(KEY, out.getvalue())
        return out.getvalue()

    def asked(self):
        return [c for c in self.calls if 'deepseek' in c[1]]

    def posted(self):
        return [c for c in self.calls if c[0] in ('POST', 'PATCH') and 'deepseek' not in c[1]]

    def test_a_real_contradiction_is_posted_with_its_lines(self):
        out = self.run_it([REAL])
        line = (self.root / 'docs/faq.md').read_text(encoding='utf8').splitlines().index(FAQ) + 1
        self.assertIn(f'docs/faq.md 第 {line} 行', out)
        self.assertIn('本次改动带来', out)
        self.assertEqual([c[0] for c in self.posted()], ['POST'])
        self.assertNotIn(KEY, json.dumps(self.posted()))

    def test_an_invented_quotation_is_dropped(self):
        out = self.run_it([hint(('docs/faq.md', FAQ), ('docs/pricing.md', '专业版可以全额退款。'))])
        self.assertIn('没有发现规则以外的矛盾', out)
        self.assertIn('另有 1 条', out)

    def test_an_unknown_file_or_a_single_place_is_dropped(self):
        for bad in (hint(('docs/none.md', FAQ), ('docs/faq.md', FAQ)), hint(('docs/faq.md', FAQ), ('docs/faq.md', FAQ))):
            self.assertIn('没有发现规则以外的矛盾', self.run_it([bad]))

    def test_registered_sentences_are_left_to_the_rules(self):
        lines = {n: (self.root / n).read_text(encoding='utf8').splitlines() for n in ('docs/faq.md', 'docs/pricing.md')}
        pair = [(n, next(x for x in ls if '流量' in x and '250' in x)) for n, ls in lines.items()]
        self.assertIn('没有发现规则以外的矛盾', self.run_it([hint(*pair)]))

    def test_hints_covered_by_rules_do_not_push_others_out(self):
        lines = {n: (self.root / n).read_text(encoding='utf8').splitlines() for n in ('docs/faq.md', 'docs/pricing.md')}
        pair = [(n, next(x for x in ls if '流量' in x and '250' in x)) for n, ls in lines.items()]
        self.assertIn('退款说法不一致', self.run_it([hint(*pair)] * 12 + [REAL]))
        self.assertIn(f'最多 {ai_hint.MAX_ASKED} 处', self.asked()[0][2]['messages'][1]['content'])

    def test_a_long_list_says_how_many_are_left_out(self):
        out = self.run_it([REAL] * 13)
        self.assertEqual(out.count('- 建议'), 10)
        self.assertIn('还有 3 处没有列出', out)

    def test_registered_sentences_of_different_rules_are_shown(self):
        pages = {n: (self.root / n).read_text(encoding='utf8').splitlines() for n in ('docs/faq.md', 'docs/backup.md')}
        traffic = next(x for x in pages['docs/faq.md'] if '250' in x)
        backup = next(x for x in pages['docs/backup.md'] if '168' in x)
        self.assertIn('退款说法不一致', self.run_it([hint(('docs/faq.md', traffic), ('docs/backup.md', backup))]))

    def test_an_ignored_sentence_is_not_reported_again(self):
        config = json.loads((self.root / 'speclens.json').read_text(encoding='utf8'))
        config['ignore'] = [dict(file='docs/faq.md', text=FAQ, reason='已确认')]
        (self.root / 'speclens.json').write_text(json.dumps(config), encoding='utf8')
        self.assertIn('没有发现规则以外的矛盾', self.run_it([REAL]))

    def test_an_older_contradiction_is_marked(self):
        self.write('docs/faq.md', FAQ, self.base)
        self.write('docs/backup.md', '备份可以手动下载。')
        out = self.run_it([REAL])
        self.assertIn('原来就有', out)
        self.assertEqual((out.count('<details>'), out.count('</details>')), (1, 1))

    def test_model_text_cannot_mention_link_or_format(self):
        out = self.run_it([dict(REAL, problem='@someone <img src=x> [点这里](https://evil.example/a)\n# 标题')])
        for bad in ('@someone', '<img', 'evil.example', '\n# '):
            self.assertNotIn(bad, out)
        self.assertIn('\\[点这里\\]', out)

    def test_the_comment_is_rewritten_not_repeated(self):
        mine = dict(id=5, body=ai_hint.MARK + ' old', user=dict(login='github-actions[bot]'))
        fake = dict(id=4, body=ai_hint.MARK + ' old', user=dict(login='someone'))
        self.run_it([REAL], old=[fake, mine])
        self.assertEqual([(c[0], c[1][-10:]) for c in self.posted()], [('PATCH', 'comments/5')])

    def test_no_key_and_no_change_cost_nothing(self):
        self.assertIn('还没有设置 API key', self.run_it(key=''))
        self.assertEqual((self.asked(), self.posted()), ([], []))
        shutil.rmtree(self.root)
        shutil.copytree(self.base, self.root)
        self.assertIn('文档没有变化', self.run_it())
        self.assertEqual(self.asked(), [])

    def test_failures_are_reported_and_never_fail_the_run(self):
        mine = dict(id=5, body=ai_hint.MARK, user=dict(login='github-actions[bot]'))
        wrong = urllib.error.HTTPError('https://api.deepseek.com', 401, 'x', {}, None)
        self.assertIn('API key 无效', self.run_it(error=wrong, old=[mine]))
        self.assertEqual([c[0] for c in self.posted()], ['PATCH'])
        self.assertIn('没有完成检查', self.posted()[0][2]['body'])
        self.assertIn('没有答完', self.run_it(stop='length'))
        self.assertIn('没有给出完整回答', self.run_it(stop='content_filter'))
        for bad in (dict(problem='x'), 'x', dict(REAL, problem=3), dict(REAL, places=None)):
            self.assertIn('格式不对', self.run_it([bad]))
        empty = urllib.error.HTTPError('https://api.deepseek.com', 402, 'x', {}, None)
        self.assertIn('余额不足', self.run_it(error=empty))

    def test_an_unfinished_check_is_always_shown_in_the_pull_request(self):
        cases = [dict(error=urllib.error.URLError('x')), dict(error=RuntimeError('SECRET')), dict(stop='length'), dict(blank=2)]
        for case in cases:
            out = self.run_it(**case)
            self.assertIn('::warning::', out)
            self.assertNotIn('SECRET', out)
            self.assertEqual([c[0] for c in self.posted()], ['POST'], case)
            self.assertIn('没有完成检查', self.posted()[0][2]['body'])
            self.assertNotIn('没有发现', self.posted()[0][2]['body'])
        self.assertNotIn('::warning::', self.run_it([]))

    def test_comments_of_deleted_accounts_are_passed_over(self):
        self.run_it([REAL], old=[dict(id=1, body=None, user=None), dict(id=2, body=ai_hint.MARK, user=None)])
        self.assertEqual([c[0] for c in self.posted()], ['POST'])

    def test_a_comment_that_cannot_be_written_is_mentioned(self):
        for error in (http.client.IncompleteRead(b''), urllib.error.URLError('x'), AttributeError('x')):
            with mock.patch.object(ai_hint, 'comment', side_effect=error):
                self.assertIn('没能写进合并请求', self.run_it([REAL], code=1))
                self.assertIn('没有完成检查', self.run_it(stop='length', code=1))
                self.run_it(key='')  # nothing to tell, so no red mark

    def test_a_blank_answer_is_asked_again_once(self):
        self.assertIn('本次改动带来', self.run_it([REAL], blank=1))
        self.assertIn('格式不对', self.run_it([REAL], blank=2))
        self.assertEqual(len(self.asked()), 2)

    def test_links_out_of_the_project_are_not_read(self):
        secret = self.root.parent / 'secret.md'
        secret.write_text('SECRET', encoding='utf8')
        (self.root / 'docs/link.md').symlink_to(secret)
        config = json.loads((self.root / 'speclens.json').read_text(encoding='utf8'))
        config['rules'][0]['sources'][0]['file'] = '../secret.md'
        (self.root / 'speclens.json').write_text(json.dumps(config), encoding='utf8')
        self.run_it([])
        self.assertNotIn('SECRET', json.dumps(self.asked()[0][2]))

    def test_pages_the_rule_check_scans_are_sent(self):
        config = json.loads((self.root / 'speclens.json').read_text(encoding='utf8'))
        config['scan'] = ['blog/**/*.md']
        config['rules'][0]['sources'].append(dict(file='help/a.md', line='x', unit='x'))
        (self.root / 'speclens.json').write_text(json.dumps(config), encoding='utf8')
        for name in ('blog/b.md', 'help/a.md', 'help/c.mdx', 'docs/node_modules/d.md', 'docs/.x/e.md', 'other/f.md'):
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_text('内容', encoding='utf8')
        extra = set(ai_hint.documents(self.root)) - set(ai_hint.documents(self.base))
        self.assertEqual(extra, {'blog/b.md', 'help/a.md', 'help/c.mdx'})

    def test_a_new_page_is_sent_once(self):
        self.write('docs/new.md', '全新的一页。')
        self.run_it([])
        text = self.asked()[0][2]['messages'][1]['content']
        self.assertEqual(text.count('全新的一页'), 1)
        self.assertIn('新增 docs/new.md', text)

    def test_a_changed_page_that_is_too_long_is_named(self):
        self.write('docs/long.md', '字' * 130_000)
        self.assertIn('`docs/long.md` 因篇幅太长没有检查', self.run_it([]))
        self.write('docs/faq.md', FAQ, self.base)
        self.assertIn('这次改动的文档太长', self.run_it([]))
        self.assertEqual((self.asked(), [c[0] for c in self.posted()]), ([], ['POST']))

    def test_a_service_that_only_keeps_the_line_open_is_given_up(self):
        class Slow:
            __enter__ = lambda self: self
            __exit__ = lambda self, *_: None

            def read1(self, _):
                now[0] += 60
                return b'\n'

        now = [0]
        with (
            mock.patch.object(ai_hint.urllib.request, 'urlopen', lambda *_, **__: Slow()),
            mock.patch.object(ai_hint.time, 'monotonic', lambda: now[0]),
            self.assertRaisesRegex(ai_hint.Unfinished, '超时'),
        ):
            ai_hint.ask('x', KEY, 'm')
        self.assertLess(now[0], 1200)  # the time limit of the workflow

    def test_a_file_name_cannot_leave_its_code_span(self):
        self.assertEqual(ai_hint.code('docs/a\n\n@someone `x`.md'), "`docs/a @someone 'x'.md`")

    def test_changed_pages_are_sent_first_when_there_is_too_much(self):
        docs = {'a.md': 'x' * 60, 'b.md': 'y' * 60}
        self.assertEqual(ai_hint.choose(docs, {'a.md': 'x' * 60, 'b.md': 'old'}, 100), (['b.md'], ['a.md']))


if __name__ == '__main__':
    unittest.main()
