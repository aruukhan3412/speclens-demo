"""Change one registered place at a time in several ways and see what the check says.
python benchmark/inject.py RULES FOLDER"""
import sys,json,re,os
sys.path.insert(0,os.environ.get('SPEC',str(__import__('pathlib').Path(__file__).resolve().parents[1]/'tools/speclens')))
from pathlib import Path
from collections import defaultdict
import docs_ci as D
W=Path(sys.argv[2]); rules=json.load(open(sys.argv[1])); tally=defaultdict(lambda:[0,0]); fails=[]
def blocked(r): 
    try: return D.failing(dict(current=D.check(W,r),prior_rule_on_current=None))
    except D.Unreadable: return True
def spot(h):
    ls=(W/h['file']).read_text().split('\n'); num=re.search(D.NUMBER,h['raw'])[0]
    unit=h['raw'].split(num,1)[1].strip()
    rx=re.compile(re.escape(num)+r'(\s*)'+re.escape(unit)) if unit and unit in ' '.join(ls[h['line']-1:h['line']+6]) else re.compile(r'(?<![\d.])'+re.escape(num)+r'(?![\d.]*\d)()')
    for k in range(h['line']-1,min(len(ls),h['line']+6)):
        if m:=rx.search(ls[k]): return ls,k,m,num,unit if m[0]!=num else ''
    return None
used=0
for r in rules:
    c=D.check(W,r); good=[h for h in c['evidence'] if h.get('value')]
    if c['state']!='match' or len(good)<2: print('not used:',r['scope'],c['state']); continue
    used+=1
    for h in good:
        got=spot(h)
        if not got: continue
        ls,k,m,num,unit=got; p=W/h['file']; keep=p.read_text()
        new=str(int(float(num.replace(',',''))*3+1)); sep=m[1]
        tries=dict(number=(new+m[0][len(num):],True),old_in_brackets=(f'{new}{m[0][len(num):]} (previously {m[0]})',True),decimal=(num+('.0' if '.' not in num else '0')+m[0][len(num):],False))
        if unit and unit.isalpha() and sep:
            tries['number_no_space']=(new+unit,True); tries['no_space']=(num+unit,False)
        for kind,(text,bad) in tries.items():
            row=list(ls); row[k]=row[k][:m.start()]+text+row[k][m.end():]
            p.write_text('\n'.join(row)); ok=blocked(r)==bad; p.write_text(keep)
            tally[kind][0]+=ok; tally[kind][1]+=1
            if not ok: fails.append((kind,r['scope'],h['file'][13:],h['line'],text))
        s=next((s for s in r['sources'] if s['file']==h['file'] and s.get('column')),None)
        if s and ls[k].lstrip().startswith('|'):
            top=k
            while top>0 and ls[top-1].lstrip().startswith('|'): top-=1
            cells=ls[top].split('|'); at=[i for i,x in enumerate(cells) if D.clean(D.core(x)).casefold()==D.clean(s['column']).casefold()]
            other=[i for i,x in enumerate(cells) if i>1 and D.PLAN_WORD.search(x) and i not in at]
            if at and other and D.PLAN_WORD.search(cells[at[0]]):
                a,b=at[0],other[0]
                own=ls[k].split('|')
                if len(own)<=max(a,b) or D.clean(own[a])==D.clean(own[b]): continue  # both plans say the same
                cells[a],cells[b]=cells[b],cells[a]
                row=list(ls); row[top]='|'.join(cells); p.write_text('\n'.join(row)); ok=blocked(r); p.write_text(keep)
                tally['swapped_headings'][0]+=ok; tally['swapped_headings'][1]+=1
                if not ok: fails.append(('swapped_headings',r['scope'],h['file'][13:],h['line'],''))
print('rules used',used)
for k,(a,b) in tally.items(): print(k,a,'/',b)
for f in fails: print('  ',*f)
