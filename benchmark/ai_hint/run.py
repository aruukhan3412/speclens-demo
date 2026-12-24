"""Measure the AI hints on changes with known answers.
python run.py ask OUT.json [--cases cases.json] [--times 3]   needs DEEPSEEK_API_KEY
python run.py score RESULT.json [--cases cases.json]"""
import argparse
import json
import os
import shutil
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / 'tools/ai_hint'))
import ai_hint as ai


def project(folder, long=False):
    shutil.copytree(HERE.parents[1] / 'tests/fixture', folder)
    for name in ('docs', 'docs-long')[: 2 if long else 1]:
        shutil.copytree(HERE / name, folder / 'docs', dirs_exist_ok=True)


def one(case, key, model, long=False):
    """The same steps as in a pull request, without the comment."""
    with tempfile.TemporaryDirectory() as tmp:
        base, root = Path(tmp) / 'base', Path(tmp) / 'root'
        project(base, long)
        project(root, long)
        with open(root / case['file'], 'a', encoding='utf8') as f:
            f.write(f'\n{case["text"]}\n')
        old, new = ai.documents(base), ai.documents(root)
        sent, _ = ai.choose(new, old)
        try:
            hints, usage = ai.ask(ai.question(new, old, sent, []), key, model)
        except ai.Skip as reason:
            return dict(id=case['id'], error=str(reason))
        kept, dropped = ai.verify(hints, new, old, ai.patterns(root))
        shown = [dict(problem=h['problem'], places=[[f, q] for (f, _), q in h['places'].items()]) for h in kept]
        return dict(id=case['id'], shown=shown, raw=len(hints), dropped=dropped,
                    tokens=[usage.get('prompt_tokens'), usage.get('completion_tokens')])


def right(case, hint):
    """The hint quotes the changed sentence and the page it contradicts."""
    changed = any(f == case['file'] and ai.flat(q) in ai.flat(case['text']) for f, q in hint['places'])
    other = any(f == case['against'] and ai.flat(q) not in ai.flat(case['text']) for f, q in hint['places'])
    return changed and other


def score(cases, runs):
    for n, run in enumerate(runs, 1):
        got = {r['id']: r for r in run}
        failed = [i for i, r in got.items() if 'error' in r]
        bad = [c for c in cases if c['label'] == '矛盾' and c['id'] not in failed]
        good = [c for c in cases if c['label'] == '正常' and c['id'] not in failed]
        missed = [c['id'] for c in bad if not any(right(c, h) for h in got[c['id']]['shown'])]
        alarms = [c['id'] for c in good if got[c['id']]['shown']]
        extra = sum(not right(c, h) for c in bad for h in got[c['id']]['shown'])
        print(f'第 {n} 次：矛盾 {len(bad)}，漏报 {len(missed)} {missed}；正常 {len(good)}，误报 {len(alarms)} {alarms}；'
              f'矛盾题中的多余提醒 {extra}；没有结果 {len(failed)} {failed}')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('do', choices=['ask', 'score'])
    p.add_argument('file')
    p.add_argument('--cases', default='cases.json')
    p.add_argument('--times', type=int, default=3)
    a = p.parse_args()
    cases = json.loads((HERE / a.cases).read_text(encoding='utf8'))
    if a.do == 'ask':
        model = os.environ.get('SPECLENS_AI_MODEL') or ai.MODEL
        with ThreadPoolExecutor(8) as pool:
            work = lambda c: one(c, os.environ['DEEPSEEK_API_KEY'], model, 'hard' in a.cases)  # noqa: E731
            runs = [list(pool.map(work, cases)) for _ in range(a.times)]
        Path(a.file).write_text(json.dumps(dict(model=model, runs=runs), ensure_ascii=False, indent=1), encoding='utf8')
    found = json.loads(Path(a.file).read_text(encoding='utf8'))
    score(cases, found['runs'])


if __name__ == '__main__':
    main()
