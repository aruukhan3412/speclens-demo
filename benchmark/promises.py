"""Replay paired edits through the real CLI and report transitions, not accuracy."""
from collections import Counter
import json
from pathlib import Path
import sys

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent/'tests'))
from test_checker import run


def main():
    transitions = Counter()
    for case in json.loads((here/'promises.json').read_text(encoding='utf8')):
        for strict, before in zip((False, True), case['before']):
            result, message, files = run([case['edit']], strict=strict)
            if result == 'input':
                raise RuntimeError((case['id'], message))
            rows = json.loads(files['report.json'])
            ids = [r['id'] for r in rows if r['blocking']]
            if bool(ids) != (result == 'block'):
                raise RuntimeError(('exit/report disagreement', case['id']))
            mode = 'strict' if strict else 'standard'
            transitions[case['category'], mode, before, result] += 1
            print(case['id'], mode, before, result, ','.join(ids) or '-', flush=True)
    for change, count in sorted(transitions.items()):
        print(*change, count)


if __name__ == '__main__':
    main()
