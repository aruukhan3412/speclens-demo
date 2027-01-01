"""The optional AI steps and the benchmark, with a stand-in for the network: no key and no cost."""

import contextlib
import io
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'tools/ai_hint'), str(ROOT / 'benchmark')]
import ai_hint
import run as bench
import steps

A, B, C = '暂停的项目随时都能恢复。', '项目暂停后，一年内可以恢复。', '付费项目不能由用户暂停。'
DOCS = {
    'docs/a.md': f'# 删除项目\n\n介绍删除和暂停的区别。\n\n{A}\n',
    'docs/b.md': f'# 暂停\n\n{B}\n\n## 付费项目\n\n{C}\n',
    'docs/c.md': '# 恢复\n\n恢复暂停的项目时，数据库不能超过 1 GB。\n\n# 主题\n\n界面可以换成深色。\n',
}


def hint(*places, problem='恢复期限不一致'):
    return dict(problem=problem, suggestion='先确认哪个是对的', places=[dict(file=f, quote=q) for f, q in places])


def opinion(verdict='确实矛盾', quote=B, file='docs/b.md', reason='一处不限时间，一处限一年', **more):
    """The answers from which the program draws this verdict."""
    answers = {
        '确实矛盾': dict(differ='无', agree='不能', condition=None, edit='要', harm='有'),
        '没有写全': dict(differ='无', agree='能', condition=None, edit='要', harm='有'),
        '误报': dict(differ='操作', agree='能', condition=None, edit='不要', harm='无'),
    }.get(verdict, {})
    evidence = [dict(file=file, quote=quote)] if quote else []
    return dict(answers, reason=reason, unsure=False, evidence=evidence) | more


ONE, TWO = hint(('docs/a.md', A), ('docs/b.md', B)), hint(('docs/a.md', A), ('docs/b.md', C), problem='能否暂停')


class Steps(unittest.TestCase):
    def inspect(self, chosen, finds, opinions=(), samples=(), docs=DOCS, verdicts=(), fail=()):
        """finds: one list of hints for each question. opinions: answers by turn, or a function of the question."""
        self.sent, lock, turns = [], threading.Lock(), {}

        def send(url, body, headers, method='POST', tries=3, until=None):
            system, text = (m['content'] for m in body['messages'])
            with lock:
                self.sent.append((system, text))
                if system == steps.RECHECK:
                    problem = text.split('\n')[1]
                    turns[problem] = turns.get(problem, -1) + 1
                    answer = opinions[turns[problem]]
                elif system == steps.PAGE:
                    answer = dict(hints=[])
                elif system == steps.SAMPLES:
                    answer = dict(hints=list(samples))
                else:
                    number = sum(s == ai_hint.SYSTEM for s, _ in self.sent) - 1
                    if number in fail:
                        raise TimeoutError
                    answer = dict(hints=list(finds[number]))
            content = json.dumps(answer, ensure_ascii=False)
            return dict(
                choices=[dict(finish_reason='stop', message=dict(content=content))], usage=dict(prompt_tokens=1)
            )

        with mock.patch.object(ai_hint, 'send', send):
            return ai_hint.inspect(docs, {}, sorted(docs), 'k', 'm', set(chosen), verdicts=verdicts)

    def text(self, got):
        return ai_hint.render(got['hints'], got['dropped'], [], 'm', (), got['notices'])

    def test_without_switches_one_question_is_asked_as_before(self):
        got = self.inspect((), [[ONE]])
        self.assertEqual(len(self.sent), 1)
        self.assertNotIn('复查', self.text(got))

    def test_three_passes_keep_what_only_one_found(self):
        got = self.inspect({'passes'}, [[ONE], [ONE, TWO], []])
        self.assertEqual([h['problem'] for h in got['hints']], [ONE['problem'], TWO['problem']])
        self.assertEqual(len({t for _, t in self.sent}), 3)  # another order of pages each time
        self.assertEqual(got['usage']['prompt_tokens'], 3)

    def test_an_unfinished_pass_is_reported_and_the_others_count(self):
        got = self.inspect({'passes'}, [[ONE], [ONE], [ONE]], fail={1})
        self.assertIn('AI 共查 3 次，其中 1 次没有完成', self.text(got))
        with self.assertRaises(ai_hint.Unfinished):
            self.inspect({'passes'}, [], fail={0, 1, 2})

    def test_different_problems_in_one_paragraph_stay_apart(self):
        place = lambda f, *lines: dict(problem=str(lines), new=False, places={(f, n): 'x' for n in lines})
        far = steps.merge([place('a', 1, 20), place('a', 1, 40)])
        self.assertEqual(len(far), 2)
        near = steps.merge([place('a', 1, 20), place('a', 1, 22)])
        self.assertEqual((len(near), len(near[0]['places'])), (1, 3))

    def test_one_amount_against_several_pages_is_one_problem(self):
        place = lambda other, text: dict(problem=text, new=True, places={('g', 9): '请在 7 天内恢复。', other: text})
        one, two = place(('h', 9), '删除后 30 天内可以恢复。'), place(('t', 18), '进入回收站，30 天内可以恢复。')
        self.assertEqual(len(steps.merge([one, two])), 1)
        self.assertEqual(len(steps.merge([one, place(('t', 18), '进入回收站，15 天内可以恢复。')])), 2)
        self.assertEqual(steps.template('请在 7 天内恢复。'), dict(line='请在 {value} 天内恢复。', unit='天'))

    def test_samples_are_compared_in_a_question_of_their_own(self):
        page = '# 签名网址\n\n有效期 1 分钟。\n\n  ```js\n  sign("a.jpg", 60000)\n  ```\n\n  ```swift\n  sign("a.jpg", 60)\n  ```\n'
        docs = dict(DOCS, **{'docs/d.md': page})
        found = hint(('docs/d.md', 'sign("a.jpg", 60000)'), ('docs/d.md', 'sign("a.jpg", 60)'))
        got = self.inspect({'samples'}, [[]], samples=[found], docs=docs)
        self.assertEqual(len(got['hints']), 1)
        text = next(t for s, t in self.sent if s == steps.SAMPLES)
        self.assertIn('语言：swift', text)
        self.assertIn('有效期 1 分钟', text)
        self.inspect({'samples'}, [[]])  # pages without code need no second question
        self.assertEqual(len(self.sent), 1)

    def test_recheck_brings_the_context_and_does_not_mention_votes(self):
        self.inspect({'passes', 'recheck'}, [[ONE], [ONE], [ONE]], [opinion('误报'), opinion('误报')])
        texts = [t for s, t in self.sent if s == steps.RECHECK]
        self.assertEqual(len(texts), 2)
        self.assertNotEqual(*texts)
        for t in texts:
            self.assertIn('数据库不能超过 1 GB', t)  # from a page that the hint does not name
            self.assertNotRegex(t, '[123一二两三] ?[次遍]')

    def test_agreement_decides_and_only_a_person_dismisses(self):
        got = self.inspect({'recheck'}, [[ONE]], [opinion(), opinion()])
        self.assertIn('#### 确实矛盾（1 处）', self.text(got))
        unsure = opinion(unsure=True)
        self.inspect({'recheck'}, [[ONE]], [unsure, unsure])
        self.assertEqual(sum(s == steps.RECHECK for s, _ in self.sent), 1)  # a person has to look anyway
        no = opinion('误报', C, reason='说的不是同一件事')
        text = self.text(self.inspect({'recheck'}, [[ONE]], [no, no]))
        for part in ('#### 待人工确认（1 处）', steps.DOUBT, '说的不是同一件事', C, 'docs/a.md 第 5 行'):
            self.assertIn(part, text)

    def test_disagreement_or_missing_proof_goes_to_a_person(self):
        cases = {
            '复查引用的原文对不上': [opinion('误报', '原文里没有这一句话'), opinion('误报')],
            '复查没有完成': [None, opinion('误报')],
        }
        for note, answers in cases.items():
            with self.subTest(note):
                if '没有完成' in note:
                    with mock.patch.object(steps, 'read_opinion', side_effect=lambda c, f=steps.read_opinion: f(c)):
                        got = self.half(answers)
                else:
                    got = self.inspect({'recheck'}, [[ONE]], answers)
                self.assertEqual(got['hints'][0]['verdict'], '待人工确认')
                self.assertIn(note, self.text(got))

    def test_a_third_opinion_decides_between_two(self):
        no = opinion('误报')
        got = self.inspect({'recheck'}, [[ONE]], [no, opinion(), opinion('没有写全')])
        self.assertEqual(sum(s == steps.RECHECK for s, _ in self.sent), 3)
        self.assertEqual((got['hints'][0]['verdict'], got['hints'][0]['note']), ('没有写全', '三次复查中有两次认为有问题'))
        text = self.text(self.inspect({'recheck'}, [[ONE]], [no, opinion(), no]))
        for part in ('#### 待人工确认（1 处）', '三次复查中只有一次认为有问题', '复查：确实矛盾', '复查：没有看出问题'):
            self.assertIn(part, text)
        self.inspect({'recheck'}, [[ONE]], [opinion('没有写全'), opinion()])
        self.assertEqual(sum(s == steps.RECHECK for s, _ in self.sent), 2)  # both see a problem

    def half(self, answers):
        """The first recheck never gives a usable answer."""
        real = ai_hint.ask

        def ask(text, key, model, system=ai_hint.SYSTEM, parse=ai_hint.read, until=None, effort=''):
            if system == steps.RECHECK and text.index(A) < text.index(B):
                raise ai_hint.Unfinished('超时')
            return real(text, key, model, system, parse, until, effort)

        with mock.patch.object(ai_hint, 'ask', ask):
            return self.inspect({'recheck'}, [[ONE]], [answers[1], answers[1]])

    def test_a_judged_false_alarm_stays_away_until_the_text_changes(self):
        judged = [
            dict(verdict='误报', reason='x', places=[dict(file='docs/a.md', text=A), dict(file='docs/b.md', text=B)])
        ]
        got = self.inspect({'remember'}, [[ONE, TWO]], verdicts=judged)
        self.assertEqual([h['problem'] for h in got['hints']], [TWO['problem']])
        self.assertIn('另有 1 处人工已判断为误报', self.text(got))
        docs = dict(DOCS, **{'docs/b.md': DOCS['docs/b.md'].replace('一年内', '半年内')})
        changed = hint(('docs/a.md', A), ('docs/b.md', B.replace('一年内', '半年内')))
        self.assertEqual(len(self.inspect({'remember'}, [[changed]], docs=docs, verdicts=judged)['hints']), 1)
        real = [dict(judged[0], verdict='确实矛盾')]
        self.assertEqual(len(self.inspect({'remember'}, [[ONE]], verdicts=real)['hints']), 1)
        self.assertEqual(
            len(self.inspect({'remember'}, [[ONE]], verdicts=[1, {}, dict(verdict='误报', places=1)])['hints']), 1
        )

    def test_the_ai_alone_cannot_dismiss_two_different_numbers(self):
        docs = {'docs/a.md': '# 上传\n\n单个文件最大 5 GB。\n', 'docs/b.md': '# 接口\n\n单个文件最大 500 GB。\n'}
        found = hint(('docs/a.md', '单个文件最大 5 GB。'), ('docs/b.md', '单个文件最大 500 GB。'), problem='上限不同')
        no = opinion('误报', '单个文件最大 5 GB。', 'docs/a.md')
        got = self.inspect({'recheck'}, [[found]], [no, no], docs=docs)
        self.assertEqual(got['hints'][0]['verdict'], '待人工确认')
        self.assertIn('程序不允许只凭 AI 排除', self.text(got))
        differ = lambda *q: steps.numbers_differ(dict(places=dict(enumerate(q))))
        self.assertFalse(differ('保留 7 天', '保留 168 小时'))
        self.assertFalse(differ('最大 5 GB', '最大 5000 MB'))
        self.assertFalse(differ('最大 5 GB', '最多 10 天'))
        self.assertTrue(differ('for up to 1 year', 'within 6 months'))

    def test_a_number_found_by_the_ai_becomes_a_rule_only_if_the_program_sees_the_conflict(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name, line in (('a', '单个文件最大 5 GB。'), ('b', '接口的单个文件最大为 500 GB。')):
                (Path(tmp) / f'{name}.md').write_text(f'# 上传\n\n{line}\n', encoding='utf8')
            h = dict(
                problem='上限不同',
                verdict='确实矛盾',
                places={('a.md', 3): '单个文件最大 5 GB。', ('b.md', 3): '接口的单个文件最大为 500 GB。'},
            )
            rule = steps.drafts(tmp, [h])[0]
            self.assertEqual(
                [s['line'] for s in rule['sources']], ['单个文件最大 {value} GB。', '接口的单个文件最大为 {value} GB。']
            )
            self.assertIs(rule['trial'], True)
            self.assertEqual(steps.drafts(tmp, [dict(h, verdict='误报')]), [])
            self.assertIsNone(steps.template('建议不超过 6 MB。单个文件最大 5 GB。'))  # which of the two is meant?
            (Path(tmp) / 'b.md').write_text('没有这句话。', encoding='utf8')
            self.assertEqual(steps.drafts(tmp, [h]), [])

    def test_long_documents_are_filled_with_the_closest_pages_first(self):
        docs = {f'docs/{n:02}.md': f'# 第 {n} 页\n\n' + f'配色主题 {n} 的说明文字。' * 40 for n in range(20)}
        docs['docs/zz.md'] = '# 恢复\n\n' + '恢复已暂停的项目时，数据库不能超过 1 GB。' * 10
        docs['docs/new.md'] = '# 暂停\n\n已暂停的项目随时可以恢复，数据库大小不限。\n'
        base = {n: t for n, t in docs.items() if n != 'docs/new.md'}
        sent, left = ai_hint.choose(docs, base, 3000)
        self.assertEqual(sent[:2], ['docs/new.md', 'docs/zz.md'])
        self.assertTrue(left)
        self.assertEqual(ai_hint.choose(docs, base)[0][1], 'docs/00.md')  # everything fits: nothing changes

    def test_effort_and_size_are_passed_on_and_checked(self):
        self.assertEqual(ai_hint.efforts(''), ('', ''))
        self.assertEqual(ai_hint.efforts('low'), ('low', 'low'))
        self.assertEqual(ai_hint.efforts('low/high'), ('low', 'high'))
        self.assertEqual(ai_hint.budget('60000'), 60000)
        for bad in (lambda: ai_hint.efforts('lots'), lambda: ai_hint.budget('5'), lambda: ai_hint.budget('many')):
            self.assertRaises(ai_hint.Unfinished, bad)

    def test_the_same_question_is_not_paid_for_twice(self):
        with tempfile.TemporaryDirectory() as tmp:
            old, new = Path(tmp) / 'old', Path(tmp) / 'new'
            for side in (old, new):
                (side / 'docs').mkdir(parents=True)
                for name, text in DOCS.items():
                    (side / name).write_text(text, encoding='utf8')
            (new / 'docs/a.md').write_text(DOCS['docs/a.md'] + '新的一句。\n', encoding='utf8')
            calls = []

            def ask(*a, **k):
                calls.append(a)
                return [], {}

            with mock.patch.object(ai_hint, 'ask', ask), contextlib.redirect_stdout(io.StringIO()):
                body = ai_hint.check(new, old, 'k', 'm', dict(STEPS='none'))
                self.assertRaises(ai_hint.Same, ai_hint.check, new, old, 'k', 'm', dict(STEPS='none'), body)
                self.assertEqual(len(calls), 1)
                ai_hint.check(
                    new, old, 'k', 'm', dict(STEPS='none', EFFORT='low'), body
                )  # another setting is another question
                (new / 'docs/a.md').write_text(DOCS['docs/a.md'] + '又改了一句。\n', encoding='utf8')
                ai_hint.check(new, old, 'k', 'm', dict(STEPS='none'), body)
                self.assertEqual(len(calls), 3)

    def test_the_program_draws_the_conclusion(self):
        real = dict(file='docs/c.md', quote='恢复暂停的项目时，数据库不能超过 1 GB。')
        invented = dict(file='docs/c.md', quote='这句话是模型自己编的。')
        for more, verdict in (
            (dict(), '确实矛盾'),
            (dict(condition=invented), '确实矛盾'),  # an explanation that the documents do not contain
            (dict(condition=real), '没有写全'),
            (dict(condition=real, edit='不要'), '误报'),
            (dict(agree='能', harm='无'), '没有写全'),  # a small effect is no reason to hide it
            (dict(agree='能', edit='不要'), '误报'),
            (dict(differ='人', edit='不要'), '误报'),
            (dict(differ='人'), '没有写全'),
            (dict(differ='操作'), '待人工确认'),  # another operation, and still they cannot both be true
            (dict(differ='操作', agree='能'), '没有写全'),
            (dict(unsure=True), '待人工确认'),
        ):
            with self.subTest(more):
                got = steps.read_opinion(json.dumps(opinion(**more)))
                self.assertEqual(steps.judge(got, DOCS), verdict)
        self.assertIsNone(steps.read_opinion(json.dumps(opinion(harm='也许'))))

    def test_the_program_points_at_the_sample_that_stands_out(self):
        page = """# 下载

```python
store.from_('a').download('x.jpg', {'width': 800})
```

```python
store.from_('a').download('x.jpg', {'transform': {'width': 200}})
```

```python
store.from_('b').download('y.jpg', {'transform': {'width': 300, 'height': 2}})
```

# 签名

```js
store.from('a').sign_url('x.jpg', 60000)
```

```swift
store.from("a").signURL("x.jpg", expiresIn: 60)
```

```go
store.from("a").SignUrl("x.jpg", 60*time.Second)
```
"""
        docs = {'docs/e.md': page}
        odd = steps.odd_calls(docs)
        self.assertEqual(len(odd), 2)  # sign_url and signURL are one name, time.Second says its unit
        for h in odd:
            self.assertTrue(all(steps.locate(p['quote'], docs[p['file']]) for p in h['places']))
        fine = page.replace("{'width': 800}", "{'transform': {'width': 800}}").replace('60000', '60')
        self.assertEqual(steps.odd_calls({'docs/e.md': fine}), [])
        got = self.inspect({'calls', 'recheck'}, [[]], [opinion(), opinion()], docs=docs)
        self.assertEqual(len(got['hints']), 2)  # found without the AI, judged by it

    def test_each_changed_page_is_asked_about_alone(self):
        docs = dict(DOCS, **{'docs/long.md': '# 缓存\n\n' + '参数不同也会命中缓存。' * 200})
        self.inspect({'pages'}, [[]], docs=docs)
        alone = [t for s, t in self.sent if s == steps.PAGE]
        self.assertEqual(len(alone), 1)
        self.assertIn('docs/long.md', alone[0])

    def test_what_was_found_is_kept_until_the_text_changes(self):
        first = self.inspect({'remember'}, [[ONE]])
        hidden = ai_hint.pack(first['hints'])
        earlier = ai_hint.unpack('留言' + hidden)
        self.assertEqual([h['problem'] for h in earlier], [ONE['problem']])
        run = lambda docs, chosen: ai_hint.inspect(docs, {}, sorted(docs), 'k', 'm', chosen, earlier=earlier)
        with mock.patch.object(ai_hint, 'ask', lambda *a, **k: ([], {})):
            self.assertEqual(len(run(DOCS, {'remember'})['hints']), 1)  # the AI did not see it this time
            self.assertEqual(
                len(run(dict(DOCS, **{'docs/b.md': '# 暂停\n\n随时可以恢复。\n'}), {'remember'})['hints']), 0
            )
        for bad in ('', ai_hint.FOUND % 'AAAA', ai_hint.FOUND % '%%%'):
            self.assertEqual(ai_hint.unpack(bad), [])

    def test_unknown_switches_are_named(self):
        self.assertEqual(ai_hint.switches(' passes, recheck '), {'passes', 'recheck'})
        self.assertEqual(ai_hint.switches(None), set(steps.STEPS) - {'pages'})
        self.assertEqual(ai_hint.switches('all,pages'), set(steps.STEPS))
        self.assertEqual(ai_hint.switches('none'), set())
        with self.assertRaises(ai_hint.Unfinished):
            ai_hint.switches('pases')

    def test_model_text_cannot_add_markup(self):
        bad = opinion(reason='[点这里](https://x.y) @someone <img src=x>')
        text = self.text(self.inspect({'recheck'}, [[ONE]], [bad, bad]))
        for part in ('https://', '@someone', '<img'):
            self.assertNotIn(part, text)


class Benchmark(unittest.TestCase):
    data = dict(
        groups=[],
        cases=[
            dict(id=i, verdict=v, reviewed=True, group='g', sides=[[dict(file='a', line=n)], [dict(file='b', line=n)]])
            for i, v, n in (('real', '确实矛盾', 10), ('false', '误报', 50))
        ],
    )

    def test_scores_tell_found_doubted_and_unknown_apart(self):
        h = lambda n, v: dict(problem=f'p{n}', verdict=v, places=[['a', n, 'x'], ['b', n + 2, 'x']])
        run = dict(group='g', run=1, hints=[h(10, '确实矛盾'), h(50, '误报'), h(90, '没有写全')])
        shown, doubted, other = bench.score(run, self.data)
        self.assertEqual((list(shown), list(doubted), other), (['real'], ['false'], ['p90']))
        one_side = dict(run, hints=[dict(problem='p', places=[['a', 10, 'x'], ['c', 10, 'x']])])
        self.assertEqual(bench.score(one_side, self.data)[2], ['p'])
        failed = dict(group='g', run=2, hints=[], error='超时')
        self.assertIn('没有跑完', bench.table([run, failed], self.data))

    def test_nothing_is_paid_without_saying_so(self):
        with (
            mock.patch.object(ai_hint, 'send', side_effect=AssertionError),
            mock.patch.object(sys, 'argv', ['run.py', '.']),
        ):
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()) as err:
                bench.main()
        self.assertIn('--pay', err.getvalue())


if __name__ == '__main__':
    unittest.main()
