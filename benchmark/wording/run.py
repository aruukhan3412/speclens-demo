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
        args = ['--root', candidate, '--base', base, '--out', Path(tmp) / 'out']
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
    for case in json.loads((HERE / 'cases.json').read_text(encoding='utf8')):
        got = verdict(checker, case['edits'])
        count[case['round'], case['label'], got] += 1
        if (case['label'] == 'bad') == (got == 'pass'):
            print(case['round'], case['label'], got, case['name'])
    for (number, label, got), n in sorted(count.items()):
        print(f'round {number} {label} {got}: {n}')


if __name__ == '__main__':
    main()
