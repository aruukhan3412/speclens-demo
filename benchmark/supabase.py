"""Replay the two real Supabase changes that motivated this project.
python benchmark/supabase.py CLONE   CLONE is a checkout of https://github.com/supabase/supabase

On 2026-09-04 the technical guide went from 16 TB to 64 TB. The pricing page, a .tsx file,
followed on 2026-10-06. The rule names both places. No model or network is used."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GUIDE = 'apps/docs/content/guides/platform/compute-and-disk.mdx'
PRICING = 'apps/www/components/Pricing/PricingDiskSection.tsx'
RULE = dict(
    id='gp3-disk',
    scope='Maximum disk size · General Purpose (gp3)',
    sources=[
        dict(file=GUIDE, line='| **Max Disk Size** | {value} TB | {_} TB |', unit='TB'),
        dict(
            file=PRICING,
            after=['const diskTypes = [', "name: 'General Purpose',"],
            line="maxSize: '{value} TB',",
            unit='TB',
        ),
    ],
)
STEPS = [
    ('guide updated, pricing page missed', '2ee0108928', 1),
    ('pricing page updated 32 days later', '22cdd05492', 0),
]


def export(clone, revision, folder):
    for name in (GUIDE, PRICING):
        text = subprocess.run(
            ['git', '-C', clone, 'show', f'{revision}:{name}'], capture_output=True, check=True
        ).stdout
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(text)
    (folder / 'speclens.json').write_text(json.dumps(dict(schema=1, rules=[RULE])), encoding='utf8')


def main():
    clone, wrong = sys.argv[1], 0
    for title, revision, expected in STEPS:
        with tempfile.TemporaryDirectory() as tmp:
            base, candidate = Path(tmp) / 'base', Path(tmp) / 'candidate'
            export(clone, revision + '^', base)
            export(clone, revision, candidate)
            args = ['--root', candidate, '--base', base, '--out', Path(tmp) / 'out']
            done = subprocess.run(
                [sys.executable, '-B', ROOT / 'tools/speclens/docs_ci.py', *args], capture_output=True, encoding='utf8'
            )
            wrong += done.returncode != expected
            print(f'== {title}: exit {done.returncode}, expected {expected}')
            print(
                '\n'.join(
                    x for x in (done.stdout + done.stderr).splitlines() if x.startswith(('###', '| apps', 'SpecLens'))
                )
            )
    return wrong


if __name__ == '__main__':
    sys.exit(main())
