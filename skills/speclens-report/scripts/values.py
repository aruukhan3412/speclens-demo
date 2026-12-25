"""在原文里找到被比较的那个数值，用于报告中并排显示和标记。找不准时返回 None，不猜。"""
from decimal import Decimal,InvalidOperation
import re
from audit import NUM,UNIT,digits
from evidence import attached,normalize
from units import WORDS,multiplier

MONEY=re.compile(r'(?:US\$|HK\$|S\$|[¥￥$€£])\s*$')
BOUND=dict(le='最多 ',lt='少于 ',ge='至少 ',gt='超过 ')
HAN=re.compile(r'[零一二两三四五六七八九十百千]+\s*(?:个)?(?:天|日|周|月|年|小时|分钟|秒|次|人|元|块|条|张|份)|\d[\d,.]*\s*[^\d\s，。；、]{1,3}')
SEPARATOR=re.compile(r'\|?[\s:|-]*-[\s:|-]*\|?')

def cells(text):
    if not (text.startswith('|') and text.endswith('|') and text.count('|')>2) or '\\|' in text: return None
    return [c.strip() for c in text[1:-1].split('|')]

def header(page,text):
    """附件中这一行表格的表头。"""
    if not page.get('file'): return None
    lines=[normalize(x) for x in attached(page)]
    if lines.count(text)!=1: return None
    n=lines.index(text)
    while n>0 and lines[n-1].startswith('|'):
        n-=1
        if n and SEPARATOR.fullmatch(lines[n]):
            top=cells(lines[n-1])
            return top if top and len(top)==len(cells(text)) else None
    return None

def column(item,top):
    """套餐对应哪一列；对不上或不唯一时返回 None。"""
    plan=normalize(str(item.get('scope',{}).get('plan') or '')).casefold()
    if not top or not plan: return None
    names=[normalize(x).casefold() for x in top]
    for same in (lambda x:x==plan,lambda x:len(x)>1 and len(plan)>1 and (x in plan or plan in x)):
        hit=[n for n,x in enumerate(names) if n and same(x)]
        if len(hit)==1: return hit[0]
    return None

def locate(item,text):
    """数值在 text 中的起止位置。"""
    if item.get('type')=='context' or 'unit' not in item: return None
    if item['unit']=='basis':
        at=text.find(item.get('literal') or '\0')
        return (at,at+len(item['literal'])) if at>=0 else None
    if item['unit']=='bool' or item.get('op')=='range': return None
    read=digits(text)
    if len(read)!=len(text):
        # 中文数字换算后长度会变：逐个片段找回原文位置。
        hit=[m.span() for m in HAN.finditer(text) if locate(item,' '.join(digits(m[0]).split()))] if digits(text)!=text else []
        return hit[0] if len(hit)==1 else None
    try: want=Decimal(str(item['value']))
    except InvalidOperation: return None
    unit=WORDS.get(item['unit'],item['unit'])
    found=[]
    for m in NUM.finditer(read):
        raw=Decimal(m[0].replace(',',''))
        scale,word=multiplier(read[m.end():])
        if want not in (raw,raw*scale): continue
        end=m.end()+len(word)
        s=UNIT.match(read[m.end():]) or UNIT.match(read[end:])
        fits=False
        if s:
            stop=(m.end() if UNIT.match(read[m.end():]) else end)+s.end()
            fits=WORDS.get(s[1],s[1])==unit
            end=max(end,stop)
        elif word and re.match(r'\s*[次个元条张天人]',read[end:]): end+=re.match(r'\s*[次个元条张天人]',read[end:]).end()
        before=MONEY.search(read[:m.start()])
        found.append((fits,before.start() if before else m.start(),end))
    found=[x for x in found if x[0]] or found
    return found[0][1:] if len(found)==1 else None

def said(item,cell=None):
    """条目上显示的说法：优先用原文写法。"""
    if item.get('type')=='context' or 'unit' not in item: return ''
    if item['unit']=='bool':
        if cell and len(cell)<=8: return cell
        say=str(item.get('say') or '').strip()
        if say:
            if sum(.5 if ord(c)<256 else 1 for c in say)>12: raise ValueError(f'say 太长，请缩到 12 字以内：{say}')
            return say
        from judge import explicit
        if not explicit(item): raise ValueError(f"原文没有直接写支持或不支持，请用 say 写出原意，例如“仅 Enterprise”：{item['quote'][:60]}")
        return '支持' if item['value'] else '不支持'
    text=cell or item['quote']
    at=locate(item,text)
    if item['unit']=='basis': return item['literal']
    if at:
        found=text[slice(*at)].strip()
        return BOUND.get(item.get('op'),'')+(found if re.sub(r'[\d,.\s]|thousand|million|billion','',found,flags=re.I) else found+' '+item['unit'])
    number=lambda v: format(Decimal(str(v)),',f')
    value=number(item['value'])+(' 至 '+number(item['upper']) if item.get('op')=='range' else '')
    unit=item['unit']
    return BOUND.get(item.get('op'),'')+(unit+value if MONEY.match(unit) else value+' '+unit)
