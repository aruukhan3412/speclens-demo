"""Compare two audits by source, claim and scope. No network access or state writes."""
from collections import Counter
import argparse,json,sys
from pathlib import Path
from audit import audit,fingerprint,key,UNKNOWN,WORDS,measure
from evidence import checked,canonical
from difflib import SequenceMatcher
from html import unescape
import re

def claim(e):
    """复查时用来认出“还是上次那一条”的信息。"""
    unit=WORDS.get(e['unit'],e['unit']) if 'unit' in e else ''
    return dict(source=e['source'],quote=e['quote'],value=str(e.get('value','')),
                unit=unit if unit in ('','bool','basis') else measure(unit)[0],
                scope={k:key(v) for k,v in e['scope'].items() if key(v) not in UNKNOWN and k in STRICT})

# 这几项不同就不是同一条规则；周期、对象等写法每次可能不同，不作要求。
STRICT=('plan','region','version','condition','effective')

def likeness(old,new):
    """两次核对里的两条记录是不是同一件事：0 表示不是，越大越像。指标叫法每次可能不同，所以同时看原文。"""
    best=0
    a=[dict(c,source=canonical(c['source'])) for c in old.get('claims',[])]
    b=new.get('claims',[])
    if len(a)!=2 or len(b)!=2: return 0
    alike=old['metric']==new['metric']
    m=SequenceMatcher(None,old['metric'],new['metric']).find_longest_match()
    related=len(old['metric'][m.a:m.a+m.size].strip())>=2
    for pair in ((b[0],b[1]),(b[1],b[0])):
        if any(x['source']!=y['source'] or x['unit']!=y['unit'] or any(x['scope'][k]!=y['scope'][k] for k in x['scope'].keys()&y['scope'].keys()) or x['scope'].get('plan')!=y['scope'].get('plan') for x,y in zip(a,pair)): continue
        kept=sum((x['quote'] in y['quote'] or y['quote'] in x['quote']) and x['value']==y['value'] for x,y in zip(a,pair))
        if alike or related and kept: best=max(best,4*alike+kept+1)
    return best

def align(now,old):
    """给叫法变了的旧记录找到这次对应的记录；拿不准（并列）就不配。"""
    gone=[k for k in old['pairs'] if k not in now['pairs']]
    fresh=[k for k in now['pairs'] if k not in old['pairs']]
    scores=sorted(((s,g,f) for g in gone for f in fresh if (s:=likeness(old['pairs'][g],now['pairs'][f]))),reverse=True)
    result={}
    for s,g,f in scores:
        if g in result or f in result.values(): continue
        if any(t==s and (g==h)!=(f==i) and h not in result and i not in result.values() for t,h,i in scores): continue
        result[g]=f
    return result

def snapshot(d):
    rows=checked(d)
    pairs=audit(rows)
    ids=Counter(p['id'] for p in pairs)
    if any(v>1 for v in ids.values()):
        raise ValueError('Ambiguous pair IDs. Supply distinct stable slot names or deduplicate.')
    by_id={}
    for p in pairs:
        evidence=[rows[i] for i in p['refs']]
        p['sources']=sorted(e['source'] for e in evidence)
        p['digest']=fingerprint(sorted((e['source'],e['quote']) for e in evidence))
        p['claims']=[claim(e) for e in evidence]
        by_id[p['id']]=p
    return dict(schema='speclens/2',pairs=by_id,
                coverage=[dict(url=p['key'],status=p['status'],digest=fingerprint(p.get('blocks',{}))) for p in d['pages']])

def diff(now,old):
    if old.get('schema')!='speclens/2':
        raise ValueError('Use a SpecLens v2 baseline')
    names=align(now,old)
    old=dict(old,pairs={names.get(k,k):p for k,p in old['pairs'].items()})
    changes=[]
    same=lambda p,q: p['metric']==q['metric'] and p.get('sources')==q.get('sources')
    fresh=[p for k,p in now['pairs'].items() if k not in old['pairs']]
    gone=[p for k,p in old['pairs'].items() if k not in now['pairs']]
    for k in sorted(set(now['pairs'])|set(old['pairs'])):
        a=old['pairs'].get(k,{})
        b=now['pairs'].get(k,{})
        x,y=a.get('verdict'),b.get('verdict')
        # Same pages and metric under a new scope label is not proof of a fix or a new problem.
        if not b and any(same(a,p) for p in fresh) or not a and any(same(b,p) for p in gone): status='relabelled'
        elif not b: status='not_rechecked'
        elif not a: status='new'
        elif x=='conflict_candidate' and y=='consistent': status='aligned'
        elif x=='consistent' and y=='conflict_candidate': status='regressed'
        elif x==y=='conflict_candidate': status='persists'
        elif y not in ('consistent','conflict_candidate'): status='review'
        elif x!=y or a['digest']!=b['digest']: status='changed'
        else: status='unchanged'
        changes.append(dict(id=k,metric=(a or b)['metric'],before=x,after=y,status=status))
    return changes

def load(path):
    """上次的结果：可以是保存的 JSON，也可以直接给上次的报告网页。"""
    text=Path(path).read_text(encoding='utf-8-sig')
    found=re.search(r'<pre id="snapshot" hidden>(.*?)</pre>',text,re.S)
    return json.loads(unescape(found[1]) if found else text)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('packet')
    p.add_argument('--previous')
    args=p.parse_args()
    now=snapshot(load(args.packet))
    if args.previous:
        now['changes']=diff(now,load(args.previous))
    sys.stdout.reconfigure(encoding='utf8')
    print(json.dumps(now,ensure_ascii=False,indent=2))
