"""Replay real documentation commits against a rule list.
python benchmark/replay.py RULES START END OUT.json   (run next to a clone called neon, see README.md)"""
import sys,json,subprocess,re,os
sys.path.insert(0,os.environ.get('SPEC',str(__import__('pathlib').Path(__file__).resolve().parents[1]/'tools/speclens')))
from pathlib import Path
import docs_ci as D
with open(sys.argv[1],encoding='utf8') as source:
    rules=json.load(source)
start,end,out=sys.argv[2:5]
suffixes=('.md','.mdx','.txt') if '--all-docs' in sys.argv[5:] else ('.md',)
W=Path('work_'+Path(out).stem)
columns=Path('col_'+Path(sys.argv[1]).name)
if any(p.exists() for p in (W,columns,Path(out))):
    sys.exit('Run in a fresh directory or choose new output names. Existing results were not changed.')
G=['git','-C','neon']; run=lambda *a:subprocess.run(G+list(a),capture_output=True,text=True,check=True).stdout
cat=subprocess.Popen(G+['cat-file','--batch'],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
def blob(o):
    cat.stdin.write((o+'\n').encode()); cat.stdin.flush(); header=cat.stdout.readline().split()
    if len(header)!=3 or header[1]!=b'blob': raise RuntimeError(f'Cannot read Git blob {o}')
    n=int(header[2])
    data=cat.stdout.read(n)
    if len(data)!=n or cat.stdout.read(1)!=b'\n': raise RuntimeError(f'Incomplete Git blob {o}')
    return data
W.mkdir()
for entry in run('ls-tree','-rz',start,'content/docs').split(chr(0)):
    if not entry: continue
    header,name=entry.split(chr(9),1)
    mode,kind,oid=header.split()
    if name.lower().endswith(suffixes) and mode.startswith('100'):
        target=W/name
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes(blob(oid))
log=run('-c','core.quotePath=false','log','--first-parent','--reverse','--raw','--no-abbrev','--no-renames','--format=@%H%x09%cs%x09%s',f'{start}..{end}','--','content/docs')
rules=[D.with_columns(W,r) for r in rules] if hasattr(D,'with_columns') else rules
json.dump(rules,columns.open('x',encoding='utf8'),ensure_ascii=False)
last={r['id']:D.check(W,r) for r in rules}; state={k:v['state'] for k,v in last.items()}; ev=[]; n=touched=0
for part in re.split(r'(?m)^@',log)[1:]:
    head,*rows=part.strip().split('\n'); sha,day,title=head.split('\t',2); ch=[]
    news=[]
    for l in rows:
        if not l.startswith(':'): continue
        a,path=l.split('\t',1); st=a.split()
        if not path.lower().endswith(suffixes): continue
        ch.append(path); p=W/path
        was=p.read_text(errors='replace') if p.is_file() else ''
        if st[4]=='D' or not st[1].startswith('100'): p.unlink(missing_ok=True)
        else: p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(blob(st[3])); news.append((path,was,p.read_text(errors='replace')))
    if not ch: continue
    n+=1; hit=[r for r in rules if r.get('watch') or {s['file'] for s in r['sources']}&set(ch)]
    touched+=bool(hit)
    checked={r['id']:D.check(W,r) for r in hit}
    if hasattr(D,'rewritten'):
        for r in hit:
            for h in D.rewritten(last[r['id']],checked[r['id']]) if checked[r['id']]['state']=='match' else []: ev.append(dict(day=day,sha=sha[:8],title=title[:90],rule=r['scope'],was='',now='WORDS',ev=[(h['file'][13:],h['line'],h['raw'],h['old'][:200]+' => '+h['new'][:200])]))
    last.update(checked)
    if True:
        for path,was,now in news:
            if path.endswith(('changelog.md','roadmap.md')): continue
            fresh=D.added(was,now)
            if fresh:
                heads=D.headings(list(D.visible(now)))
                for r in rules:
                    for h in D.newcomers(r,last[r['id']],path,fresh,heads): ev.append(dict(day=day,sha=sha[:8],title=title[:90],rule=r['scope'],was='',now='NEW',ev=[(path[13:],h['line'],h['raw'],f"{h['score']} vs {[x.get('raw') for x in last[r['id']]['evidence'] if x.get('value')][0]} :: {h['excerpt'][:300]}")]))
    for r in hit:
        c=checked[r['id']]; s=c['state']
        if s!=state[r['id']] or s not in('match','note'):
            sig=json.dumps([h.get('raw') or h.get('error','')[:60] for h in c['evidence']])
            if (s,sig)!=(state.get(r['id']+'#s'),state.get(r['id']+'#g')): ev.append(dict(day=day,sha=sha[:8],title=title[:90],rule=r['scope'],was=state[r['id']],now=s,ev=[(h['file'][13:],h.get('line'),h.get('raw'),(h.get('error') or h.get('note') or '')[:330]) for h in c['evidence']]))
            state[r['id']+'#s'],state[r['id']+'#g']=s,sig
        else: state.pop(r['id']+'#s',0)
        state[r['id']]=s
cat.stdin.close()
cat.wait()
json.dump(ev,open(out,'x',encoding='utf8'),indent=1,ensure_ascii=False); print('commits',n,'touching a rule',touched,'events',len(ev))
