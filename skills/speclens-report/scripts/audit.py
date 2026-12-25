"""Deterministic comparison of evidence-linked, typed claims. Python 3.10+."""
from decimal import Decimal
from collections import defaultdict
from itertools import combinations
from hashlib import sha256
from pathlib import Path
import re,json,sys,unicodedata
from evidence import run
# 单位、倍数和中文数字与文档持续检查共用一份代码。放在路径末尾，不覆盖本目录的同名文件。
sys.path.append(str(Path(__file__).resolve().parents[1]/'ci'))
from units import FACTORS,WORDS,measure,multiplier
from wording import digits

SCOPE=('product','plan','region','period','version','audience','condition','effective')
UNKNOWN={'','?','unknown','待核实','未知','unspecified','null','none','-','tbd'}
METRICS={'storage_limit':('storage limit','storage quota','存储上限','存储限额'),
         'max_file_size':('maximum file size','max file size','单文件上限','最大文件大小'),
         'retention':('retention period','retention duration','保留时间','保留期'),
         'seat_price':('price per seat','每席价格','每席位价格')}
ALIASES={x:k for k,v in METRICS.items() for x in v}
NUM=re.compile(r'(?<![\d.,])[-+]?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?(?!\d|[.,]\d)')
HEDGE=re.compile(r'约为|大约|预计|可能|仅供参考|大致|\b(?:approx(?:imately)?|estimated|roughly|typically|usually|about)\b|(?-i:\bmay\b)',re.I)
OPS={'eq','lt','le','gt','ge','range'}

def key(x):
    return ' '.join(unicodedata.normalize('NFKC',x).casefold().split()) if isinstance(x,str) else ''

def fingerprint(v):
    return sha256(json.dumps(v,ensure_ascii=False,sort_keys=True).encode()).hexdigest()[:16]

def bounds(row):
    unit=row['unit']
    op=row.get('op','eq')
    if op not in OPS or not isinstance(unit,str) or key(unit) in UNKNOWN:
        raise ValueError('Invalid comparison type or unit')
    if unit=='basis':
        if not row.get('basis') or row.get('literal','') not in row['quote'] or not row.get('literal'):
            raise ValueError('Missing basis phrase')
        return unit,(0,True,0,True),row.get('binding_checked') is True
    if unit=='bool':
        if type(row['value']) is not bool or op!='eq':
            raise ValueError('Expected true or false')
        return unit,(row['value'],True,row['value'],True),row.get('polarity_checked') is True
    # “两周”读作 2 周；原文中的数字保持不变。
    quote=digits(row['quote'])
    nums=list(NUM.finditer(quote))
    stable=not HEDGE.search(row['quote'])
    unit=WORDS.get(unit,unit)
    base,scale=measure(unit)
    def extract(field):
        nonlocal stable
        n=Decimal(str(row[field]))
        if not n.is_finite() or abs(n.adjusted())>30 or len(n.as_tuple().digits)>18:
            raise ValueError('Invalid numeric magnitude')
        # “10 万次”可以填 10，也可以填换算后的 100000。单位已写“万次”时不重复换算。
        spelled=lambda m: 1 if scale!=1 else multiplier(quote[m.end():])[0]
        raw=lambda m: Decimal(m[0].replace(',',''))
        matches=[m for m in nums if raw(m)==n]
        # “保存两周，恢复需要 2 小时”：同一数字出现多次时，取单位相符的那一处。
        def fits(m):
            s=UNIT.match(quote[m.end():])
            return s and WORDS.get(s[1],s[1])==unit
        matches=[m for m in matches if fits(m)] or matches
        if matches:
            found={spelled(m) for m in matches}
            if len(found)>1: stable=False
            n*=min(found)
        else:
            matches=[m for m in nums if raw(m)*spelled(m)==n]
        if not matches:
            raise ValueError('Numeric value missing from excerpt')
        if len(nums)>(2 if op=='range' else 1) and row.get('binding_checked') is not True:
            stable=False
        for match in matches:
            after=quote[match.end():]
            suffix=UNIT.match(after)
            if suffix and WORDS.get(suffix[1],suffix[1])!=unit:
                stable=False
            if after.lstrip().startswith('%') and unit!='%':
                stable=False
        return n*scale
    n=extract('value')
    hi=extract('upper') if op=='range' else n
    if hi<n:
        raise ValueError('Inverted bounds')
    if re.search(r'\b(?:starts? (?:at|from)|at least|more than|less than)\b|起价|至少|多于|低于',row['quote'],re.I) and op=='eq':
        stable=False
    return base,(None if op in ('le','lt') else n,op!='gt',
                 None if op in ('ge','gt') else hi,op!='lt'),stable

def before(a,b):
    return (a[2] is not None and b[0] is not None and
            (a[2]<b[0] or (a[2]==b[0] and not(a[3] and b[1]))))

UNIT=re.compile(r'\s*('+'|'.join(sorted({*FACTORS,*WORDS},key=len,reverse=True))+r')(?![a-zA-Z])')
def automatic(row):
    """Extract a single scalar, refusing ambiguous numbers or operators."""
    if 'unit' in row or 'value' in row:
        raise ValueError('Choose manual or automatic extraction')
    q=row['quote']
    numbers=list(NUM.finditer(q))
    if len(numbers)!=1:
        raise ValueError('Automatic mode requires one unambiguous number')
    n=numbers[0]
    match=re.match(r'\s*(PiB|TiB|GiB|MiB|KiB|PB|TB|GB|MB|KB|ms|minutes?|min|hours?|seconds?|weeks?|days?|h|s|小时|分钟|秒|天|周|次|%)(?![a-zA-Z])',q[n.end():])
    if not match:
        raise ValueError('No supported unit next to value')
    unit=WORDS.get(match[1],match[1])
    if re.search(r'(?i)\b(?:under|above|less|over|more|from|minimum|between|at least|not|up to)\b|[<>≤≥]|至少|超过|起步|不到|最多|最高|最少|不超过|以内|以上|上限为止',q):
        return dict(row,unit=unit,value=n[0].replace(',',''),exact=False)
    return dict(row,unit=unit,value=n[0].replace(',',''))

def unpaired(rows):
    """Metrics seen in one source only: a missing page, or one metric under two names."""
    seen=defaultdict(set)
    for r in rows:
        if r.get('type')!='context':
            metric=key(r['metric'])
            seen[ALIASES.get(metric,metric)].add(r['source'])
    return sorted(m for m,sources in seen.items() if len(sources)<2)

def repeats(claims):
    """同一份资料对同一件事说了几次时，按出现位置编号，第一次不编号，编号随复查保持稳定。"""
    groups=defaultdict(list)
    for n,r,_ in claims:
        groups[json.dumps([r['source'],key(r.get('slot','')),sorted((k,key(t)) for k,t in r['scope'].items())],ensure_ascii=False)].append((n,r))
    result={}
    for same in groups.values():
        place=lambda x: ([int(v) for v in re.findall(r'\d+',str(x[1].get('block','')))],str(x[1].get('block','')),x[1].get('offset',0),x[0])
        for order,(n,_) in enumerate(sorted(same,key=place)[1:],2): result[n]=f'#{order}'
    return result

def audit(rows):
    by_metric=defaultdict(list)
    for i,r in enumerate(rows):
        if r.get('type')=='context':
            continue
        metric=key(r['metric'])
        if metric in UNKNOWN or not isinstance(r['scope'],dict):
            raise ValueError('Missing metric/scope')
        if r.get('auto') is True:
            r=automatic(r)
        by_metric[ALIASES.get(metric,metric)].append((i,r,bounds(r)))
    out=[]
    for metric,claims in sorted(by_metric.items()):
        again=repeats(claims)
        for (i,a,(u,x,safe)),(j,b,(v,y,ok)) in combinations(claims,2):
            # 同一份资料里说了两次也要比：正文和勘误常常前后不一。两个地址指向同一页时不算独立来源。
            inside=a['source']==b['source']
            if inside and (a.get('page')!=b.get('page') or (a.get('block'),a['quote'])==(b.get('block'),b['quote'])):
                continue
            different,unknown,assumed=[],[],[]
            for k in sorted(set(SCOPE)|set(a['scope'])|set(b['scope'])):
                left,right=(key(r['scope'].get(k)) for r in (a,b))
                if left in UNKNOWN and right in UNKNOWN:
                    assumed.append(k)  # Neither source mentions it, so it cannot tell them apart.
                elif left in UNKNOWN or right in UNKNOWN:
                    unknown.append(k)
                elif left!=right:
                    different.append(k)
            bases=[key(r.get('basis')) for r in (a,b)]
            unclear=any(r['status']!='full' or r.get('exact') is not True for r in (a,b))
            if different:
                verdict='scope_differs'
            elif u!=v:
                verdict='incomparable_units'
            elif unknown or unclear or not safe or not ok:
                verdict='needs_context'
            elif bases[0]!=bases[1]:
                verdict='basis_review' if not set(bases)&UNKNOWN else 'needs_context'
            elif u=='basis' and set(bases)&UNKNOWN:
                verdict='needs_context'
            elif x==y:
                verdict='consistent'
            elif before(x,y) or before(y,x):
                verdict='conflict_candidate'
            else:
                verdict='overlap'
            if inside and verdict not in ('conflict_candidate','consistent'):
                continue
            # Slot stays stable when a value is corrected or pages reorder.
            slot=sorted((r['source'],key(r.get('slot',''))+again.get(n,''),sorted((k,key(t)) for k,t in r['scope'].items())) for n,r in ((i,a),(j,b)))
            out.append(dict(id=fingerprint([metric,slot]),metric=metric,pages=[a['page'],b['page']],
                            refs=[i,j],verdict=verdict,different=different,unknown=unknown,assumed=assumed))
    return out

if __name__=='__main__':
    run(audit,unpaired)
