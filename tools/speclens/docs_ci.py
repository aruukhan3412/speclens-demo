"""SpecLens CI: check declared documentation contracts with no model or network."""
from pathlib import Path
from collections import Counter
from decimal import Decimal
import argparse, difflib, html, json, os, re, sys
from audit import FACTORS, WORDS

PATH=re.compile(r'[\w./ ()\[\]@+-]+')
NUMBER=r'(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?'
UNIT_WORD=re.compile(r'\s*('+'|'.join(sorted({*FACTORS,*WORDS},key=len,reverse=True))+r')(?![a-zA-Z])')

def relative_path(relative):
    if not isinstance(relative,str) or not PATH.fullmatch(relative):
        raise ValueError('Invalid relative path: '+repr(relative))
    path=Path(relative)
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
    if not p.is_file() or p.stat().st_size>2000000:
        raise ValueError('Missing or oversized input: '+str(relative))
    return p.read_text(encoding='utf-8-sig')

def unique(pairs):
    if len(dict(pairs))!=len(pairs):
        raise ValueError('Duplicate JSON property')
    return dict(pairs)

def contracts(root):
    data=json.loads(read(root,'speclens.json'),object_pairs_hook=unique)
    if data['schema']!=1 or not isinstance(data['rules'],list) or not data['rules']:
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
    return result

def validate(rule):
    if not isinstance(rule['scope'],str) or not rule['scope'].strip():
        raise ValueError('Specify the scope')
    if not isinstance(rule['sources'],list) or len(set(s['file'] for s in rule['sources']))<2:
        raise ValueError('Specify two or more files')
    kinds={}
    for s in rule['sources']:
        relative_path(s['file'])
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

def clean(s):
    return ' '.join(s.split())

def visible(text):
    """Yield (line number, text), leaving out code blocks and HTML or MDX comments."""
    fence=closing=''
    blank,in_list,code=True,False,False
    head=re.match(r'---\s*\n.*?\n---\s*(?:\n|$)',text,re.S)
    skip=head[0].count('\n') if head else 0
    for n,line in enumerate(text.splitlines(),1):
        if n<=skip: continue  # page settings, not text
        t=clean(line)
        if not fence and not closing:
            wide=line.expandtabs(4)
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
            start=re.search(r'<!--|\{/\*',t)
            if not start:
                kept+=t
                break
            kept+=t[:start.start()]
            closing='-->' if start[0]=='<!--' else '*/}'
            t=t[start.end():]
        kept=clean(kept)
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

def core(t):
    """Drop list, quote, heading and bold markers and the closing full stop. Struck-out text stays marked."""
    t=re.sub(r'\*+(?=\S)|(?<=\S)\*+|__|`','',t)
    return re.sub(r'[.。]$','',re.sub(r'^(?:(?:[-*+>]|#{1,6}|\d+[.)])\s+)+','',clean(t))).strip()

def pieces(t):
    return [core(x) for x in re.split(r'(?<=[.!?])\s+|(?<=[。！？])',t) if x.strip()]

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
    for group in (lines,paragraphs(raw_lines)):
        for n,t in group:
            for candidates in ([core(t)],pieces(t)):
                hits=[(n,m[1],t) for c in candidates for rx in patterns if (m:=rx.fullmatch(c))]
                if hits:
                    found+=hits
                    break
        if found: break
    if not found:
        near=difflib.get_close_matches(core(templates(s)[0]),[t for _,t in lines],1,0.5)
        hint=next((f'. Closest is line {n}: {t}' for n,t in lines if near and t==near[0]),'')
        raise ValueError('No line matches the rule'+hint)
    if len(found)>1:
        raise ValueError('Several lines match: '+', '.join(str(n) for n,_,_ in found))
    n,raw,excerpt=found[0]
    if values is not None:
        unit,value='enum',values[raw]
    else:
        unit,scale=FACTORS.get(unit_of(s),(unit_of(s),1))
        if len(raw)>20: raise ValueError('Oversized number')
        value=Decimal(raw.replace(',',''))*scale
    if values is None:
        # Show the unit when it stands next to the number: "64 TB", not "64".
        near=next((line.split('{value}')[1] for line in templates(s)),'')
        m=UNIT_WORD.match(near)
        raw+=' '+m[1] if m else ' '+s['unit'] if unit_of(s) in FACTORS else ''
    return dict(file=s['file'],line=n,excerpt=excerpt,raw=raw,unit=unit,value=str(value))

FILLER=set('a an and are as at be by can for from in is it of on or our per that the this to up us we with you your'.split())

def words_of(t):
    """Words that carry meaning, without numbers, links and markup. Chinese text gives pairs of characters."""
    t=re.sub(r'\]\([^)]*\)',']',t.replace('{value}',' ').replace('{_}',' '))
    out=[w for w in re.findall(r'[a-z][a-z-]*',t.casefold()) if w not in FILLER]
    for run in re.findall(r'[\u3400-\u9fff]+',t): out+=[run[i:i+2] for i in range(max(1,len(run)-1))]
    return out

def alike(a,b):
    a,b=Counter(words_of(a)),Counter(words_of(b))
    return 2*sum((a&b).values())/max(1,sum(a.values())+sum(b.values()))

def cells_of(t):
    return re.split(r'(?<!\\)\|',t) if t.startswith('|') else None

NEW_LINE=.65  # how alike a new sentence must be before it is mentioned
PLAN_WORD=re.compile(r'\b(free|hobby|paid|starter|launch|scale|pro|plus|team|growth|business|enterprise|agent)\b|(免费|付费|个人|基础|标准|专业|团队|商业|企业|旗舰)版?',re.I)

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

def same_kind(text,s,line):
    """Numbers written with the same currency sign or unit as the rule's number: value, text, likeness of the words around it."""
    left,right=line.split('{value}')
    money=re.search(r'[$€£¥]\s*$',left)
    unit=unit_of(s)
    home=around(line,len(left),len(left)+7)
    out=[]
    for m in re.finditer(r'(?<![\w.,])'+NUMBER+r'(?![\w]*\d)',text):
        before,after=text[:m.start()],text[m.end():]
        found=UNIT_WORD.match(after)
        kind=WORDS.get(found[1],found[1]) if found else None
        if money: ok=bool(re.search(re.escape(money[0].strip())+r'\s*$',before))
        elif unit in FACTORS: ok=kind is not None and FACTORS[kind][0]==FACTORS[unit][0]
        else:
            # The word after the number says what is counted: "10 snapshots", "16 CU".
            want,near=words_of(right[:40])[:3],words_of(after[:40])[:3]
            ok=not found and not re.search(r'[$€£¥]\s*$',before) and (bool(want) and want[0] in near or bool(near) and near[0] in want)
        if not ok: continue
        here=around(text,m.start(),m.end())
        # "Free ... 5 GB" is never the new wording of "paid ... 100 GB".
        mine,theirs=plan_of(line,len(left),len(left)+7),plan_of(text,m.start(),m.end())
        if mine and theirs and mine!=theirs: continue
        scale=FACTORS[kind][1] if kind and unit in FACTORS else FACTORS.get(unit,(unit,1))[1]
        raw=(money[0].strip() if money else '')+m[0]+(' '+found[1] if found else '')
        out.append((Decimal(m[0].replace(',',''))*scale,raw,alike(home,here)))
    return out

def row_likeness(old,new):
    """Same table row: the same columns, and the same name or otherwise the same cells."""
    if len(old)!=len(new): return 0
    if words_of(old[1]) and words_of(old[1])==words_of(new[1]): return .9
    rest=[re.sub(NUMBER,'#',core(c).replace('{value}','#').replace('{_}','#')) for c in old[2:]],[re.sub(NUMBER,'#',core(c)) for c in new[2:]]
    return .7 if set(words_of(old[1]))&set(words_of(new[1])) and [clean(c) for c in rest[0]]==[clean(c) for c in rest[1]] else 0

def reworded(root,rule,s,taken):
    """Find a sentence that was rewritten or moved. Returns every number it may hold, never a guess about which."""
    if s.get('values') is not None: return None
    files=[s['file']]
    if not (root/s['file']).is_file():
        # The page was renamed: look through the pages next to the ones this rule knows.
        tops={Path(x['file']).parts[0] for x in rule['sources']}
        files=[p.relative_to(root).as_posix() for p in sorted((root/tops.pop()).rglob('*'+Path(s['file']).suffix)) if p.is_file() and not p.is_symlink()] if len(tops)==1 else []
    best=[]
    for name in files:
        try: raw=list(visible(read(root,name)))
        except ValueError: continue
        seen=set()
        for n,t in [x for x in raw if x[1]]+paragraphs(raw):
            for piece in ([t] if t.startswith('|') else pieces(t)):
                if piece in seen or (name,n) in taken or not re.search(r'\d',piece) or '~~' in piece: continue
                seen.add(piece)
                for line in templates(s):
                    old,new=cells_of(line),cells_of(piece)
                    if bool(old)!=bool(new): continue
                    if old:
                        score=row_likeness(old,new)
                        if not score: continue
                        at=next(i for i,c in enumerate(old) if '{value}' in c)
                        for v,shown,_ in same_kind(new[at],s,old[at]): best.append((score,name,n,piece,v,shown))
                    else:
                        a,b=words_of(line),words_of(piece)
                        both=sum((Counter(a)&Counter(b)).values())
                        whole=max(2*both/max(1,len(a)+len(b)),.9*both/max(1,len(b)) if both>2 else 0)
                        for v,shown,near in same_kind(piece,s,line): best.append(((whole+near)/2,name,n,piece,v,shown))
    if not best: return None
    best.sort(key=lambda x:-x[0])
    if best[0][0]<(.5 if len(files)==1 else .8): return None
    close=[b for b in best if b[0]>best[0][0]-.08]
    score,name,n,piece,_,_=close[0]
    return dict(file=name,line=n,excerpt=piece,options={b[4]:b[5] for b in close},note='表述已调整')

def added(old,new):
    """Sentences with a number that this change wrote."""
    split=lambda t:[t] if t.startswith('|') else pieces(t)
    before={core(p) for _,t in visible(old) for p in split(t)}
    return [(n,p) for n,t in visible(new) for p in split(t) if re.search(r'\d',p) and '~~' not in p and core(p) not in before]

def newcomers(rule,result,name,fresh):
    """New sentences that seem to be about the rule but give another number. A hint, not a verdict."""
    good=[h for h in result['evidence'] if h.get('value') and h['unit']!='enum']
    if result['state']!='match' or len(good)<2: return []
    value=Decimal(good[0]['value'])
    cited={(h['file'],h['line']) for h in good}
    out=[]
    for n,piece in fresh:
        if (name,n) in cited or re.search(r'\bfrom\b.{1,25}\bto\b|从.{1,15}到',piece): continue
        top=None
        b=cells_of(piece)
        for s in rule['sources']:
            if s.get('values') is not None: continue
            for line in templates(s):
                a=cells_of(line)
                if bool(a)!=bool(b): continue
                if a:
                    if len(a)!=len(b) or not words_of(a[1]) or words_of(a[1])!=words_of(b[1]): continue
                    at=next(i for i,c in enumerate(a) if '{value}' in c)
                    found=[(.9,v,x) for v,x,_ in same_kind(b[at],s,a[at])]
                else:
                    whole=alike(line,piece)
                    if (whole+1)/2<NEW_LINE: continue
                    found=[((whole+near)/2,v,x) for v,x,near in same_kind(piece,s,line)]
                if found and (top is None or max(found)[0]>top[0]): top=(max(found)[0],{v for _,v,_ in found},max(found)[2])
        if top and top[0]>=NEW_LINE and value not in top[1]:
            out.append(dict(file=name,line=n,raw=top[2],excerpt=piece,score=round(top[0],2),expected=good[0]['raw']))
    return out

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
               any(all(w.casefold() in low for w in group) for group in rule['watch']):
                out.append(dict(file=name,line=n,excerpt=t,error='Unmapped line about this rule'))
    return out

def settle(hits):
    """A rewritten sentence may hold several numbers. Use the one the other documents give; otherwise ask."""
    known={Decimal(h['value']) for h in hits if 'value' in h and h['unit']!='enum'}
    loose=[h for h in hits if 'options' in h]
    if not known and loose:
        shared=set.intersection(*(set(h['options']) for h in loose))
        known=shared if len(shared)==1 else set()
    for h in loose:
        options=h.pop('options')
        pick=[v for v in options if v in known] or (list(options) if len(options)==1 else [])
        if len(pick)==1: h.update(value=str(pick[0]),raw=options[pick[0]])
        else: h['error']='表述已调整，存在多个数值，无法确定对应项：'+'、'.join(options.values())

def check(root,rule):
    hits=[]
    for source in rule['sources']:
        try:
            hits.append(field(root,source))
        except (ValueError,OSError,KeyError) as err:
            hits.append(dict(file=source['file'],error=str(err)))
    if any('error' in h for h in hits):
        taken={(h['file'],h['line']) for h in hits if 'line' in h}
        for i,(s,h) in enumerate(zip(rule['sources'],hits)):
            if h.get('error','').startswith(('No line','Missing')) and (new:=reworded(root,rule,s,taken)): hits[i]=dict(new,unit=FACTORS.get(unit_of(s),(unit_of(s),1))[0])
        settle(hits)
    good=[h for h in hits if 'value' in h]
    if len(good)>1 and len({h['unit'] for h in good})==1 and all(h.get('unit')!='enum' for h in good):
        # Two or more documents still say it. A sentence that is simply gone is worth a note, not a stop.
        for h in hits:
            if 'error' in h and not h['error'].startswith('表述已调整'): h['note']='原语句已移除'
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

def compare(root,base=None):
    new=contracts(root)
    old=contracts(base) if base else {}
    out=[]
    for k in sorted(new.keys() | old.keys()):
        prev=check(base,old[k]) if k in old else None
        cur=check(root,new[k]) if k in new else None
        before=prev['state'] if prev else None
        after=cur['state'] if cur else None
        if cur is None: status='removed'
        elif prev and old[k]!=new[k]: status='contract_changed'
        elif after in ('review','unmapped'): status=after
        elif after=='conflict':
            status='introduced' if before=='match' else ('persists' if before=='conflict' else 'conflict')
        elif before=='conflict': status='aligned'
        elif before=='review': status='readable'
        elif prev and [x.get('value') for x in prev['evidence']]!=[x.get('value') for x in cur['evidence']]: status='changed_together'
        else: status='match'
        # Contract edits cannot certify a fix; run both versions against candidate docs.
        guard=check(root,old[k]) if status=='contract_changed' else None
        out.append(dict(id=k,status=status,before=prev,current=cur,prior_rule_on_current=guard))
    return out

def hints(root,base,rows,rules):
    """Look at every sentence this change added, in the folders the rules cover. Hints never block."""
    tops={Path(s['file']).parts[0] for r in rules.values() for s in r['sources']}
    out=[]
    for p in sorted(x for top in tops for x in ([root/top] if (root/top).is_file() else (root/top).rglob('*'))):
        name=p.relative_to(root).as_posix()
        if p.suffix.lower() not in ('.md','.mdx','.txt') or re.search(r'changelog|release-?notes|更新日志',name,re.I): continue
        try:
            new=read(root,name)
            old=read(base,name) if (base/name).is_file() else ''
        except ValueError: continue
        if new==old: continue
        fresh=added(old,new)
        for row in rows:
            if fresh and row['current'] and row['id'] in rules:
                out+=[dict(h,rule=row['current']['scope']) for h in newcomers(rules[row['id']],row['current'],name,fresh)]
    return out

def failing(row):
    return (not row['current'] or row['current']['state']!='match' or
            (row['prior_rule_on_current'] or {'state':'match'})['state']!='match')

LABELS=dict(match='一致',unmapped='存在未登记的同类表述',review='未找到原语句',conflict='不一致',introduced='本次变更引入不一致',persists='原有不一致，尚未修复',aligned='已修正为一致',readable='恢复一致',changed_together='各文档已同步更新',removed='规则已删除',contract_changed='规则已变更')

def shown(hit):
    """The compared words as the document writes them, for people to read."""
    return hit.get('raw') or hit.get('error') or '?'

def explain(row):
    """One plain sentence per document: what it says now, and which pages this change missed."""
    now=row['current'] or {}
    before={h['file']:h.get('value') for h in (row['before'] or {}).get('evidence',[])}
    out=[]
    moved={h['file'] for h in now.get('evidence',[]) if 'value' in h and h['file'] in before and before[h['file']]!=h['value']}
    for h in now.get('evidence',[]):
        note=''
        if 'error' in h: note='需人工确认'
        elif moved: note='本次已更新' if h['file'] in moved else ('本次未更新' if now['state']!='conflict' else '**疑似遗漏更新**')
        out.append((h,note))
    return out

def cell(text):
    return html.escape(re.sub(r'[`|\r\n]',' ',str(text))[:200])

def summary(rows,maybe=()):
    bad=[r for r in rows if failing(r)]
    lines=['## SpecLens 文档检查','',f'共 {len(rows)} 条规则，'+(f'**{len(bad)} 条未通过**' if bad else '全部通过 ✅'),'']
    for row in bad:
        lines+=[f"### ❌ {cell((row['current'] or row['before'])['scope'])}：{LABELS[row['status']]}",'']
        if row['current']:
            lines+=['| 文档 | 当前内容 | 状态 |','|---|---|---|']
            for h,note in explain(row):
                place=(h['file'] if PATH.fullmatch(h['file']) else '路径有误')+(f" 第 {h['line']} 行" if 'line' in h else '')
                lines.append(f'| {place} | {cell(shown(h))} | {note} |')
        else: lines.append('本次变更删除了该规则，请确认是否符合预期。')
        lines.append('')
    if maybe:
        lines+=['### ⚠️ 待确认项（不影响检查结果）','','| 新增语句 | 当前数值 | 其他文档中的数值 | 疑似相关规则 |','|---|---|---|---|']
        lines+=[f"| {h['file'] if PATH.fullmatch(h['file']) else '路径有误'} 第 {h['line']} 行 | {cell(h['raw'])} | {cell(h['expected'])} | {cell(h['rule'])} |" for h in maybe]+['']
    moved=[(r,h) for r in rows if r['current'] for h in r['current']['evidence'] if h.get('note')]
    if moved:
        lines+=['<details><summary>表述调整或已移除的语句（不影响检查结果）</summary>','']
        lines+=[f"- {cell(r['current']['scope'])}：{h['file'] if PATH.fullmatch(h['file']) else '路径有误'}，{h['note']}"+(f"，数值为 {cell(h['raw'])}" if h.get('raw') else '') for r,h in moved]+['','</details>','']
    good=[r for r in rows if r not in bad]
    if good:
        lines+=['<details><summary>已通过的规则</summary>','']+[f"- {cell(r['current']['scope'])}：{LABELS[r['status']]}" for r in good]+['','</details>','']
    lines.append('检查范围仅限已登记的规则；不判断哪一处正确，也不核对线上产品的实际配置。')
    return '\n'.join(lines)+'\n'

def annotations(rows,maybe=()):
    """GitHub shows these next to the changed lines. Document text is escaped so it cannot issue commands."""
    esc=lambda t:str(t).replace('%','%25').replace('\r','%0D').replace('\n','%0A')
    prop=lambda t:esc(t).replace(':','%3A').replace(',','%2C')
    for row in rows:
        if not failing(row): continue
        name=(row['current'] or row['before'])['scope']
        hits=explain(row)
        for h,note in hits:
            if not PATH.fullmatch(h['file']): continue
            rest='；'.join(f"{x['file']} 中为 {shown(x)}" for x,_ in hits if x is not h)
            text=f"此处为 {shown(h)}，{rest}" if 'error' not in h else shown(h)
            yield f"::{'notice' if h.get('note')=='原语句已移除' else 'error'} file={prop(h['file'])},line={h.get('line',1)},title={prop('SpecLens：'+name+' '+note.strip('*'))}::{esc(text)}"
    for h in maybe:
        if PATH.fullmatch(h['file']): yield f"::warning file={prop(h['file'])},line={h['line']},title={prop('SpecLens：疑似与“'+h['rule']+'”相关')}::{esc('此处为 '+h['raw']+'，其他文档中为 '+h['expected']+'。如指同一项规则，请统一数值')}"

def report(rows):
    e=lambda v:html.escape(str(v))
    parts=['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>SpecLens CI</title><style>body{font:16px/1.6 system-ui;background:#f3f6fa;color:#132d45;max-width:950px;margin:auto;padding:30px}section{border-radius:14px;padding:20px;background:white;margin:20px 0;border-left:6px solid #178171}section.bad{border-color:#c45b31}article{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,290px),1fr));gap:15px}div{background:#eff4f6;padding:14px;overflow-wrap:anywhere}h2{margin:0 0 8px;font-size:20px}.miss{background:#fbe6df}.miss b{color:#a63f17}summary{cursor:pointer}small{color:#47657a}</style><h1>SpecLens 文档检查</h1>']
    parts.append(f'<p>共 {len(rows)} 条规则，{sum(map(failing,rows))} 条未通过。检查范围仅限已登记的规则，不核对线上产品的实际配置。</p>')
    labels=dict(match='相符',unmapped='发现规则未覆盖的同类说法',review='证据不足或单位不可比',conflict='冲突',introduced='本次引入冲突',persists='仍有冲突',aligned='已对齐',readable='恢复可读并相符',changed_together='两边同步更新',removed='删除规则，无法复核',contract_changed='规则已改变，需核对范围')
    for row in rows:
        parts.append(f"""<section class="{'bad' if failing(row) else ''}"><h2>{e((row['current'] or row['before'])['scope'])}：{LABELS[row['status']]}</h2>""")
        for name,key in [('当前文档','current'),('此前版本','before'),('旧规则检查当前文档','prior_rule_on_current')]:
            result=row[key]
            if result:
                parts.append(f"""<details {'open' if key=='current' else ''}><summary>{name}：{labels[result['state']]}</summary><article>""")
                notes={(h['file'],h.get('line')):note.strip('*') for h,note in explain(row)} if key=='current' and failing(row) else {}
                for h in result['evidence']:
                    note=notes.get((h['file'],h.get('line')),'')
                    parts.append(f"""<div{' class="miss"' if '漏' in note else ''}><small>{e(h['file'])} 第 {e(h.get('line','?'))} 行{' · <b>'+e(note)+'</b>' if note else ''}</small><br>{e(' — '.join(x for x in (h.get('excerpt'),h.get('error')) if x))}</div>""")
                parts.append('</article></details>')
        parts.append('</section>')
    return ''.join(parts)+'</html>'

def main():
    cli=argparse.ArgumentParser()
    cli.add_argument('--root',type=Path,default=Path.cwd())
    cli.add_argument('--base',type=Path)
    cli.add_argument('--out',type=Path,required=True)
    cli.add_argument('--summary',type=Path)
    args=cli.parse_args()
    try:
        rows=compare(args.root.resolve(),args.base.resolve() if args.base else None)
        args.out.mkdir(parents=True,exist_ok=False)
        maybe=hints(args.root.resolve(),args.base.resolve(),rows,contracts(args.root.resolve())) if args.base else []
        msg=summary(rows,maybe)
        (args.out/'report.md').write_text(msg,encoding='utf8')
        (args.out/'report.html').write_text(report(rows),encoding='utf8')
        (args.out/'report.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf8')
        if args.summary:
            with args.summary.open('a',encoding='utf8') as f: f.write(msg)
        sys.stdout.reconfigure(encoding='utf8')
        print(msg)
        if os.environ.get('GITHUB_ACTIONS')=='true': print('\n'.join(annotations(rows,maybe)))
        return int(any(map(failing,rows)))
    except (ValueError,KeyError,TypeError,OSError,AttributeError) as exc:
        print('SpecLens configuration/input error:',type(exc).__name__,exc,file=sys.stderr)
        return 2

if __name__=='__main__':
    sys.exit(main())
