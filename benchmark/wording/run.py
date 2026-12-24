"""Score the checker on new wordings and layouts written without looking at its rules.
python benchmark/wording/run.py [PROJECT]   PROJECT may be another checkout, to compare versions"""

import json
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def verdict(checker, edits):
    with tempfile.TemporaryDirectory() as tmp:
        base, candidate = Path(tmp) / 'base', Path(tmp) / 'candidate'
        for side in (base, candidate):
            shutil.copytree(ROOT / 'docs', side / 'docs')
            for name in ('speclens.json', 'policies.json'):
                shutil.copy(ROOT / name, side / name)
        for kind, name, old, new in edits:
            path = candidate / name
            if kind == 'write':
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(new, encoding='utf8')
                continue
            text = path.read_text(encoding='utf8')
            assert old in text, (name, old)
            path.write_text(text.replace(old, new), encoding='utf8')
        return check(checker, tmp)


def english():
    """Round 5 has its own English product. Each case changes or adds whole files."""
    data = json.loads((HERE / 'english.json').read_text(encoding='utf8'))
    for case in data['cases']:
        yield case, data


def verdict_english(checker, case, data):
    with tempfile.TemporaryDirectory() as tmp:
        for side, files in (('base', data['files']), ('candidate', {**data['files'], **case['files']})):
            for name, text in files.items():
                (Path(tmp) / side / name).parent.mkdir(parents=True, exist_ok=True)
                (Path(tmp) / side / name).write_text(text, encoding='utf8')
            (Path(tmp) / side / 'speclens.json').write_text(
                json.dumps(dict(schema=1, rules=data['rules'])), encoding='utf8'
            )
        return check(checker, tmp)


def check(checker, tmp):
    args = ['--root', Path(tmp) / 'candidate', '--base', Path(tmp) / 'base', '--out', Path(tmp) / 'out']
    done = subprocess.run(
        [sys.executable, '-B', checker / 'tools/speclens/docs_ci.py', *args], capture_output=True, encoding='utf8'
    )
    if done.returncode == 2:
        raise SystemExit(done.stderr)
    report = (Path(tmp) / 'out/report.md').read_text(encoding='utf8')
    return 'block' if done.returncode else 'warn' if '⚠️' in report else 'pass'


def main():
    checker = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT
    count = Counter()
    jobs = [
        (c, lambda c=c: verdict(checker, c['edits']))
        for c in json.loads((HERE / 'cases.json').read_text(encoding='utf8'))
    ]
    # Versions before 1.1 do not know `terms`, so round 5 cannot be run on them unchanged.
    if (
        "'terms'" in (checker / 'tools/speclens/contracts.py').read_text(encoding='utf8')
        if (checker / 'tools/speclens/contracts.py').is_file()
        else False
    ):
        jobs += [(c, lambda c=c, d=d: verdict_english(checker, c, d)) for c, d in english()]
    for case, run in jobs:
        got = run()
        count[case['round'], case['label'], got] += 1
        if (case['label'] == 'bad') == (got == 'pass'):
            print(case['round'], case['label'], got, case['name'])
    for (number, label, got), n in sorted(count.items()):
        print(f'round {number} {label} {got}: {n}')


if __name__ == '__main__':
    main()
