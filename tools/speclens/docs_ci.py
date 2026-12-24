"""SpecLens CI: check declared documentation contracts with no model or network."""
from pathlib import Path
from collections import Counter
from decimal import Decimal
from datetime import date, datetime
import argparse, difflib, html, json, os, re, sys
from audit import FACTORS, WORDS, MONEY, fingerprint
import doc_context, policy

PATH=re.compile(r'[^\x00-\x1f\x7f`|<>\\:*?"\u202a-\u202e\u2066-\u2069]+')
DOCS=('.md','.mdx','.txt')
TYPES=dict(top={'schema','rules','scan','mode','note'},rule={'id','scope','sources','watch','ignore','replaces','note','policy'},source={'file','line','unit','values','column','note'})
NUMBER=r'(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?'
UNIT_WORD=re.compile(r'\s*('+'|'.join(sorted({*FACTORS,*WORDS},key=len,reverse=True))+r')(?![a-zA-Z])')

class Unreadable(ValueError):
    """A registered page exists but cannot be read, so nothing may be said about it."""

def relative_path(relative):
    if not isinstance(relative,str) or not PATH.fullmatch(relative):
        raise ValueError('Invalid relative path: '+repr(relative))
    path=Path(relative)
    if path.as_posix()!=relative:
        raise ValueError('Write the path in its plain form: '+path.as_posix())
    if path.is_absolute() or '..' in path.parts or path.suffix.lower() not in ('.md','.mdx','.txt','.json'):
        raise ValueError('Use relative MD, MDX, TXT or JSON files: '+relative)
    return path

def read(root,relative):
    path=relative_path(relative)
    p=root
    for part in path.parts:
        p=p/part
        if p.is_symlink():
            raise ValueError('Linked paths are not allowed')
    if not p.is_file():
        raise ValueError('Missing input: '+str(relative))
    if p.stat().st_size>2000000:
        raise Unreadable(f'{relative} 超过 2 MB，无法检查')
    try: return p.read_text(encoding='utf-8-sig')
    except UnicodeDecodeError: raise Unreadable(f'{relative} 不是 UTF-8 编码，无法读取') from None

def unique(pairs):
    if len(dict(pairs))!=len(pairs):
        raise ValueError('Duplicate JSON property')
    return dict(pairs)

def known(item,kind):
    extra=set(item)-TYPES[kind]
    if extra: raise ValueError(f"Unknown field {', '.join(sorted(map(repr,extra)))}; allowed: {', '.join(sorted(TYPES[kind]))}")

def policies(root):
    return policy.load(read(root,policy.FILE)) if (root/policy.FILE).exists() or (root/policy.FILE).is_symlink() else {}

def trial(root,base=None):
    """Report without blocking. A change cannot switch this on for itself: the earlier version must allow it too."""
    mode=lambda r:json.loads(read(r,'speclens.json')).get('mode')=='trial'
    return mode(root) and (not base or not (base/'speclens.json').is_file() or mode(base))

def contracts(root):
    data=json.loads(read(root,'speclens.json'),object_pairs_hook=unique)
    known(data,'top')
    if data.get('mode','standard') not in ('standard','strict','trial'):
        raise ValueError('mode must be standard, strict or trial')
    if type(data['schema']) is not int or data['schema']!=1 or not isinstance(data['rules'],list) or not data['rules']:
        raise ValueError('Expected schema 1 and rules')
    scan=data.get('scan',[])
    if not isinstance(scan,list) or any(not isinstance(g,str) or g.startswith('/') or '..' in g for g in scan):
        raise ValueError('scan must be a list of relative patterns such as docs/**/*.md')
    result={}
    for rule in data['rules']:
        k=rule.get('id')
        if not isinstance(k,str) or not re.fullmatch('[a-z][a-z0-9_-]{0,63}',k) or k in result:
            raise ValueError('Bad or duplicate rule id: '+repr(k))
        try:
            validate(rule)
        except KeyError as err:
            raise ValueError(f'Rule {k}: missing field {err}') from None
        except ValueError as err:
            raise ValueError(f'Rule {k}: {err}') from None
        if rule.get('watch') and not scan:
            raise ValueError(f'Rule {k}: watch needs a top-level scan list')
        result[k]=dict(rule,scan=scan) if rule.get('watch') else rule
    if data.get('mode')=='strict': result={k:dict(r,strict=True) for k,r in result.items()}
    return result

def validate(rule):
    known({k:v for k,v in rule.items() if k not in ('scan','strict')},'rule')
    if not isinstance(rule['scope'],str) or not rule['scope'].strip():
        raise ValueError('Specify the scope')
    if not isinstance(rule['sources'],list) or len(set(s['file'] for s in rule['sources']))<(1 if rule.get('policy') else 2):
        raise ValueError('Specify two or more files, or link one file to a policy')
    if 'policy' in rule and (not isinstance(rule['policy'],str) or not rule['policy']):
        raise ValueError('policy must be the id of an entry in policies.json')
    kinds={}
    for s in rule['sources']:
        known(s,'source')
        relative_path(s['file'])
        if not isinstance(s.get('column',''),str):
            raise ValueError(s['file']+': column must be the text of a table heading')
        for line in templates(s):
            if line.count('{value}')!=1 or len(line)>1000 or not line.replace('{value}','').strip():
                raise ValueError(s['file']+': each line needs one {value} and fixed context')
            if s.get('values') is None:
                # The words next to the number must agree with the declared unit.
                seen=UNIT_WORD.match(line.split('{value}')[1])
                if seen and WORDS.get(seen[1],seen[1])!=unit_of(s):
                    raise ValueError(f"{s['file']}: text says {seen[1]!r} but unit is {s['unit']!r}")
        base='enum' if s.get('values') is not None else FACTORS.get(unit_of(s),(unit_of(s),1))[0]
        kinds[s['file']]=base
    if len(set(kinds.values()))>1:
        raise ValueError('Units cannot be compared: '+', '.join(f'{f}={u}' for f,u in kinds.items()))
    for group in rule.get('watch',[]):
        if not isinstance(group,list) or not group or any(not isinstance(w,str) or not w.strip() for w in group):
            raise ValueError('watch must be a list of keyword lists')

def templates(s):
    line=s['line']
    lines=line if isinstance(line,list) else [line]
    if not lines or any(not isinstance(x,str) for x in lines):
        raise ValueError('line must be text or a list of texts')
    return lines

def unit_of(s):
    unit=s['unit']
    if not isinstance(unit,str) or not unit.strip():
        raise ValueError('Missing explicit unit')
    return WORDS.get(unit,unit)

WIDE={**{c:c-0xfee0 for r in ((0xff10,0xff1a),(0xff21,0xff3b),(0xff41,0xff5b)) for c in range(*r)},0xff0e:'.',0x3000:' '}

def clean(s):
    return ' '.join(s.translate(WIDE).split())

def visible(text):
    """Yield (line number, text), leaving out code blocks and HTML or MDX comments."""
    fence=closing=''
    blank,in_list,code,room=True,False,False,0
    head=re.match(r'---\s*\n.*?\n---\s*(?:\n|$)',text,re.S)
    skip=head[0].count('\n') if head else 0
    for n,line in enumerate(text.splitlines(),1):
        if n<=skip: continue  # page settings, not text
        t=clean(line)
        if not fence and not closing:
            wide=line.expandtabs(4)
            indent=len(wide)-len(wide.lstrip())
            mark=re.match(r'\s*(?:[-*+]|\d+[.)])\s+',wide)
            if in_list and t and not mark and (blank or code) and indent>=room+4:
                code=True; blank=False
                continue
            if mark: room=len(mark[0])
            deep=len(wide)-len(wide.lstrip())>=4
            code=bool(t) and deep and (blank or code) and not in_list or code and not t
            if t and not deep: in_list=bool(re.match(r'(?:[-*+]|\d+[.)])\s',t))
            blank=not t
            if code or blank:
                if blank: yield n,''
                continue
        if fence:
            if t.startswith(fence) and not t.strip(fence[0]): fence=''
            continue
        kept=''
        while t:
            if closing:
                _,found,t=t.partition(closing)
                if found: closing=''
                continue
            start=re.search(r'<!--|\{/\*|<pre\b[^>]*>',t,re.I)
            if not start:
                kept+=t
                break
            kept+=t[:start.start()]
            closing='-->' if start[0]=='<!--' else '*/}' if start[0]=='{/*' else '</pre>'
            t=t[start.end():]
        kept=clean(re.sub(r'~~.+?~~',' ',kept))
        m=re.match(r'^`{3,}|^~{3,}',kept)
        if m: fence=m[0]
        elif kept: yield n,kept

def paragraphs(lines):
    """Join soft-wrapped lines, so a sentence split over two lines still matches."""
    out=[]
    joined=False
    for n,t in lines:
        starts=re.match(r'(?:[-*+>]|#{1,6}|\d+[.)])\s|\|',t)
        if t and joined and not starts:
            first,text=out[-1]
            gap='' if ord(text[-1])>0x2e7f and ord(t[0])>0x2e7f else ' '
            out[-1]=(first,text+gap+t)
        elif t: out.append((n,t))
        joined=bool(t) and not t.startswith(('#','|'))
    return out

def pin(root,name,n,raw):
    """The line that really holds the number, when a sentence is wrapped over several lines."""
    number=re.search(NUMBER,raw)
    lines=[t.translate(WIDE) for t in read(root,name).splitlines()[n-1:n+9]]
    if not number or not lines or number[0] in lines[0]: return n
    for i,t in enumerate(lines):
        if i and not t.strip(): break
        if number[0] in t: return n+i
    return n

def core(t):
    """Drop list, quote, heading and bold markers and the closing full stop. Struck-out text stays marked."""
    t=re.sub(r'\*+(?=\S)|(?<=\S)\*+|__|`','',t)
    return re.sub(r'[.。]$','',re.sub(r'^(?:(?:[-*+>]|#{1,6}|\d+[.)])\s+)+','',clean(t))).strip()

def pieces(t):
    return [core(x) for x in re.split(r'(?<=[.!?])\s+|(?<=[。！？])',t) if x.strip()]

def headings(raw):
    """Line number of every table row -> the heading cells of its table."""
    out,head,block={},None,[]
    for n,t in raw+[(0,'')]:
        if t.startswith('|'):
            block.append((n,t)); continue
        if len(block)>2 and re.fullmatch(r'[|\s:-]+',block[1][1]):
            head=[clean(core(c)).casefold() for c in cells_of(block[0][1])]
            out.update({k:head for k,_ in block[2:]})
        block=[]
    return out

def row_key(text):
    text = re.sub(r'[（(](?:现行|当前|current)[）)]$', '', text.strip(), flags=re.I)
    return words_of({'磁盘上限':'最大磁盘','流量月限额':'每月流量'}.get(text, text))


def bound_cell(raw,s,line):
    """Read a table cell by its row name and column heading, so moved columns are followed."""
    old,heads=cells_of(core(line)),headings(raw)
    at=next(i for i,c in enumerate(old) if '{value}' in c)
    want=clean(core(s['column'])).casefold()
    out=[]
    for n,t in raw:
        new=cells_of(core(t)) if n in heads else None
        if new and len(new)>1 and heads[n].count(want)>1 and row_key(new[1])==row_key(old[1]):
            raise ValueError(f'第 {n} 行对应多个同名列“{want}”，无法确定目标值')
        if not new or len(new)<3 or heads[n].count(want)!=1 or row_key(new[1])!=row_key(old[1]) or not row_key(old[1]): continue
        i=heads[n].index(want)
        out.append((n,t,clean(new[i]) if i<len(new) else '',clean(old[at])))
    return out

def with_columns(root,rule):
    """Fill in the heading above each table value, as it stands in this version of the documents."""
    out=[]
    for s in rule['sources']:
        lines=templates(s)
        if 'column' not in s and s.get('values') is None and len(lines)==1 and lines[0].startswith('|'):
            try:
                n=field(root,s)['line']
                head=headings(list(visible(read(root,s['file'])))).get(n)
                at=next(i for i,c in enumerate(cells_of(core(lines[0]))) if '{value}' in c)
                if head and at<len(head) and head[at] and head.count(head[at])==1: s=dict(s,column=head[at])
            except (ValueError,OSError,KeyError): pass
        out.append(s)
    return dict(rule,sources=out)

def field(root,s):
    values=s.get('values')
    if values is not None:
        if not isinstance(values,dict) or not values or any(not isinstance(x,str) or not x for x in values.values()):
            raise ValueError('Invalid enum')
        token='|'.join(re.escape(v) for v in sorted(values,key=len,reverse=True))
    else:
        token=NUMBER
    def pattern(line):
        # {value} is compared; {_} stands for another number that this rule ignores.
        left,right=(re.escape(x).replace(re.escape('{_}'),NUMBER) for x in core(line).split('{value}'))
        return re.compile(left+'('+token+')'+right)
    patterns=[pattern(x) for x in templates(s)]
    raw_lines=list(visible(read(root,s['file'])))
    lines=[x for x in raw_lines if x[1]]
    found=[]
    if s.get('column') and values is None and templates(s)[0].startswith('|'):
        cells=bound_cell(raw_lines,s,templates(s)[0])
        for n,t,new,old in cells:
            left,right=(re.escape(x).replace(re.escape('{_}'),NUMBER) for x in old.split('{value}'))
            if m:=re.fullmatch(left+'('+token+')'+right,new): found.append((n,m[1],t,t))
        if not found and cells: raise ValueError('No line matches the rule')
        if len(found)!=len(cells):
            rows='、'.join(str(n) for n,*_ in cells)
            raise ValueError(f'同名行中的数值或单位无法统一解析（行 {rows}）')
    for group in () if found else (lines,paragraphs(raw_lines)):
        for n,t in group:
            for candidates in ([core(t)],pieces(t)):
                hits=[(n,m[1],t,c) for c in candidates for rx in patterns if (m:=rx.fullmatch(c))]
                if hits:
                    found+=hits
                    break
        if found: break
    if not found:
        near=difflib.get_close_matches(core(templates(s)[0]),[t for _,t in lines],1,0.5)
        hint=next((f'. Closest is line {n}: {t}' for n,t in lines if near and t==near[0]),'')
        raise ValueError('No line matches the rule'+hint)
    if values is None and any(len(x[1])>20 for x in found):
        raise ValueError('Oversized number')
    distinct={values[x[1]] if values is not None else Decimal(x[1].replace(',','')) for x in found}
    if len(distinct)>1:
        raise ValueError('同一文档存在多个不同数值：'+'、'.join(f'第 {n} 行为 {raw}' for n,raw,_,_ in found))
    n,raw,excerpt,piece=found[0]
    renamed=''
    if s.get('column') and excerpt.startswith('|'):
        # Read by position: stop if the heading above now names another plan.
        head=headings(raw_lines).get(n)
        if not head: raise ValueError(f"表头缺失，无法确认该数值属于“{s['column']}”")
        at=next((i for i,c in enumerate(cells_of(core(templates(s)[0]))) if '{value}' in c),0)
        now=head[at] if head and at<len(head) else ''
        a,b=PLAN_WORD.search(s['column']),PLAN_WORD.search(now)
        renamed=now if s['column'].casefold() not in head else ''
        if renamed and doc_context.expired(renamed):
            raise ValueError(f'表头包含失效声明：{renamed}')
        if head and s['column'].casefold() not in head and a and b and a[0].casefold()!=b[0].casefold():
            raise ValueError(f"表头已变更：原为“{s['column']}”，现为“{now}”")
    if values is not None:
        unit,value='enum',values[raw]
    else:
        unit,scale=FACTORS.get(unit_of(s),(unit_of(s),1))
        value=Decimal(raw.replace(',',''))*scale
    if values is None:
        # Show the unit when it stands next to the number: "64 TB", not "64".
        near=next((line.split('{value}')[1] for line in templates(s)),'')
        m=UNIT_WORD.match(near)
        raw+=' '+m[1] if m else ' '+s['unit'] if unit_of(s) in FACTORS else ''
    if unit!='enum': value=format(value.normalize(),'f')
    return dict(file=s['file'],line=pin(root,s['file'],n,raw),excerpt=excerpt,piece=piece,raw=raw,unit=unit,value=str(value),**(dict(heading=[s['column'],renamed]) if renamed else {}))

UNITS={w.casefold() for w in (*FACTORS,*WORDS) if w.isascii()}
FILLER=set('a an and are as at be by can for from in is it of on or our per that the this to up us we with you your'.split())

def words_of(t):
    """Words that carry meaning, without numbers, links and markup. Chinese text gives pairs of characters."""
    t=re.sub(r'\]\([^)]*\)',']',t.replace('{value}',' ').replace('{_}',' '))
    out=[w for w in re.findall(r'[a-z][a-z-]*',t.casefold()) if w not in FILLER and w not in UNITS]
    for run in re.findall(r'[\u3400-\u9fff]+',t): out+=[run[i:i+2] for i in range(max(1,len(run)-1))]
    return out

def alike(a,b):
    a,b=Counter(words_of(a)),Counter(words_of(b))
    if not a and not b: return 1
    return 2*sum((a&b).values())/max(1,sum(a.values())+sum(b.values()))

def cells_of(t):
    return re.split(r'(?<!\\)\|',t) if t.startswith('|') else None

NEAR=.7  # how much of the old sentence must remain before a missing number is questioned
NEW_LINE=.65  # how alike a new sentence must be before it is mentioned
PLAN_WORD=re.compile(r'\b(free|hobby|paid|starter|launch|scale|pro|plus|team|growth|business|enterprise|agent|premium|basic|standard)\b|(免费|付费|个人|基础|标准|专业|高级|团队|商业|企业|旗舰|家庭)版?',re.I)

def plan_of(text,a,b):
    """The plan a number belongs to: the nearest name before it in the sentence, or else right after it."""
    name=lambda m:(m[1] or m[2]).casefold()
    left=re.split(r'[.;。；]\s|[。；|]',text[:a])[-1]
    found=[name(m) for m in PLAN_WORD.finditer(left)]
    if found: return found[-1]
    m=PLAN_WORD.search(re.split(r'[.;,。；，|]',text[b:])[0])
    return name(m) if m else None

def around(text,a,b):
    """The words next to a number, up to the end of its clause."""
    left=re.split(r'[.;:。；：|]\s|[;。；：|]',text[:a])[-1][-60:]
    right=re.split(r'[.;:。；：|]\s|[;。；：|]',text[b:])[0][:45]
    return left+' '+right

PAST=re.compile(r'原为|原来|原先|原本|原(?=[^则因始]{0,12}$)|此前|之前|以前|曾经|曾为|过去|旧版|\b(?:formerly|previously|used to be|was|were|up from|down from|instead of)\b',re.I)
SOON=re.compile(r'即将|未来|计划于|\bupcoming\b',re.I)
NOW=re.compile(r'现在|目前|现为|现已|当前|如今|\b(?:now|currently|today)\b',re.I)
CHANGE=r'提升|提高|调整|增加|上调|下调|降低|降|扩大|改|变更|变|\b(?:increas|rais|chang|reduc|lower|upgrad|expand)\w*'
PERIODS=dict(秒=r'每秒|/\s*秒|/s(?:ec)?\b|per second',分钟=r'每分钟|/\s*分钟|/min\b|per minute',小时=r'每小时|/\s*小时|/h(?:r|our)?\b|per hour|hourly',
    天=r'每天|每日|/\s*[天日]|/day\b|per day|\ba day\b|daily',周=r'每周|每星期|/\s*周|/w(?:ee)?k\b|per week|weekly',
    月=r'每个?月|/\s*月|/mo(?:nth)?\b|per month|monthly|\ba month\b',季度=r'每(?:个)?季度?|/\s*季度?|/quarter\b|per quarter|quarterly',年=r'每年|/\s*年|/y(?:ea)?r\b|per year|yearly|annual')
UPPER=re.compile(r'[≤<＜]|最大|最多|最高|至多|不超过|不得超过|上限|以内|\b(?:maximum|max|at most|up to|no more than|limited to)\b',re.I)
LOWER=re.compile(r'#\s*(?:[A-Za-z]+|小时|天)?\s*起(?!来)|[≥>＞]|#\s*[A-Za-z]*\s*\+|最小|最少|最低|至少|不低于|不少于|下限|以上|起步|\b(?:at least|minimum|no less than|or more)\b',re.I)
BASIS=dict(工作区=r'每(?:个)?工作区|/\s*工作区|(?:per|each|/)\s*workspace\b',
    设备=r'每(?:台|个)?设备|/\s*设备|(?:per|each|/)\s*device\b',
    服务器=r'每(?:台|个)?服务器|/\s*服务器|(?:per|each|/)\s*server\b',
    集群=r'每(?:个)?集群|/\s*集群|(?:per|each|/)\s*cluster\b',
    实例=r'每(?:个)?实例|/\s*实例|(?:per|each|/)\s*instance\b',
    用户=r'每(?:个)?(?:用户|人|成员|席位|账户|账号)|/\s*(?:用户|人|成员|席位|账户|账号)|(?:per|each|/)\s*(?:user|member|seat|account)\b',
    项目=r'每(?:个)?项目|/\s*项目|(?:per|each|/)\s*project\b',合计=r'共享|共用|合计|总共|\b(?:shared|combined|in total)\b',团队=r'每(?:个)?(?:团队|组织)|/\s*(?:团队|组织)|(?:per|each|/)\s*(?:team|org(?:ani[sz]ation)?)\b',
    地区=r'每(?:个)?(?:地区|区域)|/\s*(?:地区|区域)|(?:per|each|/)\s*region\b',分支=r'每(?:个)?分支|/\s*分支|(?:per|each|/)\s*branch\b')
LIMITS=dict(约数=r'约|大概|大致|接近|将近|左右|\b(?:about|approximately|approx|roughly|around)\b',地域或对象限制=r'仅限|只限|限于|限首个|仅适用|\b(?:only (?:for|in)|limited to customers)\b',
    除外条件=r'不含|不包括|除外|\b(?:excluding|except|not including)\b',优惠或试用=r'测试期|试用|首月|首年|限时|促销|含赠送|含赠额|内测|公测|\b(?:trial|beta|preview|promotion|first month)\b',倍数=r'\d?\s*[倍]|\b(?:twice|double)\b',额外=r'额外|另加|\b(?:additional|extra)\b',期限=r'截至|截止|有效期|\b(?:through|until|expires?)\b[^.;]{0,12}\d{4}')
RANGE=re.compile(r'\d\s*(?:[A-Za-z%]+|小时|天)?\s*(?:[-–—~～至到]|\bto\b)\s*[$€£¥]?\s*$')
DENY=re.compile(r'不再|并非|不是|取消|暂停|停止|停用|停售|废止|作废|暂不提供|已失效|废弃|下线|\b(?:discontinued|removed|suspended|deprecated)\b|\b(?:no longer|not)\b',re.I)

# Only dates attached to an effective-time phrase govern a nearby claim.
EFFECTIVE = re.compile(
    r'(?:自|从|将于|于|(?=20\d\d\s*年[^。]{1,14}日起)|\b(?:effective(?: on)?|starting|from|as of)\s+)'
    r'\s*(20\d{2})(?:\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日|-(\d{2})-(\d{2}))(?!\d)', re.I)


def effective_date(text):
    matches = list(EFFECTIVE.finditer(text))
    if not matches:
        return None
    year, month, day, iso_month, iso_day = matches[-1].groups()
    try:
        return date(int(year), int(month or iso_month), int(day or iso_day))
    except ValueError:
        return None


def tense(text,a,b):
    """Whether the words tie this number to an earlier or a later time. The current value gives ''."""
    left=re.split(r'[。；;，,（(]|\.\s',text[:a])[-1]
    left=left[max([m.start() for m in NOW.finditer(left)] or [0]):]
    right=re.split(r'[。；;，,（()）]|\.\s',text[b:])[0]
    if re.match(r'\s*\S{0,12}\s*[（(]\s*(?:旧|原|已废弃|old|former|formerly|previous|previously|deprecated)[值价]?\s*[)）]',text[b:],re.I): return 'past'  # 60 TB（旧）
    if NOW.match(left) : return ''
    if re.search(r'(?:从|由)\s*[$€£¥]?\s*$',left) and re.search(r'^.{0,24}?(?:'+CHANGE+r')[^\d]{0,8}(?:至|到|为)',right): return 'past'
    if re.search(r'\bfrom\s*[$€£¥]?\s*$',left,re.I) and re.search(CHANGE,left,re.I) and re.search(r'\bto\b',right): return 'past'
    if PAST.search(left) or re.match(r'\s*\S{0,12}\s*(?:previously|before)\b',right): return 'past'
    whole=re.split(r'[。；;（(]|\.\s',text[:a])[-1]
    stamp = effective_date(whole)
    if stamp and stamp > date.today():
        return stamp.isoformat()
    year=re.search(r'(20\d\d)\s*年[^。；，,]{0,10}(?:起|开始|后)|\b(?:starting|effective|from|as of)\b[^.;]{0,20}\b(20\d\d)\b',whole,re.I)
    if year and int(year[1] or year[2])>date.today().year: return (year[1] or year[2])+' 年起'
    return '未来' if SOON.search(left) else ''

def sense(text,a,b):
    """Period, limit and denial stated for the number: first in its own clause, else in the sentence."""
    own=re.split(r'[。；;，,]|\.\s',text[:a])[-1]+' # '+re.split(r'[。；;，,]|\.\s',text[b:])[0]
    find=lambda t,group=PERIODS:{k for k,rx in group.items() if re.search(rx,t,re.I)}
    whole=re.split(r'[。；;]|\.\s',text[:a])[-1]+' # '+re.split(r'[。；;]|\.\s',text[b:])[0]
    return dict(basis=find(own,BASIS),bases=find(text,BASIS),limits=find(whole,LIMITS),span=bool(RANGE.search(text[:a])),own=find(own),period=find(own) or find(text),upper=bool(UPPER.search(own)),lower=bool(LOWER.search(own)),deny=bool(DENY.search(own) or doc_context.expired(whole) or '暂不提供' in whole))

def find_all(text,group):
    return {k for k,rx in group.items() if re.search(rx,text,re.I)}

def same_basis(line,text,a,b):
    at=line.index('{value}')
    return bool(sense(line,at,at+7)['basis']&sense(text,a,b)['basis'])

TERMS=('统计周期','计算对象')

def marks_of(text):
    """Every period and basis named in a sentence."""
    return find_all(text,PERIODS)|find_all(text,BASIS)

def shift(line,text,a,b):
    """Say how the meaning changed when the number stayed the same, or ''."""
    at=line.index('{value}')
    old,new=sense(line,at,at+7),sense(text,a,b)
    say=lambda x:'、'.join('共享或合计' if k=='合计' else '每'+k for k in sorted(x))
    why=[]
    if (old['own'] or new['own']) and old['period'] and new['period'] and not old['period']&new['period']:
        why.append(f"{TERMS[0]}由“{say(old['period'])}”变为“{say(new['period'])}”")
    elif new['own']-find_all(line,PERIODS): why.append(f"{TERMS[0]}新增“{say(new['own']-find_all(line,PERIODS))}”")
    if new['basis']-old['bases']: why.append(f"{TERMS[1]}变为“{say(new['basis'])}”")
    if old['own'] and not new['period']:
        why.append('原统计周期未再说明')
    if old['basis'] and not new['bases']: why.append('原计算对象未再说明')
    if old['upper'] and not new['upper'] and not new['lower']: why.append('原上限约束未再说明')
    if old['lower'] and not new['lower'] and not new['upper']: why.append('原下限约束未再说明')
    if old['deny'] and not new['deny']: why.append('原否定条件未再说明')
    charge = r'超出后(?:免费|不收费|立即封停|停止服务|按小时计费)|不再收费|免收|不再收取|免费使用|no (?:extra )?charge'
    if re.search(charge,text,re.I) and not re.search(charge,line,re.I):
        why.append('计费条件变化')
    if '不足' in text and '不足' not in line: why.append('新增不足条件')
    if new['deny'] and not old['deny']: why.append('出现否定表述')
    if new['lower'] and not old['lower']: why.append('约束由上限变为下限' if old['upper'] else '新增下限约束')
    if new['upper'] and not old['upper']: why.append('约束由下限变为上限' if old['lower'] else '新增上限约束')
    if new['span'] and not old['span']: why.append('由单一数值变为区间')
    if new['limits']-old['limits']: why.append('新增限定条件：'+'、'.join(sorted(new['limits']-old['limits'])))
    return '；'.join(why)

CN=dict(zip('零一二三四五六七八九',range(10)),两=2,十=10,百=100)
CN_NUMBER=re.compile(r'(?<![第每近几数一二两三四五六七八九十百零])([一二两三四五六七八九十百零]+)(?=\s*(?:个月|小时|分钟|[天周年秒]|[KMGTP]i?B\b))')

def digits(text):
    """Write Chinese numerals in front of a unit as digits, so 七天 reads like 7 天."""
    def value(t):
        total=now=0
        for c in t:
            if CN[c]>=10: total,now=total+(now or 1)*CN[c],0
            else: now=CN[c]
        return total+now
    return CN_NUMBER.sub(lambda m:f' {value(m[1])} ',text)

def same_kind(text,s,line,cell=False):
    """Numbers written with the same currency sign or unit as the rule's number: value, text, likeness of the words around it."""
    left,right=line.split('{value}')
    money=re.search(r'[$€£¥]\s*$',left)
    unit=unit_of(s)
    home=around(line,len(left),len(left)+7)
    out=[]
    for m in re.finditer(r'(?<![A-Za-z0-9_.,])'+NUMBER+r'(?![A-Za-z0-9_]*\d)',text):
        before,after=text[:m.start()],text[m.end():]
        found=UNIT_WORD.match(after)
        kind=WORDS.get(found[1],found[1]) if found else None
        if money: ok=bool(re.search(r'(?<![A-Za-z])'+re.escape(money[0].strip())+r'\s*$',before))  # S$ is not $
        elif unit in FACTORS: ok=kind is not None and FACTORS[kind][0]==FACTORS[unit][0]
        else:
            # The word after the number says what is counted: "10 snapshots", "16 CU".
            want,near=words_of(right[:40])[:3],words_of(after[:40])[:3]
            ok=not found and not re.search(r'[$€£¥]\s*$',before) and (bool(want) and want[0] in near or bool(near) and near[0] in want)
        if not ok: continue
        here=around(text,m.start(),m.end())
        # "Free ... 5 GB" is never the new wording of "paid ... 100 GB".
        mine,theirs=plan_of(line,len(left),len(left)+7),plan_of(text,m.start(),m.end())
        if mine and theirs and mine!=theirs and not cell: continue  # in a table the heading names the plan
        scale=FACTORS[kind][1] if kind and unit in FACTORS else FACTORS.get(unit,(unit,1))[1]
        raw=(money[0].strip() if money else '')+m[0]+(' '+found[1] if found else '')
        sign=-1 if re.search(r'(?:^|[^\w)\]])[-−]\s*[$€£¥]?$',before) else 1
        if sign<0: raw='-'+raw
        out.append((sign*Decimal(m[0].replace(',',''))*scale,raw,alike(home,here) if words_of(home) else -1,m.start(),m.end()))  # -1: nothing next to the number to compare
    return out

def row_likeness(old,new,at=None):
    """Same table row: the same columns, and the same name or otherwise the same cells."""
    if len(old)!=len(new): return 0
    if row_key(old[1]) and row_key(old[1])==row_key(new[1]): return .9
    rest=[re.sub(NUMBER,'#',core(c).replace('{value}','#').replace('{_}','#')) for i,c in enumerate(old) if i>1 and i!=at],[re.sub(NUMBER,'#',core(c)) for i,c in enumerate(new) if i>1 and i!=at]
    return .7 if set(row_key(old[1]))&set(row_key(new[1])) and [clean(c) for c in rest[0]]==[clean(c) for c in rest[1]] else 0

def reworded(root,rule,s,taken):
    """Find a sentence that was rewritten or moved. Returns every number it may hold, never a guess about which."""
    if s.get('values') is not None: return None
    files=[s['file']]
    if not (root/s['file']).is_file():
        # The page was renamed: look through the pages next to the ones this rule knows.
        tops={Path(x['file']).parts[0] for x in rule['sources']}
        files=[p.relative_to(root).as_posix() for p in sorted((root/tops.pop()).rglob('*')) if p.suffix.lower() in DOCS and p.is_file() and not p.is_symlink()] if len(tops)==1 else []
    best,close_by=[],[]
    for name in files:
        try: raw=list(visible(read(root,name)))
        except Unreadable: continue
        heads=headings(raw) if s.get('column') else {}
        seen=set()
        for n,t in [x for x in raw if x[1]]+paragraphs(raw):
            for piece in map(digits,[t] if t.startswith('|') else pieces(t)):
                if piece in seen or (name,n) in taken or '~~' in piece: continue
                seen.add(piece)
                if not piece.startswith('|') and not any(same_kind(piece,s,x) for x in templates(s) if not cells_of(x)):
                    for x in templates(s):
                        if cells_of(x): continue
                        a,b=Counter(words_of(x)),Counter(words_of(piece))
                        # Most of the old sentence is still here, but the number is not.
                        if sum(a.values())>3: close_by.append((min(sum((a&b).values())/sum(a.values()),alike(x,piece)+.15),name,n,piece))
                if not re.search(r'\d',piece): continue
                for line in templates(s):
                    old,new=cells_of(line),cells_of(piece)
                    if bool(old)!=bool(new): continue
                    if old:
                        score=row_likeness(old,new,next(i for i,c in enumerate(old) if '{value}' in c))
                        if not score: continue
                        at=next(i for i,c in enumerate(old) if '{value}' in c)
                        if len(files)>1 and not s.get('column'): continue  # another page: the same row name is not enough
                        if s.get('column'):
                            want=clean(core(s['column'])).casefold()
                            if heads.get(n,[]).count(want)==1: at=heads[n].index(want)
                            elif len(files)>1: continue
                        at_old=next(i for i,c in enumerate(old) if '{value}' in c)
                        found=same_kind(new[at],s,old[at_old],bool(s.get('column'))) if at<len(new) else []
                        if not found and score==.9: close_by.append((1,name,n,piece))  # the cell is there, its number is not
                        for v,shown,_,x,y in found:
                            best.append((score,name,n,piece,v,shown,tense(new[at],x,y),shift(old[1]+' '+old[at_old],new[1]+' '+new[at],x+len(new[1])+1,y+len(new[1])+1),False,x,same_basis(old[at_old],new[at],x,y)))
                    else:
                        a,b=words_of(line),words_of(piece)
                        both=sum((Counter(a)&Counter(b)).values())
                        whole=max(2*both/max(1,len(a)+len(b)),.9*both/max(1,len(b)) if both>2 else 0)
                        kept={v for v,*_ in same_kind(line.replace('{value}','').replace('{_}',''),s,line)}
                        for v,shown,near,x,y in same_kind(piece,s,line):
                            at=line.index('{value}')
                            mine=plan_of(line,at,at+7)
                            if near>=0 and len(files)==1 and mine and mine==plan_of(piece,x,y): near+=.2  # same plan, same page, same unit
                            best.append(((whole+near)/2 if near>=0 else whole,name,n,piece,v,shown,tense(piece,x,y),shift(line,piece,x,y),v in kept,x,same_basis(line,piece,x,y)))
    floor=.5 if len(files)==1 else .8
    best=sorted((b for b in best if b[0]>=floor),key=lambda x:-x[0])
    if not best:
        near=max(close_by,default=None)
        if near and near[0]>=NEAR: return dict(file=near[1],line=near[2],excerpt=near[3],error='存在相近语句，但其中没有可识别的数值')
        return None
    today=[b for b in best if not b[6]]
    if not today or best[0][0]>today[0][0]+.15:
        _,name,n,piece,_,shown,when=best[0][:7]
        return dict(file=name,line=n,excerpt=piece,error='仅找到'+('历史' if when=='past' else '尚未生效的')+f'数值 {shown}，缺少当前数值')
    close=[b for b in today if b[0]>today[0][0]-.08]
    # Numbers the old sentence already gave next to {value} belong to something else.
    close=[b for b in close if not b[8]] or close
    _,name,n,piece=close[0][:4]
    if len({b[4] for b in close})>1:
        # "1 GB per project, 20 GB in total" for a rule that was per project
        kept=[b for b in close if b[10]]
        if len({b[4] for b in kept})==1: close=kept
    if len({b[4] for b in close})>1 and all(b[3]==piece for b in close):
        ordered=sorted(close,key=lambda b:b[9])
        for line in templates(s):
            part=cells_of(line)
            if part: part=next(c for c in part if '{value}' in c)
            k=in_order(part or line,s,ordered)
            if k is not None: close=[ordered[k]]; break
    return dict(old=set().union(*(marks_of(x) for x in templates(s))),file=name,line=pin(root,name,n,close[0][5]),excerpt=piece,piece=piece,options={b[4]:b[5] for b in close},shifts={b[4]:b[7] for b in close if b[7]},note='表述已调整')

def added(old,new):
    """Sentences with a number that this change wrote."""
    split=lambda t:[t] if t.startswith('|') else pieces(t)
    before={core(digits(p)) for _,t in visible(old) for p in split(t)}
    before|={core(p) for _,t in paragraphs(list(visible(old))) for p in split(t)}
    out={}
    raw=list(visible(new))
    for n,t in paragraphs(raw)+raw:
        for p in split(t):
            p=digits(p)
            if re.search(r'\d',p) and core(p) not in before and not any(core(p) in core(q) and m<=n<=m+9 for m,q in out.values()): out[n,core(p)]=(n,p)
    return sorted(out.values())

def newcomers(rule,result,name,fresh,heads=None):
    """New sentences that seem to be about the rule but give another number. A hint, not a verdict."""
    good=[h for h in result['evidence'] if h.get('value') and h['unit']!='enum']
    if result['state']!='match' or len(good)<(1 if rule.get('policy') else 2): return []
    value=Decimal(good[0]['value'])
    cited={(h['file'],core(h.get('piece') or h['excerpt'])) for h in good}
    lines={(h['file'],h['line']) for h in good}
    lost=any('gone' in h and h['file']==name for h in result['evidence'])  # its own sentence is no longer found
    out=[]
    plan_words=lambda t:(lambda u:set(re.findall(r'[\u3400-\u9fff]',u))|{w for w in words_of(u) if w.isascii()})(UPPER.sub(' ',PLAN_WORD.sub(' ',t)))
    topic,plan_=plan_words(rule['scope']),PLAN_WORD.search(rule['scope'])
    def scoped():
        for n, piece in fresh:
            if not piece.startswith('|') and len(doc_context.topics(piece)) > 1 and '，' in piece:
                for clause in doc_context.statements(piece, rule['scope']):
                    yield n, clause
            else:
                yield n, piece
    for n,piece in scoped():
        if (name,core(piece)) in cited or re.search(r'\bfrom\b.{1,25}\bto\b|从.{1,15}到',piece) and not re.search(CHANGE,piece,re.I): continue
        top=None
        b=cells_of(piece)
        for s in rule['sources']:
            if s.get('values') is not None: continue
            for line in templates(s):
                a=cells_of(line)
                if bool(a)!=bool(b): continue
                if a:
                    if not words_of(a[1]) or words_of(a[1])!=words_of(b[1]): continue
                    at=to=next(i for i,c in enumerate(a) if '{value}' in c)
                    names=(heads or {}).get(n,[])
                    if s.get('column') and names.count(clean(core(s['column'])).casefold())==1: to=names.index(clean(core(s['column'])).casefold())
                    elif len(a)!=len(b) or s.get('column') and names: continue
                    if to>=len(b): continue
                    found=[(.9,v,x,tense(b[to],i,j)) for v,x,_,i,j in same_kind(b[to],s,a[at],bool(s.get('column')))]
                else:
                    whole=alike(line,piece)
                    at=line.index('{value}')
                    found=[]
                    for v,x,near,i,j in same_kind(piece,s,line):
                        score=(whole+near)/2 if near>=0 else whole
                        mine,theirs=plan_of(line,at,at+7),plan_of(piece,i,j)
                        if mine and mine==theirs:
                            # "专业版备份保留 2 天" restates one clause of a longer sentence.
                            a_,b_=(re.split(r'[，,；;。]',t[:p])[-1]+' '+re.split(r'[，,；;。]',t[q:])[0] for t,p,q in ((line,at,at+7),(piece,i,j)))
                            strip=lambda t:PLAN_WORD.sub(' ',t)
                            if len(words_of(strip(a_)))>2: score=max(score,.9*alike(strip(a_),strip(b_)))
                        if (name,n) in lines and re.search(CHANGE,piece[:i],re.I): score=max(score,.9)  # "...现已提升至 64 TB" right after the rule's sentence
                        if lost and mine and mine==theirs and set(words_of(PLAN_WORD.sub(' ',line)))&set(words_of(PLAN_WORD.sub(' ',piece))): score=max(score,NEW_LINE)
                        if score>=NEW_LINE: found.append((score,v,x,tense(piece,i,j)))
                if not b and len(topic)>1 and plan_:
                    # The rule's own title names the subject and the plan.
                    for v,x,_,i,j in same_kind(piece,s,'{value} '+str(s['unit'])) if unit_of(s) in FACTORS else ():
                        if (topic<=plan_words(piece) and plan_of(piece,i,j)==(plan_[1] or plan_[2]).casefold()
                                or doc_context.explicit_match(rule['scope'], piece) and not doc_context.NON_POLICY.search(piece)
                                and re.search(r'limit|quota|上限|只保存', piece, re.I)):
                            found.append((.7,v,x,tense(piece,i,j)))
                found=[f for f in found if f[3]!='past']
                if found and (top is None or max(found)[0]>top[0]):
                    other=[f for f in found if f[1]!=value]
                    best=max(other or found)
                    top=(best[0],{best[1]},best[2],best[3])
        if top and top[0]>=NEW_LINE and value not in top[1]:
            out.append(dict(file=name,line=n,raw=top[2]+(f'（{top[3]}）' if top[3] else ''),excerpt=piece,score=round(top[0],2),expected=good[0]['raw']))
    return out

def repeats(rule,hits,text):
    """The line only restates the value every registered page gives."""
    agreed={Decimal(h['value']) for h in hits if 'value' in h and h['unit']!='enum'}
    s=next((s for s in rule['sources'] if s.get('values') is None),None)
    if len(agreed)!=1 or not s or unit_of(s) not in FACTORS: return False
    found=same_kind(text,s,'{value} '+s['unit'])
    return len(re.findall(NUMBER,text))==len(found)>0 and {v for v,*_ in found}==agreed and not any(tense(text,x,y) or shift('最大 {value}',text,x,y) for *_,x,y in found)

def strays(root,rule,hits):
    """Numeric lines that mention the watched keywords but no rule source covers."""
    known={(h['file'],h.get('line')) for h in hits}
    ignored={core(x) for x in rule.get('ignore',[])}
    out=[]
    for name in sorted({p.relative_to(root).as_posix() for g in rule.get('scan',[]) for p in root.glob(g) if p.is_file()}):
        try:
            lines=list(visible(read(root,name)))
        except ValueError as err:
            out.append(dict(file=name,error='Cannot scan: '+str(err)))
            continue
        for n,t in lines:
            low=t.casefold()
            if any(core(t) in core(h.get('excerpt','')) for h in hits if h['file']==name and t): continue
            if (name,n) not in known and core(t) not in ignored and re.search(r'\d',t) and \
               any(all(w.casefold() in low for w in group) for group in rule['watch']) and not repeats(rule,hits,digits(t)):
                out.append(dict(file=name,line=n,excerpt=t,error='Unmapped line about this rule'))
    return out

def in_order(line,s,options):
    """Several numbers, as many as the rule's own line has: the compared one keeps its place in the order."""
    marks=re.findall(r'\{(?:value|_)\}',line)
    filled=re.sub(r'\{(value|_)\}',lambda m,i=iter(range(len(marks))):str(9000+next(i)),line)
    at=marks.index('{value}')
    same=[re.search(r'900\d',x[1])[0] for x in same_kind(filled.replace(str(9000+at),'{value}',1).replace('{value}',str(9000+at)),s,line) if re.search(r'900\d',x[1])]
    return same.index(str(9000+at)) if str(9000+at) in same and len(same)==len(options)>1 else None

def settle(hits):
    """Read each document on its own. Several possible numbers are a question for a person, never a guess."""
    for h in hits:
        if 'options' not in h: continue
        options,shifts=h.pop('options'),h.pop('shifts')
        if len(options)>1: h['error']='表述已调整，存在多个数值，无法确定对应项：'+'、'.join(options.values())
        else:
            (value,raw),=options.items()
            if value in shifts: h['shift'],h['kept'],h['adds']=shifts[value],(value,raw),marks_of(h['piece'])-h['old']
            if value in shifts: h['error']=f'表述含义可能改变：{shifts[value]}（{raw}）'
            else: h.update(value=str(value),raw=raw)
        h.pop('old',None)

def check(root,rule):
    hits=[]
    for source in rule['sources']:
        try:
            hits.append(field(root,source))
        except Unreadable: raise
        except (ValueError,OSError,KeyError) as err:
            hits.append(dict(file=source['file'],error=str(err)))
    if any('error' in h for h in hits):
        taken={(h['file'],h['line']) for h in hits if 'line' in h}
        for i,(s,h) in enumerate(zip(rule['sources'],hits)):
            if h.get('error','').startswith(('No line','Missing')):
                if new:=reworded(root,rule,s,taken): hits[i]=dict(new,unit=FACTORS.get(unit_of(s),(unit_of(s),1))[0])
                else: h['gone']='文档不存在' if h['error'].startswith('Missing') else '未找到对应语句'
        settle(hits)
        moved=[h for h in hits if 'shift' in h]
        rest=[(s,h) for s,h in zip(rule['sources'],hits) if 'shift' not in h and 'gone' not in h]
        fresh=set.intersection(*(h['adds'] for h in moved)) if moved else set()
        if fresh and all(x.startswith(TERMS) for h in moved for x in h['shift'].split('；')) and len({h['shift'] for h in moved})==1 and all('value' in h and Decimal(h['value'])==moved[0]['kept'][0] and fresh<=(marks_of(h.get('piece') or h['excerpt'])) for _,h in rest) and len({h['kept'][0] for h in moved})==1 and len(moved)+len(rest)>1:
            for h in moved:
                h.pop('error'); h.update(value=format(h['kept'][0].normalize(),'f'),raw=h['kept'][1],note='含义已同步变化：'+h['shift'])
        for h in hits: h.pop('kept',None); h.pop('adds',None)
    good=[h for h in hits if 'value' in h]
    if not rule.get('strict') and len(good)>1 and len({h['unit'] for h in good})==1 and all(h.get('unit')!='enum' for h in good):
        # Two or more documents still say it. A sentence that is simply gone is worth a note, not a stop.
        for h in hits:
            if 'gone' in h: h['note']=h['gone']
    for h in hits:
        if 'error' in h and 'gone' not in h: h.pop('note',None)
    if any('error' in h and 'note' not in h for h in hits) or len({h['unit'] for h in good})>1:
        state='review'
    else:
        values=[h['value'] if h['unit']=='enum' else Decimal(h['value']) for h in good]
        state='match' if len(set(values))==1 else 'conflict'
    if rule.get('watch'):
        extra=strays(root,rule,hits)
        if extra and state=='match': state='unmapped'
        hits+=extra
    return dict(state=state,scope=rule['scope'],evidence=hits)

def value_key(hit):
    if 'value' not in hit or hit.get('unit') == 'enum':
        return hit.get('value')
    return Decimal(hit['value'])


CURRENCY = '|'.join(sorted(map(re.escape, MONEY), key=len, reverse=True))
MONEY_AFTER = re.compile(r'\s*(' + CURRENCY + r')(?![A-Za-z])', re.I)
MONEY_BEFORE = re.compile(r'(?<![A-Za-z])(' + CURRENCY + r')\s*$', re.I)


def context_amount(text, match, hit):
    """Return equivalent / different / currency / unrelated, never convert FX."""
    before, after = text[:match.start()], text[match.end():]
    amount = Decimal(match[0].replace(',', ''))
    if hit['unit'] in MONEY:
        money = MONEY_AFTER.match(after) or MONEY_BEFORE.search(before)
        if not money:
            return None
        currency, scale = MONEY[money[1].upper()]
        base, multiplier = MONEY[hit['unit']]
        if currency != base:
            return 'currency'
        same = amount * scale == value_key(hit) * multiplier
    else:
        unit = UNIT_WORD.match(after)
        if not unit:
            return None
        factor = FACTORS.get(WORDS.get(unit[1], unit[1]))
        if not factor or factor[0] != hit['unit']:
            return None
        same = amount * factor[1] == value_key(hit)
    return 'equivalent' if same else 'different'


def context_changes(prev, cur, page, strict):
    """Review changed context, without treating it as a replacement fact."""
    if not cur or cur['state'] != 'match':
        return []
    prior = {h['file']: h for h in (prev or {}).get('evidence', []) if 'value' in h}
    results = []
    for hit in cur['evidence']:
        name = hit['file']
        if 'value' not in hit:
            continue
        for note in doc_context.changes(page(False, name) if name in prior else None, page(True, name),
                                        prior.get(name), hit, cur['scope']):
            text = digits(core(note['text']))
            correction = equivalent = currency = False
            future = None
            if not note['removed'] and doc_context.assertion(text):
                for m in re.finditer(NUMBER, text):
                    relation = context_amount(text, m, hit)
                    if not relation:
                        continue
                    prefix = text[:m.start()]
                    stamp = effective_date(prefix)
                    # Preserve year-only announcements without inventing a month or day.
                    year = re.search(r'(?:将于|自|从)\s*(20\d{2})\s*年', prefix)
                    if not stamp and year and int(year[1]) > date.today().year:
                        future = year[1] + ' 年'
                        continue
                    if stamp and stamp > date.today():
                        future = stamp.isoformat()
                        continue
                    if tense(text, *m.span()):
                        continue
                    if relation != 'equivalent':
                        correction = True
                        currency = relation == 'currency'
                        break
                    equivalent = True
            expired = not note['removed'] and bool(doc_context.expired(text))
            if (equivalent and not correction and not expired and not doc_context.LIMIT.search(text)
                    and not any(find_all(text, group) for group in (BASIS, LIMITS, PERIODS))
                    and not DENY.search(text) and len(re.findall(NUMBER, text)) == 1):
                continue
            if not correction and not expired and not note['removed'] and not doc_context.LIMIT.search(text):
                if any(tense(text, *m.span()) == 'past' for m in re.finditer(NUMBER, text)):
                    continue
            if not (correction or expired or future) and note['lifecycle'] in ('persistent','observed'):
                continue
            note['fingerprint'] = fingerprint([cur['scope'], name, note['kind'], text])
            note['blocking'] = bool(strict or correction or expired)
            note['reason'] = ('附近更正使用不同币种，需核对' if currency else
                              '附近存在不同数值的更正' if correction else
                              '条款可能已失效' if expired else
                              f'计划于 {future} 生效，请确认' if future else '适用范围可能变化')
            results.append(note)
    return results


def context_label(note):
    action = dict(persistent='仍未解决', observed='当前发现', introduced='新增', removed='已移除')[note['lifecycle']]
    return (f"{note['kind']}{action}，{note['reason']}（第 {note['reference']} 行，"
            f"{note['raw']}）：{note['text']}")


def follow(guard,cur):
    """The old rule cannot find its sentence, but the new rule reads the same page and the same value there: replaced, not lost."""
    if cur['state']!='match': return guard
    value={h['file']:value_key(h) for h in cur['evidence'] if 'value' in h}
    agreed={value_key(h) for h in guard['evidence'] if 'value' in h}
    for h in guard['evidence']:
        if 'gone' in h and h['file'] in value and agreed<={value[h['file']]}: h['note']='已由新规则接替'
    if guard['state']=='review' and all('note' in h or 'value' in h for h in guard['evidence']): guard['state']='match'
    return guard

def footnotes(h):
    return len(re.findall(r'(?<!\*)\*(?!\*)',re.sub(r'^\s*\*\s','',h['excerpt'])))%2,re.findall(r'[†‡¹²³]|\[\^',h['excerpt'])

def rewritten(prev,cur):
    """Registered sentences whose words changed in this version while the number stayed the same."""
    unit=re.compile(r'#(?:\s*(?:'+'|'.join(sorted(map(re.escape,{*FACTORS,*WORDS}),key=len,reverse=True))+r')(?![A-Za-z]))?')
    def words(h):
        t=digits(h.get('piece') or h['excerpt'])
        cells,number=cells_of(t),re.search(NUMBER,h['raw'])
        if cells: t=' '.join([cells[1]]+[c for c in cells[2:] if number and number[0] in c][:1])  # this row's name and this value's cell
        return Counter(words_of(unit.sub(' ',re.sub(NUMBER,'#',core(t)))))
    out=[]
    for a,b in zip(prev['evidence'],cur['evidence']):
        if 'value' not in a or 'value' not in b or a['unit']=='enum': continue
        if Decimal(a['value'])!=Decimal(b['value']): continue
        old,new=(h.get('piece') or h['excerpt'] for h in (a,b))
        if b.get('heading') and not a.get('heading'): old,new='表头：'+b['heading'][0],'表头：'+b['heading'][1]
        elif words(a)==words(b) and footnotes(a)==footnotes(b): continue
        elif words(a)==words(b): new=b['excerpt']
        out.append(dict(file=b['file'],line=b['line'],old=old,new=new,raw=b['raw']))
    return out

def compare(root,base=None):
    new=contracts(root)
    old=contracts(base) if base else {}
    table,old_table=policies(root),policies(base) if base else {}
    # The link to an approved value is judged on its own; it does not change what the rule reads.
    links,old_links=({k:r.get('policy') for k,r in x.items()} for x in (new,old))
    new,old=({k:{a:b for a,b in r.items() if a!='policy'} for k,r in x.items()} for x in (new,old))
    out=[]
    # "replaces" renames a rule; the old wording is still checked under the new name.
    pages = {}
    def page(candidate, name):
        key = candidate, name
        if key not in pages:
            pages[key] = doc_context.Page(visible(read(root if candidate else base, name)))
        return pages[key]

    claimed=set()
    for k,r in new.items():
        if r.get('replaces') in old and r['replaces'] not in new and k not in old:
            claimed.add(r['replaces']); old[k]=old[r['replaces']]; old_links[k]=old_links[r['replaces']]
    for k in sorted(new.keys() | old.keys()):
        was=with_columns(base,old[k]) if k in old else None
        prev=check(base,was) if was else None
        cur=check(root,was if was and old[k]==new.get(k) else new[k]) if k in new else None
        if k in claimed: continue
        before=prev['state'] if prev else None
        after=cur['state'] if cur else None
        if cur is None: status='removed'
        elif prev and old[k]!=new[k]: status='contract_changed'
        elif after in ('review','unmapped'): status=after
        elif after=='conflict':
            status='introduced' if before=='match' else ('persists' if before=='conflict' else 'conflict')
        elif before=='conflict': status='aligned'
        elif before=='review': status='readable'
        elif prev and any('value' in a and 'value' not in b for a,b in zip(prev['evidence'],cur['evidence'])): status='reduced'
        elif prev and [value_key(x) for x in prev['evidence']]!=[value_key(x) for x in cur['evidence']]: status='changed_together'
        else: status='match'
        # Contract edits cannot certify a fix; run both versions against candidate docs.
        guard=follow(check(root,was),cur) if status=='contract_changed' else None
        lost=[]
        if prev and cur:
            now={h['file'] for h in cur['evidence'] if 'value' in h or 'error' in h and 'note' not in h}
            lost=[dict(file=h['file'],line=h.get('line'),raw=h.get('raw')) for h in prev['evidence'] if 'value' in h and h['file'] not in now]
            if cur['state']=='match' and status!='contract_changed': lost=[h for h in lost if h['file'] not in {x['file'] for x in cur['evidence'] if 'value' in x}] if len([x for x in cur['evidence'] if 'value' in x])<len([x for x in prev['evidence'] if 'value' in x]) else []
        strict = bool(new.get(k,{}).get('strict') or old.get(k,{}).get('strict'))
        context = context_changes(prev,cur,page,strict)
        prior_findings = context_changes(None, prev, lambda _, name: page(False, name), False) if prev else []
        active = {n['fingerprint'] for n in context if n['blocking']}
        closed = []
        for note in prior_findings:
            if not note['blocking'] or note['fingerprint'] in active:
                continue
            verified = (cur and cur['state']=='match' and status!='contract_changed'
                        and any(h['file']==note['file'] and 'value' in h for h in cur['evidence']))
            closed.append(dict(note, lifecycle='cleared' if verified else 'unverified', blocking=False))
        if any(h['blocking'] for h in context) and (not guard or guard['state']=='match'):
            status = 'context_review'
        ruling=policy.judge(links.get(k),table,old_links.get(k),old_table,cur)
        if ruling and ruling['blocking'] and cur['state']=='match' and status!='context_review' and (not guard or guard['state']=='match'): status='policy'
        out.append(dict(id=k,policy=ruling,status=status,before=prev,current=cur,prior_rule_on_current=guard,
                        lost=lost,context=context,history=closed,strict=strict,
                        rewritten=rewritten(prev,cur) if prev and cur and old[k]==new[k] else []))
    return out

def hints(root,base,rows,rules,skipped=None):
    """Look at every sentence this change added, in the folders the rules cover. Hints never block."""
    tops={Path(s['file']).parts[0] for r in rules.values() for s in r['sources']}
    columned={k:with_columns(base if all((base/s['file']).is_file() for s in r['sources']) else root,r) for k,r in rules.items()}
    out=[]
    for p in sorted(x for top in tops for x in ([root/top] if (root/top).is_file() else (root/top).rglob('*'))):
        name=p.relative_to(root).as_posix()
        if not p.is_file(): continue
        why=''
        if re.search(r'(?:^|/)(?:changelog|release-?notes|更新日志)(?:/|\.[a-z]+$)',name,re.I): why='更新日志'
        elif p.suffix.lower() not in DOCS:
            if p.suffix.lower() in ('.rst','.adoc','.html','.ipynb','.docx','.pdf'): why='不支持的格式'
            else: continue
        if not why:
            try:
                new=read(root,name)
                old=read(base,name) if (base/name).is_file() else ''
            except ValueError as err: why=str(err)
        if why:
            if skipped is not None: skipped.append((name,why))
            continue
        if new==old: continue
        fresh=added(old,new)
        heads=headings(list(visible(new)))
        for row in rows:
            if fresh and row['current'] and row['id'] in rules:
                out+=[dict(h,rule=row['current']['scope'],id=row['id']) for h in newcomers(columned[row['id']],row['current'],name,fresh,heads)]
    return out

def failing(row):
    return (bool((row.get('policy') or {}).get('blocking')) or not row['current'] or row.get('status')=='context_review' or bool(row.get('strict') and row.get('lost')) or row['current']['state']!='match' or
            (row['prior_rule_on_current'] or {'state':'match'})['state']!='match')

LABELS=dict(policy='与已批准的标准值不符或标准值变更待确认',context_review='上下文变化，需人工确认',match='一致',unmapped='存在未登记的同类表述',review='需人工确认',conflict='不一致',introduced='本次变更引入不一致',persists='原有不一致，尚未修复',aligned='已修正为一致',readable='恢复一致',changed_together='各文档已同步更新',reduced='部分文档不再包含该规则，其余一致',removed='规则已删除',contract_changed='规则已变更')

def shown(hit):
    """The compared words as the document writes them, for people to read."""
    return hit.get('raw') or hit.get('error') or '?'

def explain(row):
    """One plain sentence per document: what it says now, and which pages this change missed."""
    now=row['current'] or {}
    if row.get('strict') and row.get('lost') and now.get('state')=='match':
        return [(h,'') for h in now['evidence'] if 'value' in h]+[(dict(h,error='不再检查此处，原数值为 '+str(h['raw'])),'需人工确认') for h in row['lost']]
    guard=row['prior_rule_on_current']
    if guard and guard['state']!='match' and now.get('state')=='match': now=guard  # the old rule is what failed
    before={h['file']:value_key(h) for h in (row['before'] or {}).get('evidence',[])}
    out=[]
    moved={h['file'] for h in now.get('evidence',[]) if 'value' in h and h['file'] in before and before[h['file']]!=value_key(h)}
    for h in now.get('evidence',[]):
        note=''
        if 'note' in h and 'error' in h: note=h['note']
        elif 'error' in h: note='需人工确认'
        elif any((x['file'],x['line'])==(h['file'],h['line']) for x in (row.get('policy') or {}).get('pending',())): note='**与标准值不符**'
        elif row.get('policy') and not row['policy']['changed'] and row['policy']['pending']: note='与标准值一致'
        elif moved: note='本次已更新' if h['file'] in moved else ('本次未更新' if now['state']!='conflict' else '**疑似遗漏更新**')
        out.append((h,note))
    return out

TRIAL='**试运行模式**：仅提示问题，不阻止合并。'

def cell(text):
    return html.escape(re.sub(r'[`|\r\n]',' ',str(text))[:200])

def progress(x):
    return f"{len(x['updated'])} / {len(x['updated'])+len(x['pending'])} 已更新"

def places(x):
    return '<br>'.join(cell(h['file'])+' 第 '+str(h['line'])+' 行' for h in x['pending']) or '无'

def needs_attention(row):
    return bool(row.get('hints') or row.get('context') or row.get('lost') or row.get('rewritten')
                or (row.get('policy') or {}).get('changed')
                or any(h.get('shift') for h in (row.get('current') or {}).get('evidence', [])))


def verdict(rows, maybe=(), info=()):
    failed = sum(map(failing, rows))
    warned = sum(1 for row in rows if not failing(row) and needs_attention(row))
    gaps = any(line.startswith('未关联任何规则的标准值') for line in info or ())
    if failed:
        return 'blocked', f'{failed} 条未通过'
    if warned or maybe or gaps:
        return 'warning', '未发现阻断项，仍有提示需要确认'
    return 'pass', '已登记规则检查通过'


def summary(rows,maybe=(),info=None,trial=False):
    bad=[r for r in rows if failing(r)]
    level, title = verdict(rows, maybe, info)
    icon = {'blocked':'❌', 'warning':'⚠️', 'pass':'✅'}[level]
    lines=['## SpecLens 文档检查','',f'共 {len(rows)} 条规则，{icon} **{title}**','']
    if trial: lines+=[TRIAL+(' ⚠️' if bad else ''),'']
    for row in bad:
        guard=row['prior_rule_on_current']
        old=guard and guard['state']!='match' and row['current']['state']=='match'
        lines+=[f"### ❌ {cell((row['current'] or row['before'])['scope'])}：{'规则已变更，但按原规则检查未通过' if old else LABELS[row['status']]}",'']
        if (row.get('policy') or {}).get('problem'): lines+=[f"标准值 **{cell(row['policy']['raw'])}**：{cell(row['policy']['problem'])}",'']
        if row['current']:
            lines+=['| 文档 | 当前内容 | 状态 |','|---|---|---|']
            for h,note in explain(row):
                place=cell(h['file'])+(f" 第 {h['line']} 行" if 'line' in h else '')
                lines.append(f'| {place} | {cell(shown(h))} | {note} |')
        else: lines.append('本次变更删除了该规则，请确认是否符合预期。')
        lines.append('')
    ruled=[r['policy'] for r in rows if (r.get('policy') or {}).get('changed')]
    if ruled:
        lines+=['### ⚠️ 标准值变更（请负责人确认）','','| 标准值 | 原值 | 新值 | 变更原因 | 负责人 | 文档进度 | 待更新的文档 |','|---|---|---|---|---|---|---|']
        lines+=[f"| {cell(x['name'])} | {cell(x['before'])} | {cell(x['raw'])} | {cell(x['reason'] or '未填写')} | {cell(x['owner'] or '未填写')} | {progress(x)} | {places(x)} |" for x in ruled]+['']
    context=[(r,h) for r in rows for h in r.get('context',())]
    if context:
        lines+=['### ⚠️ 上下文变化','','| 规则 | 位置 | 处理 | 证据 |','|---|---|---|---|']
        for r,h in context:
            level='需复核' if h['blocking'] else '提示'
            lines.append(f"| {cell(r['current']['scope'])} | {cell(h['file'])} 第 {h['line']} 行 | {level} | {cell(context_label(h))} |")
        lines.append('')
    if maybe:
        lines+=['### ⚠️ 待确认项（不影响检查结果）','','| 新增语句 | 当前数值 | 其他文档中的数值 | 疑似相关规则 |','|---|---|---|---|']
        lines+=[f"| {cell(h['file'])} 第 {h['line']} 行 | {cell(h['raw'])} | {cell(h['expected'])} | {cell(h['rule'])} |" for h in maybe]+['']
    less=[(r,h) for r in rows if r not in bad for h in r.get('lost',())]
    if less:
        lines+=['### ⚠️ 检查范围减少（请确认是否符合预期）','','| 规则 | 不再检查的位置 | 原数值 |','|---|---|---|']
        lines+=[f"| {cell(r['current']['scope'])} | {cell(h['file'])} 第 {h['line']} 行 | {cell(h['raw'])} |" for r,h in less]+['']
    again=[(r,h) for r in rows if r not in bad for h in r.get('rewritten',())]
    if again:
        lines+=['### ⚠️ 表述已调整（数值未变，请确认含义是否一致）','','| 规则 | 位置 | 原句 | 现句 |','|---|---|---|---|']
        lines+=[f"| {cell(r['current']['scope'])} | {cell(h['file'])} 第 {h['line']} 行 | {cell(h['old'])} | {cell(h['new'])} |" for r,h in again]+['']
    shifted=[(r,h) for r in rows if r not in bad and r['current'] for h in [h for h in r['current']['evidence'] if h.get('shift')][:1]]
    if shifted: lines+=['### ⚠️ 各文档的含义同步发生变化（请确认并更新规则）','']+[f"- {cell(r['current']['scope'])}：{cell(h['shift'])}" for r,h in shifted]+['']
    moved=[(r,h) for r in rows if r['current'] for h in r['current']['evidence'] if h.get('note')]
    if moved:
        lines+=['<details><summary>表述调整或未找到的语句（不影响检查结果）</summary>','']
        lines+=[f"- {cell(r['current']['scope'])}：{cell(h['file'])}，{h['note']}"+(f"，数值为 {cell(h['raw'])}" if h.get('raw') else '') for r,h in moved]+['','</details>','']
    good=[r for r in rows if r not in bad]
    if good:
        lines+=['<details><summary>已通过的规则</summary>','']+[f"- {cell(r['current']['scope'])}：{LABELS[r['status']]}" for r in good]+['','</details>','']
    if info: lines+=['<details><summary>本次检查范围</summary>','']+[f'- {cell(x)}' for x in info]+['','</details>','']
    lines.append('检查范围仅限已登记的规则；未登记标准值的规则不判断哪一处正确。不核对线上产品的实际配置。')
    return '\n'.join(lines)+'\n'

def annotations(rows,maybe=(),trial=False):
    out=marks(rows,maybe)
    return (re.sub('^::error','::warning',x) for x in out) if trial else out

def marks(rows,maybe=()):
    """GitHub shows these next to the changed lines. Document text is escaped so it cannot issue commands."""
    esc=lambda t:str(t).replace('%','%25').replace('\r','%0D').replace('\n','%0A')
    prop=lambda t:esc(t).replace(':','%3A').replace(',','%2C')
    for x in (r['policy'] for r in rows if (r.get('policy') or {}).get('changed')):
        yield f"::{'error' if x['blocking'] else 'warning'} file={policy.FILE},line=1,title={prop('SpecLens：标准值变更，请负责人确认')}::{esc(x['problem'] or x['name']+'由 '+x['before']+' 改为 '+x['raw']+'。原因：'+x['reason'])}"
    for row in rows:
        for h in row.get('context',()):
            level = 'error' if h['blocking'] else 'warning'
            yield f"::{level} file={prop(h['file'])},line={h['line']},title={prop('SpecLens：'+row['current']['scope'])}::{esc(context_label(h))}"
        if not failing(row) or row['status']=='context_review': continue
        name=(row['current'] or row['before'])['scope']
        hits=explain(row)
        same=len({h.get('value') for h,_ in hits if 'value' in h})<2
        for h,note in hits:
            if same and 'value' in h and any('error' in x and 'note' not in x for x,_ in hits): continue  # only point at the page in doubt
            if not PATH.fullmatch(h['file']): continue
            if row['status']=='policy':
                if note=='**与标准值不符**': yield f"::error file={prop(h['file'])},line={h['line']},title={prop('SpecLens：'+name+' 与标准值不符')}::{esc('此处为 '+h['raw']+'，标准值为 '+row['policy']['raw'])}"
                continue
            rest='；'.join(f"{x['file']} 中为 {shown(x)}" for x,_ in hits if x is not h)
            text=f"此处为 {shown(h)}，{rest}" if 'error' not in h else shown(h)
            yield f"::{'notice' if h.get('note')=='未找到对应语句' else 'error'} file={prop(h['file'])},line={h.get('line',1)},title={prop('SpecLens：'+name+' '+note.strip('*'))}::{esc(text)}"
    for row in rows:
        for h in () if failing(row) else row.get('rewritten',()):
            if PATH.fullmatch(h['file']): yield f"::warning file={prop(h['file'])},line={h['line']},title={prop('SpecLens：表述已调整，请确认含义')}::{esc('原句：'+h['old']+'；现句：'+h['new'])}"
    for h in maybe:
        if PATH.fullmatch(h['file']): yield f"::warning file={prop(h['file'])},line={h['line']},title={prop('SpecLens：疑似与“'+h['rule']+'”相关')}::{esc('此处为 '+h['raw']+'，其他文档中为 '+h['expected']+'。如指同一项规则，请统一数值')}"

def report(rows,maybe=(),info=(),trial=False):
    e=lambda v:html.escape(str(v))
    parts=['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>SpecLens CI</title><style>body{font:16px/1.6 system-ui;background:#f3f6fa;color:#132d45;max-width:950px;margin:auto;padding:30px}section{border-radius:14px;padding:20px;background:white;margin:20px 0;border-left:6px solid #178171}section.bad{border-color:#c45b31}article{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,290px),1fr));gap:15px}div{background:#eff4f6;padding:14px;overflow-wrap:anywhere}h2{margin:0 0 8px;font-size:20px}.miss{background:#fbe6df}.miss b{color:#a63f17}summary{cursor:pointer}small{color:#47657a}</style><h1>SpecLens 文档检查</h1>']
    level, title = verdict(rows, maybe, info)
    color = {'blocked':'#a63f17', 'warning':'#865500', 'pass':'#136a5b'}[level]
    parts.append(f'<p>共 {len(rows)} 条规则，<strong style="color:{color}">{title}</strong>。检查范围仅限已登记的规则，不核对线上产品的实际配置。</p>'+('<p><b>试运行模式</b>：仅提示问题，不阻止合并。</p>' if trial else ''))
    parts.append('<section><h2>产品规则覆盖情况</h2><p>每行列出登记来源。提示和未登记内容仍需单独查看。</p>'
                 '<table style="width:100%;text-align:left;overflow-wrap:anywhere">'
                 '<thead><tr><th>产品规则</th><th>标准值</th><th>来源与原值</th><th>检查结果</th></tr></thead><tbody>')
    for row in rows:
        current = row['current']
        facts = []
        for h in (current or {}).get('evidence', []):
            facts.append(f"{e(h['file'])} · {e(h.get('raw', '未核实'))}")
        title = e((current or row['before'])['scope'])
        result = '需复核' if failing(row) else '有提示' if needs_attention(row) else LABELS[row['status']]
        parts.append(f"<tr><td>{title}</td><td>{e((row.get('policy') or {}).get('raw') or '未登记')}</td><td>{'<br>'.join(facts) or '规则已删除'}</td><td>{e(result)}</td></tr>")
    parts.append('</tbody></table></section>')
    labels=dict(match='相符',unmapped='发现规则未覆盖的同类说法',review='证据不足或单位不可比',conflict='冲突',introduced='本次引入冲突',persists='仍有冲突',aligned='已对齐',readable='恢复可读并相符',changed_together='两边同步更新',reduced='部分文档不再包含',removed='删除规则，无法复核',contract_changed='规则已改变，需核对范围')
    ruled=[r['policy'] for r in rows if (r.get('policy') or {}).get('changed')]
    if ruled:
        parts.append('<section style="border-color:#d99a00"><h2>标准值变更（请负责人确认）</h2>')
        for x in ruled:
            parts.append(f"<p><b>{e(x['name'])}</b>：{e(x['before'])} → {e(x['raw'])}<br>变更原因：{e(x['reason'] or '未填写')} · 负责人：{e(x['owner'] or '未填写')}<br>文档进度：{progress(x)}</p><article>")
            parts+=[f"<div class='miss'><small>{e(h['file'])} 第 {h['line']} 行 · <b>待更新</b></small><br>当前为 {e(h['raw'])}</div>" for h in x['pending']]
            parts.append('</article>')
        parts.append('</section>')
    for row in rows:
        parts.append(f"""<section class="{'bad' if failing(row) else ''}"><h2>{e((row['current'] or row['before'])['scope'])}：{LABELS[row['status']]}</h2>""")
        if (row.get('policy') or {}).get('problem'): parts.append(f"<p><b>标准值 {e(row['policy']['raw'])}</b> {e(row['policy']['problem'])}</p>")
        for h in row.get('context',()):
            level = '需复核' if h['blocking'] else '提示'
            parts.append(f"<p><b>{level}</b> {e(h['file'])} 第 {h['line']} 行 · {e(context_label(h))}</p>")
        for name,key in [('当前文档','current'),('此前版本','before'),('旧规则检查当前文档','prior_rule_on_current')]:
            result=row[key]
            if result:
                parts.append(f"""<details {'open' if key=='current' else ''}><summary>{name}：{labels[result['state']]}</summary><article>""")
                notes={(h['file'],h.get('line')):note.strip('*') for h,note in explain(row)} if key=='current' and failing(row) else {}
                for h in result['evidence']:
                    note=notes.get((h['file'],h.get('line')),'')
                    parts.append(f"""<div{' class="miss"' if '漏' in note or '不符' in note else ''}><small>{e(h['file'])} 第 {e(h.get('line','?'))} 行{' · <b>'+e(note)+'</b>' if note else ''}</small><br>{e(' — '.join(x for x in (h.get('excerpt'),h.get('error')) if x))}</div>""")
                parts.append('</article></details>')
        parts.append('</section>')
    again=[(r,h) for r in rows if not failing(r) for h in r.get('rewritten',())]
    if again:
        parts.append('<section style="border-color:#d99a00"><h2>表述已调整（数值未变，请确认含义是否一致）</h2><article>')
        parts+=[f"<div><small>{e(h['file'])} 第 {e(h['line'])} 行 · <b>{e(r['current']['scope'])}</b></small><br>原句：{e(h['old'])}<br>现句：{e(h['new'])}</div>" for r,h in again]
        parts.append('</article></section>')
    if maybe:
        parts.append('<section style="border-color:#d99a00"><h2>待确认项（不影响检查结果）</h2><article>')
        parts+=[f"<div><small>{e(h['file'])} 第 {e(h['line'])} 行 · <b>疑似相关：{e(h['rule'])}</b></small><br>{e(h['excerpt'])}<br>当前数值 {e(h['raw'])}，其他文档中为 {e(h['expected'])}</div>" for h in maybe]
        parts.append('</article></section>')
    if info: parts.append('<section><h2>本次检查范围</h2><ul>'+''.join(f'<li>{e(x)}</li>' for x in info)+'</ul></section>')
    return ''.join(parts)+'</html>'

def main():
    cli=argparse.ArgumentParser()
    cli.add_argument('--root',type=Path,default=Path.cwd())
    cli.add_argument('--base',type=Path)
    cli.add_argument('--out',type=Path,help='new folder for the reports; default reports/<date and time>')
    cli.add_argument('--summary',type=Path)
    args=cli.parse_args()
    try:
        rows=compare(args.root.resolve(),args.base.resolve() if args.base else None)
        args.out=args.out or Path('reports')/datetime.now().strftime('%Y%m%d-%H%M%S-%f')
        if args.out.exists(): raise ValueError(f'输出目录已存在，请换一个新目录，或省略 --out：{args.out}')
        args.out.mkdir(parents=True)
        rules=contracts(args.root.resolve())
        skipped=[]
        maybe=hints(args.root.resolve(),args.base.resolve(),rows,rules,skipped) if args.base else []
        files={s['file'] for r in rules.values() for s in r['sources']}
        info=[f'已登记规则 {len(rules)} 条，涉及 {len(files)} 份文档',
              '已与变更前版本对比：检查了新增内容和规则变更' if args.base else '未提供变更前版本：只检查已登记规则，未检查新增内容和规则变更',
              '严格模式：检查范围减少或识别到相关上下文变化时需复核' if any(r.get('strict') for r in rules.values()) else '标准模式：至少两处仍一致时，个别缺失只提示']
        info+=[f'未检查 {name}：{why}' for name,why in skipped]
        for r in rows: r['hints']=[h for h in maybe if h['id']==r['id']]
        for r in rows: r['blocking']=failing(r)
        for r in rows:
            for h in r['history']:
                outcome = '本次未再检出' if h['lifecycle']=='cleared' else '缺少可比证据'
                info.append(f"{r['id']} · {outcome} · 基线 {h['file']} 第 {h['line']} 行 · {h['fingerprint']}")
        quiet=trial(args.root.resolve(),args.base.resolve() if args.base else None)
        table=policies(args.root.resolve())
        loose=sorted(set(table)-{r.get('policy') for r in rules.values()})
        info.append(f"已对照标准值的规则 {sum(1 for r in rules.values() if r.get('policy'))} 条，未对照 {sum(1 for r in rules.values() if not r.get('policy'))} 条")
        if loose: info.append('未关联任何规则的标准值：'+'、'.join(table[k]['name'] for k in loose))
        if not quiet and json.loads(read(args.root.resolve(),'speclens.json')).get('mode')=='trial': info.append('试运行模式自本次变更合并后生效，本次仍按原模式检查')
        msg=summary(rows,maybe,info,quiet)
        (args.out/'report.md').write_text(msg,encoding='utf8')
        (args.out/'report.html').write_text(report(rows,maybe,info,quiet),encoding='utf8')
        (args.out/'report.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf8')
        (args.out/'coverage.json').write_text(json.dumps(dict(
            compared=bool(args.base), enforced=not quiet, result=verdict(rows,maybe,info)[0],
            blocking_rules=[r['id'] for r in rows if failing(r)],
            warning_rules=[r['id'] for r in rows if not failing(r) and needs_attention(r)],
            unlinked_policies=loose, rules_with_policy=sum(bool(r.get('policy')) for r in rules.values()),
            rules=len(rules),files=sorted(files),skipped=[dict(file=a,reason=b) for a,b in skipped],reduced=[dict(h,rule=r['id']) for r in rows for h in r['lost']]),ensure_ascii=False,indent=2),encoding='utf8')
        if args.summary:
            with args.summary.open('a',encoding='utf8') as f: f.write(msg)
        sys.stdout.reconfigure(encoding='utf8')
        print(msg)
        if os.environ.get('GITHUB_ACTIONS')=='true': print('\n'.join(annotations(rows,maybe,quiet)))
        return int(any(map(failing,rows)) and not quiet)
    except (ValueError,KeyError,TypeError,OSError,AttributeError) as exc:
        print('SpecLens configuration/input error:',type(exc).__name__,exc,file=sys.stderr)
        return 2

if __name__=='__main__':
    sys.exit(main())
