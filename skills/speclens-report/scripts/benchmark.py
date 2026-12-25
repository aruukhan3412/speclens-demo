"""Offline decision tests. Synthetic inputs, not an end-to-end model benchmark."""
import json,sys,copy,argparse
from pathlib import Path
from audit import audit
from evidence import checked

C='conflict_candidate'
M='consistent'
D='scope_differs'
N='needs_context'
U='incomparable_units'
O='overlap'
B='basis_review'

def cases():
    def num(n,unit='GB',**kw):
        p=dict(unit=unit,value=n,quote=f'{n} {unit}',exact=True)
        p.update(kw)
        return p
    def auto(q): return dict(auto=True,quote=q,exact=True)
    def basis(z): return dict(unit='basis',quote='Limit '+z,basis=z,literal=z,binding_checked=True,exact=True)
    def flag(v): return num(v,'bool',polarity_checked=True,quote='Export enabled' if v else 'Export disabled')
    a=num(1)
    b=num(2)
    yield 'units',a,num(1000,'MB'),M
    yield 'binary',num(2,'GiB'),num(2048,'MiB'),M
    yield 'binary mismatch',num(1,'GiB'),num(1000,'MB'),C
    yield 'duration',auto('Retention: 2 weeks'),auto('保留 14 天'),M
    yield 'duration shorter',auto('Timeout 2 minutes'),auto('超时 90 秒'),C
    yield 'other currency',num(9,'EUR'),num(10,'USD'),U
    yield 'time vs credit',num(500,'min'),num(4,'USD'),U
    yield 'flag',flag(True),flag(False),C
    yield 'flag unchecked',flag(True),dict(flag(False),polarity_checked=False),N
    yield 'unchanged',a,a,M
    yield 'different',a,b,C
    yield 'context missing',a,dict(b,partial=True),N
    yield 'uncertain',a,dict(b,quote='about 2 GB'),N
    yield 'unbound',a,dict(b,quote='v3 2 GB, 5 accounts'),N
    yield 'wrong unit',a,dict(b,quote='2 MB'),N
    yield 'interval touching',num(1,op='le'),num(1,op='ge'),O
    yield 'open endpoint',num(1,op='lt'),num(1,op='ge'),C
    yield 'range',num(1,quote='1 to 3 GB',op='range',upper=3),b,O
    yield 'disjoint',num(1,quote='1 to 3 GB',op='range',upper=3),num(4),C
    yield 'metric alias',dict(a,metric='storage quota'),dict(b,metric='存储上限'),C
    yield 'basis',basis('per account'),basis('per member'),B
    yield 'same basis',basis('per account'),basis('per account'),M
    for field in ('plan','region','version','condition','period','audience','effective'):
        yield field,a,dict(b,change={field:'other'}),D
    yield 'unknown',a,dict(b,change={'region':'?'}),N

def make(a,b):
    scope=dict(product='Demo',plan='Free',period='month',condition='base',region='US',version='1',audience='individual',effective='2026-01')
    pages,items=[],[]
    for i,t in enumerate((a,b)):
        r=copy.deepcopy(t)
        key=str(i)
        pages.append(dict(id=key,label=key,url='https://demo.example/'+key,status='partial' if r.pop('partial',False) else 'full',blocks={'text':r['quote']}))
        r.setdefault('metric','quota')
        items.append(dict(r,page=key,block='text',scope={**scope,**r.get('change',{})}))
    return dict(pages=pages,items=items)

def score(pred,gold):
    tp=sum(x==y==C for x,y in zip(pred,gold))
    fp=sum(x==C and y!=C for x,y in zip(pred,gold))
    fn=gold.count(C)-tp
    return dict(tp=tp,fp=fp,fn=fn,precision=round(tp/(tp+fp),3) if tp+fp else None,
                recall=round(tp/(tp+fn),3) if tp+fn else None,
                f1=round(2*tp/(2*tp+fp+fn),3) if tp+fp+fn else None)

if __name__=='__main__':
    gold,rule,raw=[],[],[]
    for name,a,b,target in cases():
        verdict=audit(checked(make(a,b)))[0]['verdict']
        if target!=verdict: print(name,target,verdict,file=sys.stderr)
        gold.append(target)
        rule.append(verdict)
        from audit import automatic
        numbers=[(automatic(r) if r.get('auto') else r).get('value') for r in (a,b)]
        raw.append(C if str(numbers[0])!=str(numbers[1]) else M)
    print(json.dumps(dict(synthetic=len(gold),exact=sum(x==y for x,y in zip(rule,gold)),rules=score(rule,gold),value_only=score(raw,gold))))
    if rule!=gold: sys.exit(1)
