"""两件由程序完成的判断：哪种写法更可能正确；哪些内容核对后一致。"""
from datetime import date
import re
from phrases import known,spaced

ERRATUM=re.compile(r'勘误|更正|已改为|应为|errat|correction|corrected',re.I)
DATE=re.compile(r'(20\d\d)\s*(?:年|[-/.])\s*(\d{1,2})(?:\s*(?:月|[-/.])\s*(\d{1,2}))?')
YES=re.compile(r'支持|提供|可以|可用|包含|available|includ|support|\bcan\b|\byes\b',re.I)
NO=re.compile(r'不支持|不提供|不可|不能|不包含|没有|无法|\bnot\b|\bno\b|unavailable|n\'t|without',re.I)

def explicit(item):
    """原文有没有直接说“支持”或“不支持”。"""
    return bool(NO.search(item['quote'])) if item['value'] is False else bool(YES.search(item['quote'])) and not NO.search(item['quote'])

def when(text):
    found=[date(int(y),int(m),int(d or 1)) for y,m,d in DATE.findall(text) if 1<=int(m)<=12 and 1<=int(d or 1)<=31]
    return max(found) if found else None

def likely(finding,refs,same):
    """返回 (更可能正确的声明下标, 理由类型, 依据所在的声明) 或 None。理由必须能在原文里核实。"""
    said=finding.get('likely')
    if not said: return None
    ref,basis,by=said.get('ref'),said.get('basis'),said.get('by',[])
    if ref not in finding['refs'] or not isinstance(by,list) or any(type(j)!=int or not 0<=j<len(refs) for j in by): raise ValueError('likely 的 ref 或 by 不是有效的下标')
    if basis=='erratum':
        if len(by)!=1 or not ERRATUM.search(refs[by[0]]['quote']): raise ValueError('likely 写了 erratum，但所引原文里没有勘误或更正')
    elif basis=='newer':
        dates={refs[j]['page']:when(refs[j]['quote']) for j in by}
        need={refs[j]['page'] for j in finding['refs']}
        if set(dates)<need or None in dates.values(): raise ValueError('likely 写了 newer，请在 by 里列出每份资料的更新日期')
        mine=dates[refs[ref]['page']]
        if any(d>=mine for k,d in dates.items() if k!=refs[ref]['page']): raise ValueError('likely 写了 newer，但所选资料的日期并不是最新')
    elif basis=='majority':
        group=[j for j in finding['refs'] if j==ref or same(j,ref)]
        if len({refs[j]['page'] for j in group})*2<=len({refs[j]['page'] for j in finding['refs']}): raise ValueError('likely 写了 majority，但这种写法不占多数')
    else: raise ValueError('likely 的 basis 只能是 erratum、newer 或 majority')
    return ref,basis,by

def agreed(pairs,refs,findings):
    """核对后一致、又没有写进 findings 的内容，自动列出。"""
    clash={j for p in pairs if p['verdict']=='conflict_candidate' for j in p['refs']}
    links={}
    for p in pairs:
        if p['verdict']=='consistent' and not set(p['refs'])&clash:
            a,b=p['refs']; links.setdefault(a,{a}).add(b); links.setdefault(b,{b}).add(a)
    done,result=set(),[]
    shown=[set(f['refs']) for f in findings if f['kind']=='match']
    for start in sorted(links):
        if start in done: continue
        group,todo=set(),[start]
        while todo:
            x=todo.pop()
            if x not in group: group.add(x); todo+=links[x]
        done|=group
        if any(group&s for s in shown) or len({refs[j]['page'] for j in group})<2: continue
        x=refs[start]
        result.append(dict(kind='match',refs=sorted(group),title=spaced(known(x['scope'].get('plan'))+str(x['metric'])),impact='',auto=True))
    return result
