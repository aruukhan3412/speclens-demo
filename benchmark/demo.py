"""Demonstrate a policy change in isolated copies of the fictional product."""
from pathlib import Path
import json
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    out = Path(sys.argv[1] if len(sys.argv)>1 else 'reports/demo').resolve()
    out.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)/'before'
        shutil.copytree(ROOT/'tests/fixture', base)
        prior = Path(tmp)/'prior'
        shutil.copytree(base, prior)
        path = prior/'docs/database-size.md'
        text = path.read_text(encoding='utf8')
        path.write_text(text.replace('60 TB。','60 TB。\n\n该上限已提升至 64 TB。'),encoding='utf8')
        candidate = Path(tmp)/'candidate'
        shutil.copytree(prior, candidate)
        table = candidate/'docs/pricing.md'
        with table.open('a', encoding='utf8') as stream:
            stream.write('\n注：专业版流量现为 300 GB，免费版现为 5 GB。\n')
        for stage, old, current, expected in [
                ('01-introduced', base, prior, ['rule-1']),
                ('02-persistent', prior, candidate, ['rule-1','rule-3']),
                ('03-cleared', candidate, base, [])]:
            folder = out/stage
            result = subprocess.run([sys.executable, '-B', str(ROOT/'tools/speclens/docs_ci.py'),
                                     '--root', str(current), '--base', str(old), '--out', str(folder)],
                                    stdout=subprocess.DEVNULL)
            if result.returncode != int(bool(expected)):
                raise RuntimeError(stage)
            rows = json.loads((folder/'report.json').read_text(encoding='utf8'))
            if [r['id'] for r in rows if r['blocking']] != expected:
                raise RuntimeError('Wrong scope in '+stage)
            print(stage, folder/'report.html')


if __name__ == '__main__':
    main()
