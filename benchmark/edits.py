"""How many known contradictions do the AI hints find in real documents? See README.md in this folder.

python benchmark/edits.py PAGES --free            no AI: are all edits in place?
python benchmark/edits.py PAGES --runs 2 --pay    uses the DeepSeek account
python benchmark/edits.py --score FILE            count saved results again, no AI

Each group is one change with ten contradictions and ten harmless edits. Questions, answers and the way of counting
were fixed before the first run."""

import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'tools/ai_hint'))
sys.path.insert(0, str(HERE))
import ai_hint as ai
import run as bench
import steps

BAD, GOOD = '矛盾', '正常'


def change(docs, edits):
    """The documents after the edits, and the lines that every edit touched."""
    docs = dict(docs)
    for e in edits:
        assert docs[e['file']].count(e['old']) == 1, e['id']
        docs[e['file']] = docs[e['file']].replace(e['old'], e['new'])
    lines = {}
    for e in edits:
        first = docs[e['file']][: docs[e['file']].index(e['new'])].count('\n') + 1
        lines[e['id']] = set(range(first, first + e['new'].count('\n') + 1))
    return docs, lines


def quoted(hint, edit, lines):
    """(the hint quotes the edited line, it also quotes another passage)"""
    here = [(f, n) for f, n, _ in hint['places'] if f == edit['file'] and n in lines]
    return bool(here), len({(f, n) for f, n, _ in hint['places']} - set(here)) > 0


def score(data, pages, results):
    for run in results['runs']:
        group = next(g for g in data['groups'] if g['name'] == run['group'])
        edits = [e for e in data['edits'] if e['group'] == run['group']]
        _, lines = change(bench.pages(pages, group), edits)
        run['found'] = {}
        for e in edits:
            hits = []
            for h in run['hints']:
                here, there = quoted(h, e, lines[e['id']])
                if here and (there or e['label'] == GOOD or len(h['places']) > 1):
                    hits.append(h)
            run['found'][e['id']] = [[h.get('verdict') or h.get('note', ''), h['problem']] for h in hits]
    for number in sorted({r['run'] for r in results['runs']}):
        runs = [r for r in results['runs'] if r['run'] == number]
        label = {e['id']: e['label'] for e in data['edits']}
        found = {i: v for r in runs for i, v in r['found'].items()}
        bad = [i for i in found if label[i] == BAD]
        good = [i for i in found if label[i] == GOOD]
        missed = [i for i in bad if not found[i]]
        alarms = [i for i in good if found[i]]
        failed = [r['group'] for r in runs if r.get('error')]
        print(f'第 {number} 遍：矛盾 {len(bad)} 处，漏 {len(missed)} {missed}；正常 {len(good)} 处，误报 {len(alarms)} {alarms}；没有完成 {failed}')
    print('费用最多约 %.2f 美元' % sum(map(bench.cost, results['runs'])))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('pages', type=Path, help='clone of the documentation, at the commit named in edits.json')
    parser.add_argument('--steps', default='passes,samples,calls,recheck', help='the steps that are on by default')
    parser.add_argument('--runs', type=int, default=1)
    parser.add_argument('--first', type=int, default=1, help='number of the first run')
    parser.add_argument('--free', action='store_true')
    parser.add_argument('--pay', action='store_true', help='needed before anything is sent to DeepSeek')
    parser.add_argument('--max-usd', type=float, default=1)
    parser.add_argument('--out', type=Path, default=HERE / 'results')
    parser.add_argument('--score', type=Path)
    parser.add_argument('--data', type=Path, default=HERE / 'edits.json')
    parser.add_argument('--groups', default='')
    args = parser.parse_args()
    data = json.loads(args.data.read_text(encoding='utf8'))
    if args.score:
        score(data, args.pages, json.loads(args.score.read_text(encoding='utf8')))
        return 0
    changes = {}
    for group in (g for g in data['groups'] if not args.groups or g['name'] in args.groups.split(',')):
        base = bench.pages(args.pages, group)
        new, lines = change(base, [e for e in data['edits'] if e['group'] == group['name']])
        changes[group['name']] = base, new
        print(f'{group["name"]}：{len(base)} 页，{sum(map(len, base.values())):,} 字符，{len(lines)} 处改动')
    if args.free:
        return 0
    key = os.environ.get('DEEPSEEK_API_KEY', '').strip()
    if not args.pay or not key:
        parser.error('this uses the DeepSeek account: add --pay and set DEEPSEEK_API_KEY')
    chosen, model = ai.switches(args.steps), os.environ.get('SPECLENS_AI_MODEL') or ai.MODEL
    runs = []

    real = ai.verify

    def verify(hints, docs, *rest):
        kept, dropped = real(hints, docs, *rest)
        for h in hints:
            for p in h['places']:
                if steps.locate(p['quote'], docs.get(p['file'], '')) is None:
                    print('LOST', h['problem'][:80], '|', p['file'], '|', p['quote'][:160], flush=True)
        return kept, dropped

    ai.verify = verify

    def ask(job):
        number, name = job
        if sum(map(bench.cost, runs)) >= args.max_usd:
            return dict(group=name, run=number, hints=[], error='已到花费上限')
        base, new = changes[name]
        try:
            got = ai.inspect(new, base, ai.choose(new, base)[0], key, model, chosen)
            hints = [dict(h, places=[[f, n, q] for (f, n), q in h['places'].items()]) for h in got['hints']]
            run = dict(got, group=name, run=number, hints=hints)
        except ai.Unfinished as reason:
            run = dict(group=name, run=number, hints=[], error=str(reason))
        runs.append(run)
        print(f'{name} 第 {number} 遍：{run.get("error") or str(len(run["hints"])) + " 条"}，{bench.cost(run):.2f} 美元', flush=True)
        return run

    args.out.mkdir(parents=True, exist_ok=True)
    for number in range(args.first, args.first + args.runs):
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(ask, [(number, name) for name in changes]))
    results = dict(steps=sorted(chosen - {steps.VERDICT_FILE}), model=model, source=data['source'], runs=runs)
    file = args.out / f'{datetime.now():%Y%m%d-%H%M%S}-edits.json'
    file.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding='utf8')
    score(data, args.pages, results)
    print(f'已保存：{file}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
