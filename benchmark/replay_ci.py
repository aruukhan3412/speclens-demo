"""Replay real commits through the full comparison (rules, wording, nearby context), as CI does.
python benchmark/replay_ci.py RULES BASE START END WORKDIR [NEON]

BASE is where table columns are read from; use START itself, or the start of the
whole period when it is run in several segments. Prints every rule that starts to
need review (STOP) and every new context note (CTX)."""
import sys,json,subprocess,shutil,re
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools/speclens')); import docs_ci as D
rules=json.load(open(sys.argv[1])); B,S,E,w=sys.argv[2:6]; G=['git','-C',sys.argv[6] if len(sys.argv)>6 else 'neon']
git=lambda *a:subprocess.run(G+list(a),capture_output=True,check=True).stdout
W=[Path(w)/'a',Path(w)/'b']; Path(w).exists() and sys.exit('WORKDIR already exists')
for x in W:
    x.mkdir(parents=True); p=subprocess.Popen(G+['archive',S,'content/docs'],stdout=subprocess.PIPE); subprocess.run(['tar','x','-C',str(x)],stdin=p.stdout,check=True)
z=Path(w)/'z'; z.mkdir(); p=subprocess.Popen(G+['archive',B,'content/docs'],stdout=subprocess.PIPE); subprocess.run(['tar','x','-C',str(z)],stdin=p.stdout,check=True)
base=[D.with_columns(z,r) for r in rules]
for x in W: (x/'speclens.json').write_text(json.dumps(dict(schema=1,rules=base),ensure_ascii=False))
files={s['file'] for r in rules for s in r['sources']}; n=t=0; ev=[]; state={}
for line in git('log','--first-parent','--reverse','--format=%H %cs %s',f'{S}..{E}').decode().splitlines():
    sha,day,title=line.split(' ',2); n+=1
    ch=git('diff-tree','--no-commit-id','--name-status','-r','--no-renames',sha+'^',sha,'--','content/docs').decode().splitlines()
    if not ch: continue
    names=[]
    for c in ch:
        st,f=c.split('\t',1); q=W[1]/f
        if not f.endswith(('.md','.mdx','.txt')): continue
        names.append(f)
        if st=='D': q.unlink(missing_ok=True)
        else: q.parent.mkdir(parents=True,exist_ok=True); q.write_bytes(git('show',f'{sha}:{f}'))
    if files&set(names):
        t+=1
        try: rows=D.compare(W[1],W[0])
        except Exception as e: ev.append((day,sha[:8],'ERR',type(e).__name__,str(e)[:200])); rows=[]
        for r in rows:
            bad=bool(D.failing(r)); name=(r['current'] or r['before'])['scope']
            why=[(h.get('file','')[13:],h.get('error','')[:120]) for h in (r['current'] or {}).get('evidence',[]) if 'error' in h and 'note' not in h]
            cx=[(c.get('kind'),c.get('lifecycle'),c['file'][13:],c['line'],c['text'][:160],c.get('blocking')) for c in r.get('context',[])]
            if bad and not state.get(r['id']): ev.append((day,sha[:8],'STOP',name,why,cx))
            elif cx and any(c[1]!='persistent' for c in cx): ev.append((day,sha[:8],'CTX',name,cx[:2]))
            state[r['id']]=bad
    for f in names:
        a,b=W[0]/f,W[1]/f
        if b.exists(): a.parent.mkdir(parents=True,exist_ok=True); shutil.copy(b,a)
        else: a.unlink(missing_ok=True)
print('commits',n,'checked',t,'stops',sum(e[2]=='STOP' for e in ev),'rules stopped',len({e[3] for e in ev if e[2]=='STOP'}),'ctx',sum(e[2]=='CTX' for e in ev))
for e in ev: print(*e)
