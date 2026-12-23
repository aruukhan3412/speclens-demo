"""Compare three ways of checking the same document changes.
python run.py task OUT.md        write the unlabelled task given to the model
python run.py score RESULT.json… score the program and each model answer"""
import difflib, json, sys, tempfile
from collections import defaultdict
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]/'tests'))
from cases import FIXTURE, prepare
from test_policy import LINKS, TABLE, run

CASES = json.loads((HERE/'cases.json').read_text(encoding='utf8'))
GROUPS = ['漏改', '一起写错', '措辞', '正确更新']


def after(case):
    return [dict(x, value=case['policies'][x['id']][0], reason=case['policies'][x['id']][1]) if x['id'] in case['policies'] else x for x in TABLE]


def task(out):
    docs = sorted((FIXTURE/'docs').glob('*.md'))
    show = lambda rows: '\n'.join(f"- {x['name']}：{x['value']} {x['unit']}（{x['reason']}）" for x in rows)
    text = [(HERE/'prompt.md').read_text(encoding='utf8'), '\n# 修改前的全部文档\n']
    for d in docs:
        text += [f'## docs/{d.name}\n\n```\n{d.read_text(encoding="utf8").strip()}\n```\n']
    text += ['## 标准值（已由负责人确认）\n\n'+show(TABLE)+'\n\n免费版未登记标准值。\n', '# 待判断的变更\n']
    for c in CASES:
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp)/'a', Path(tmp)/'b'
            prepare(a, b, [tuple(e) for e in c['edits']])
            text.append(f"## {c['id']}\n\n```diff")
            for name in sorted({p.name for x in (a, b) for p in (x/'docs').iterdir()}):
                old, new = ((x/'docs'/name).read_text(encoding='utf8').splitlines() if (x/'docs'/name).exists() else [] for x in (a, b))
                text += list(difflib.unified_diff(old, new, f'docs/{name}', f'docs/{name}', lineterm='', n=1))
            text.append('```\n')
        if c['policies']:
            text.append('标准值同时改为：\n'+show([x for x in after(c) if x['id'] in c['policies']])+'\n')
    Path(out).write_text('\n'.join(text), encoding='utf8')


def table(name, verdict):
    count = defaultdict(int)
    for c in CASES:
        count[c['group'], c['label'], verdict[c['id']]] += 1
    n = lambda label, *v: sum(k for (g, l, x), k in count.items() if l == label and x in v)
    bad, good = n('bad', 'pass', 'warn', 'block'), n('good', 'pass', 'warn', 'block')
    print(f"{name}: 应发现 {bad}，漏 {n('bad','pass')}，其中拦截 {n('bad','block')}、提示 {n('bad','warn')} | 正常 {good}，误拦 {n('good','block')}，多余提示 {n('good','warn')}")
    for g in GROUPS:
        for l in ('bad', 'good'):
            x = {v: count[g, l, v] for v in ('pass', 'warn', 'block') if count[g, l, v]}
            if x:
                print('   ', g, l, x)


def score(files):
    program = {c['id']: run([tuple(e) for e in c['edits']], after=after(c))[0] for c in CASES}
    table('只用程序', program)
    answers = []
    for f in files:
        got = json.loads(Path(f).read_text(encoding='utf8'))
        if set(got) != set(program) or set(got.values()) - {'pass', 'warn', 'block'}:
            raise SystemExit(f'{f}: 答案不完整')
        answers.append(got)
        table(f'只用 AI（{Path(f).stem}）', got)
        # The program alone may block. The model can only add a reminder.
        table(f'两者结合（{Path(f).stem}）', {k: v if v != 'pass' else 'pass' if got[k] == 'pass' else 'warn' for k, v in program.items()})
    if len(answers) > 1:
        moved = [k for k in program if len({a[k] for a in answers}) > 1]
        split = [k for k in moved if len({a[k] == 'block' for a in answers}) > 1]
        print(f'AI {len(answers)} 次结果不同的题：{len(moved)} / {len(program)}，其中是否拦截不同：{len(split)}', *moved)
    for c in CASES:
        row = [program[c['id']]]+[a[c['id']] for a in answers]
        if c['label'] == 'bad' and 'pass' in row or c['label'] == 'good' and set(row) != {'pass'}:
            print(c['id'], c['group'], c['label'], *row, '|', c['edits'][-1][2].split('\n')[-1][-40:])


if __name__ == '__main__':
    task(sys.argv[2]) if sys.argv[1] == 'task' else score(sys.argv[2:])
