"""The 76 earlier questions through the whole pipeline. python run.py --steps recheck --times 3"""
import argparse, json, os, shutil, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / 'tools/ai_hint'))
import ai_hint as ai
a = argparse.ArgumentParser(); a.add_argument('--steps', default=''); a.add_argument('--effort', default=''); a.add_argument('--times', type=int, default=3)
a = a.parse_args()


def project(folder, long):
    shutil.copytree(HERE.parents[1] / 'tests/fixture', folder)
    for name in ('docs', 'docs-long')[: 2 if long else 1]:
        shutil.copytree(HERE / name, folder / 'docs', dirs_exist_ok=True)


def one(job):
    case, n, long = job
    with tempfile.TemporaryDirectory() as tmp:
        base, root = Path(tmp) / 'base', Path(tmp) / 'root'
        project(base, long); project(root, long)
        with open(root / case['file'], 'a', encoding='utf8') as f:
            f.write(f'\n{case["text"]}\n')
        old, new = ai.documents(base), ai.documents(root)
        sent, _ = ai.choose(new, old)
        try:
            got = ai.inspect(new, old, sent, os.environ['DEEPSEEK_API_KEY'], ai.MODEL, ai.switches(a.steps), (), ai.patterns(root), effort=ai.efforts(a.effort))
        except ai.Unfinished as reason:
            return dict(id=case['id'], run=n, error=str(reason))
        return dict(id=case['id'], run=n, usage=got['usage'], hints=[dict(h, places=[[f, l, q] for (f, l), q in h['places'].items()]) for h in got['hints']])


jobs = [(c, n, long) for n in range(1, a.times + 1) for long, name in ((False, 'cases.json'), (True, 'cases-hard.json')) for c in json.loads((HERE / name).read_text(encoding='utf8'))]
with ThreadPoolExecutor(24) as pool:
    out = list(pool.map(one, jobs))
print('OLD ' + json.dumps(dict(steps=a.steps, effort=a.effort, runs=out), ensure_ascii=False))
