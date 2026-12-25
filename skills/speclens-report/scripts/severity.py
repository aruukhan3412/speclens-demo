"""处理顺序和风险级别：先看后果，再看差距。后果由模型从固定的五类里选，级别和顺序由程序决定。"""
from decimal import Decimal
from audit import bounds
from units import CURRENCIES

ORDER=dict(conflict=0,risk=1,context=2,excluded=3,match=4)
LEVELS=dict(high=0,medium=1,low=2,na=3)
# 顺序即处理顺序。
HARM=dict(data_loss=('可能丢失数据','high'),cost=('可能多花钱或收错费','high'),wrong_plan=('可能买错套餐','medium'),
          blocked=('功能可能用不了','medium'),confusion=('只影响理解','low'))
MONEY={*CURRENCIES,*CURRENCIES.values()}

def unit(x): return str(x.get('unit','')).split('/')[0].strip()

def times(ratio): return format(ratio.quantize(Decimal('0.1')).normalize(),'f')

def difference(items):
    """(差几倍，用于同类排序；一句说明)。"""
    units={unit(x) for x in items}
    if 'bool' in units: return Decimal(0),'能不能用的说法不同'
    if 'basis' in units: return Decimal(0),'计算对象不同'
    values=[bounds(x)[1] for x in items]
    numbers=[Decimal(v) for v in (x[2] if x[0] is None else x[0] for x in values) if v is not None]
    small,large=min(numbers),max(numbers)
    if small<=0: return Decimal(0),'一处写零，另一处不是零'
    ratio=large/small
    return ratio,f'数值相差 {times(ratio)} 倍' if ratio>=2 else f'数值相差 {times((ratio-1)*100)}%'

def harm(finding,items):
    said=finding.get('harm')
    if finding['kind']=='conflict' and said!='data_loss' and {unit(x) for x in items}&MONEY: return 'cost'
    if said not in HARM: raise ValueError(f"请给「{str(finding.get('title'))[:30]}」选择后果 harm："+'、'.join(HARM))
    return said

def level(finding,items):
    kind=finding['kind']
    if kind not in ('conflict','risk'): return 'na','',(9,0)
    name=harm(finding,items)
    text,grade=HARM[name]
    rank=list(HARM).index(name)
    if kind=='conflict':
        size,gap=difference(items)
        return grade,f'{text}；{gap}',(rank,-size)
    # 还没有矛盾的提醒，不能排在确定的矛盾之上。
    return ('medium' if grade=='high' else grade),f'目前没有矛盾；{text}',(rank,0)

def ranked(findings,refs):
    """HTML 和图片共用的顺序：[(finding, 级别, 依据)]。"""
    result=[]
    for f in findings:
        if f['kind'] not in ORDER: raise ValueError('Unknown finding kind')
        if not f['refs'] or any(type(j)!=int or not 0<=j<len(refs) for j in f['refs']): raise ValueError('Bad evidence index')
        grade,why,rank=level(f,[refs[j] for j in f['refs']])
        result.append((ORDER[f['kind']],rank,(f,grade,why)))
    return [x[2] for x in sorted(result,key=lambda x:x[:2])]
