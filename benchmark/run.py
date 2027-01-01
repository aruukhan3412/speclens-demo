"""Measure the AI hints on real pages that a person has judged. See README.md in this folder.

python benchmark/run.py PAGES --free                  no AI: is the needed text in the questions?
python benchmark/run.py PAGES --steps passes,recheck --runs 3 --pay     uses the DeepSeek account
python benchmark/run.py --score FILE...               compare saved results again, no AI"""

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'tools/ai_hint'))
import ai_hint as ai
import steps

PRICES = 0.3, 1.2  # US dollars for a million tokens, input and output, deepseek-flash at peak hours (December 2026)
NEAR = 3  # lines: the model may quote the sentence next to the one in the list


def pages(root, group):
    found = {p for pattern in group['pages'] for p in Path(root).glob(pattern)}
    return {p.relative_to(root).as_posix(): p.read_text(encoding='utf8') for p in sorted(found)}


def matches(case, places):
    """The hint names both sides of the case."""
    return all(
        any(f == x['file'] and abs(n - x['line']) <= NEAR for f, n, *_ in places for x in side)
        for side in case['sides']
    )


def score(run, data):
    """Every hint is either one of the judged cases or has to be read by a person: it is not counted as wrong."""
    shown, doubted, other = {}, {}, []
    for h in run['hints']:
        cases = [c['id'] for c in data['cases'] if c['group'] == run['group'] and matches(c, h['places'])]
        target = doubted if h.get('note') == steps.DOUBT or h.get('verdict') == steps.WRONG else shown
        for c in cases:
            target.setdefault(c, h.get('verdict'))
        if not cases and target is shown:
            other.append(h['problem'])
    return shown, doubted, other


def cost(run):
    used = run.get('usage', {})
    return (used.get('prompt_tokens', 0) * PRICES[0] + used.get('completion_tokens', 0) * PRICES[1]) / 1e6


def table(runs, data):
    lines = []
    groups = {r['group'] for r in runs}
    numbers = sorted({r['run'] for r in runs})
    for verdict, reviewed, title in (
        (steps.REAL, True, '确实矛盾'),
        (steps.REAL, False, '确实矛盾（待人工复核）'),
        (steps.PARTIAL, True, '没有写全'),
        (steps.WRONG, True, '误报（越少越好）'),
    ):
        cases = [
            c for c in data['cases'] if c['verdict'] == verdict and c['reviewed'] == reviewed and c['group'] in groups
        ]
        if not cases:
            continue
        lines += [
            f'### {title}，共 {len(cases)} 处',
            '',
            '| | ' + ' | '.join(f'第 {n} 次' for n in numbers) + ' |',
            '|---' * (len(numbers) + 1) + '|',
        ]
        totals = dict.fromkeys(numbers, 0)
        for c in cases:
            row = []
            for n in numbers:
                run = next((r for r in runs if r['run'] == n and r['group'] == c['group']), None)
                if not run or run.get('error'):
                    row.append('没有跑完')
                    continue
                shown, doubted, _ = score(run, data)
                totals[n] += c['id'] in shown
                row.append(
                    f'列出 {shown[c["id"]] or ""}'.strip()
                    if c['id'] in shown
                    else '复查没有看出问题'
                    if c['id'] in doubted
                    else '—'
                )
            lines.append(f'| {c["id"]} | ' + ' | '.join(row) + ' |')
        lines += ['| **列出的数量** | ' + ' | '.join(f'**{totals[n]}**' for n in numbers) + ' |', '']
    for r in runs:
        if r.get('error'):
            lines.append(f'- {r["group"]} 第 {r["run"]} 次没有跑完：{r["error"]}')
        elif other := score(r, data)[2]:
            lines += [f'- {r["group"]} 第 {r["run"]} 次，另有 {len(other)} 处不在清单里，需要人工看：'] + [
                f'  - {x}' for x in other
            ]
    used = [sum(r.get('usage', {}).get(k, 0) for r in runs) for k in ('prompt_tokens', 'completion_tokens')]
    lines += ['', f'用量：输入 {used[0]:,}，输出 {used[1]:,} tokens，按高峰价最多约 {sum(map(cost, runs)):.2f} 美元']
    return '\n'.join(lines)


def free(root, data):
    """What can be known without asking: a passage that is not in the question cannot be used by the model."""
    missing = 0
    for group in data['groups']:
        docs = pages(root, group)
        sent, left = ai.choose(docs, docs)
        code = steps.samples({n: docs[n] for n in sent}, sent, ai.MAX_CHARS)
        print(
            f'{group["name"]}：{len(docs)} 页，{sum(map(len, docs.values())):,} 字符，未送出 {len(left)} 页；代码示例 {len(code):,} 字符'
        )
        index = steps.Index(docs)
        for c in (c for c in data['cases'] if c['group'] == group['name']):
            gone = [
                x
                for side in c['sides']
                for x in side
                if x['file'] in docs and steps.locate(x['text'], docs[x['file']]) is None
            ]
            both = [any(steps.flat(x['text']) in steps.flat(code) for x in side) for side in c['sides']]
            hint = dict(problem=c['id'], places={(s[0]['file'], s[0]['line']): s[0]['text'] for s in c['sides']})
            size = len(steps.recheck_question(hint, docs, index, 0))
            missing += len(gone)
            print(
                f'  {c["id"]}：原文{"对不上 " + str(len(gone)) + " 处" if gone else "都在"}；代码示例包含两处：{"是" if all(both) else "否"}；复查材料 {size:,} 字符'
            )
    return int(bool(missing))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        'pages', nargs='?', type=Path, help='clone of the documentation, at the commit named in the data'
    )
    parser.add_argument('--data', type=Path, default=HERE / 'supabase.json')
    parser.add_argument('--steps', default='none')
    parser.add_argument('--effort', default='', help='low, high, or low/high for finding and checking again')
    parser.add_argument('--added', action='store_true', help='leave out the question about all pages at once')
    parser.add_argument('--groups', default='')
    parser.add_argument('--runs', type=int, default=1)
    parser.add_argument('--free', action='store_true')
    parser.add_argument('--pay', action='store_true', help='needed before anything is sent to DeepSeek')
    parser.add_argument('--max-usd', type=float, default=1, help='stop before the next question when this much is used')
    parser.add_argument('--out', type=Path, default=HERE / 'results')
    parser.add_argument('--score', nargs='+', type=Path)
    args = parser.parse_args()
    data = json.loads(args.data.read_text(encoding='utf8'))
    if args.score:
        for f in args.score:
            print(f'## {f.stem}\n\n{table(json.loads(f.read_text(encoding="utf8"))["runs"], data)}\n')
        return 0
    if not args.pages:
        parser.error('name the folder with the documentation')
    if args.free:
        return free(args.pages, data)
    if not args.pay:
        parser.error('this uses the DeepSeek account; add --pay if that is intended')
    key = os.environ.get('DEEPSEEK_API_KEY', '').strip()
    if not key:
        parser.error('DEEPSEEK_API_KEY is not set')
    chosen, model = ai.switches(args.steps), os.environ.get('SPECLENS_AI_MODEL') or ai.MODEL
    wanted = {g for g in args.groups.split(',') if g}
    args.out.mkdir(parents=True, exist_ok=True)
    name = '+'.join(s for s in steps.STEPS if s in chosen) or 'baseline'
    name += '-' + args.effort.replace('/', '-') if args.effort else ''
    file = args.out / f'{datetime.now():%Y%m%d-%H%M%S}-{name}.json'
    runs, spent = [], 0
    for number in range(1, args.runs + 1):
        for group in (g for g in data['groups'] if not wanted or g['name'] in wanted):
            if spent >= args.max_usd:
                runs.append(dict(group=group['name'], run=number, hints=[], error='已到花费上限'))
                continue
            docs = pages(args.pages, group)
            sent, left = ai.choose(docs, docs)
            run = dict(group=group['name'], run=number, left=left)
            try:
                got = ai.inspect(
                    docs, docs, sent, key, model, chosen, effort=ai.efforts(args.effort), whole=not args.added
                )
                hints = [dict(h, places=[[f, n, q] for (f, n), q in h['places'].items()]) for h in got['hints']]
                run |= dict(got, hints=hints)
            except ai.Unfinished as reason:
                run |= dict(error=str(reason), hints=[])
            runs.append(run)
            spent += cost(run)
            # Written after every question: an interrupted test keeps what was paid for.
            result = dict(steps=sorted(chosen), effort=args.effort, model=model, source=data['source'], runs=runs)
            file.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding='utf8')
            print(f'{group["name"]} 第 {number} 次：{run.get("error") or str(len(run["hints"])) + " 条"}', flush=True)
    print(f'\n{table(runs, data)}\n\n已保存：{file}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
