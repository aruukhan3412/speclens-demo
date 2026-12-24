"""Run the AI step on public documentation. Every page counts as new, so one call covers one group.
python real.py GROUPS.json SUPABASE_CLONE NEON_CLONE"""
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/ai_hint'))
import ai_hint as ai


def one(job):
    name, docs, n = job
    sent, left = ai.choose(docs, {})
    text = ai.question(docs, docs, sent, [])  # comparing with itself keeps the pages from being sent twice
    try:
        hints, usage = ai.ask(text, os.environ['DEEPSEEK_API_KEY'], ai.MODEL)
    except ai.Skip as reason:
        return dict(group=name, run=n, error=str(reason))
    kept, dropped = ai.verify(hints, docs, {}, [])
    return dict(group=name, run=n, pages=len(sent), left=left, chars=sum(len(docs[s]) for s in sent), raw=hints, dropped=dropped,
                kept=[dict(problem=h['problem'], places=[[f, i, q] for (f, i), q in h['places'].items()]) for h in kept],
                tokens=[usage.get('prompt_tokens'), usage.get('completion_tokens')])


groups, roots, jobs = json.loads(Path(sys.argv[1]).read_text()), dict(s=sys.argv[2], n=sys.argv[3]), []
for g in groups:
    docs = {}
    for pattern in g['files']:
        for p in sorted((Path(roots[g['from']]) / g['dir']).glob(pattern)):
            docs[p.relative_to(roots[g['from']]).as_posix()] = p.read_text(encoding='utf8')
    jobs += [(g['name'], docs, n) for n in (1, 2)]
with ThreadPoolExecutor(6) as pool:
    out = list(pool.map(one, jobs))
print('RESULT ' + json.dumps(out, ensure_ascii=False))
