"""Verify short excerpts against retrieved blocks. Never execute content or fetch URLs."""
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode


def canonical(url):
    # Attached or pasted material has no public address: name it doc:<file>#<part>.
    if url.startswith('doc:'):
        name=normalize(url[4:])
        if not name or any(ord(c)<32 or c in '\\<>"' for c in name): raise ValueError('Unsafe document name')
        # “价格.md”和“价格.md#全文”是同一份资料。
        return 'doc:'+(re.sub(r'#(?:全文|全部|整份|all|full)$','',name,flags=re.I) or name)
    if any(ord(c)<33 or c==chr(92) for c in url): raise ValueError('Unsafe URL')
    u=urlsplit(url)
    if u.scheme not in ('https','http') or not u.hostname or u.username or u.password:
        raise ValueError('Expected public source URL')
    query=urlencode([(k,v) for k,v in parse_qsl(u.query,keep_blank_values=True)
                     if not k.lower().startswith('utm_') and k.lower() not in ('gclid','fbclid')])
    return urlunsplit((u.scheme,u.netloc.lower(),u.path or '/',query,''))


def normalize(text):
    return re.sub(r'\s+',' ',text).strip()


def renamer(terms):
    """terms maps one standard name to its other spellings, e.g. {"免费版": ["Free", "免费"]}."""
    names={}
    for standard,others in terms.items():
        for x in [standard,*others]:
            if names.setdefault(normalize(x).casefold(),standard)!=standard:
                raise ValueError('Term has two standard names: '+x)
    return lambda x: names.get(normalize(x).casefold(),x) if isinstance(x,str) else x


def attached(page):
    """The lines of the attached file, so quotes are checked against it and not against a copy."""
    path=Path(page['file'])
    if path.stat().st_size>2000000: raise ValueError('Attached file is too large')
    return path.read_text(encoding='utf-8-sig').splitlines()


def unread(data):
    """Lines of the attached files that hold a number but that no quote touches."""
    quotes={}
    for row in data['items']:
        page=next(p for p in data['pages'] if p['id']==row['page'])
        if page.get('file'): quotes.setdefault(page['file'],[]).append(normalize(row['quote']))
    total,left=0,[]
    for path in dict.fromkeys(p['file'] for p in data['pages'] if p.get('file')):
        for n,line in enumerate(attached({'file':path}),1):
            t=normalize(line)
            if not re.search(r'\d',t) or '://' in t or re.match(r'(?:更新日期|last updated|updated)\b',t,re.I): continue
            total+=1
            if not any(q in t or t in q for q in quotes.get(path,[])): left.append(dict(file=Path(path).name,line=n,text=t))
    return total,left


def checked(data):
    rename=renamer(data.get('terms',{}))
    pages={}
    for page in data['pages']:
        key=page['id']
        if not isinstance(key,str) or not key or key in pages or page['status'] not in ('full','partial','blocked'):
            raise ValueError('Bad page ID or status')
        page['key']=canonical(page['url'])
        pages[key]=page
    items=[]
    seen=set()
    for row in data['items']:
        page=pages[row['page']]
        if page['status']=='blocked':
            raise ValueError('No evidence in blocked page')
        block=normalize(page['blocks'][row['block']])
        if page.get('file') and block not in normalize('\n'.join(attached(page))):
            raise ValueError('Block is not in the attached file: '+str(row['block']))
        quote=normalize(row['quote'])
        if not quote or quote not in block:
            raise ValueError('Unverified quote in '+page['id'])
        if row.get('type')!='context':
            row=dict(row,scope={k:rename(v) for k,v in row['scope'].items()},
                     **{k:rename(row[k]) for k in ('metric','basis','unit') if k in row})
            # A snippet must not trim digits, a negation or a qualifier out of the source.
            if quote!=block and row.get('context_checked') is not True:
                row=dict(row,exact=False)
            if ((quote[0].isdigit() and re.search(r'(?<=\d)'+re.escape(quote),block)) or
                (quote[-1].isdigit() and re.search(re.escape(quote)+r'(?=\d)',block))) and block.count(quote)==1:
                raise ValueError('Truncated number')
        signature=json.dumps(row,sort_keys=True)
        if signature in seen:
            raise ValueError('Duplicate evidence row')
        seen.add(signature)
        items.append(dict(row,source=page['key'],offset=block.index(quote),status=page['status']))
    return items


def run(analyze,unpaired=None):
    try:
        raw=Path(sys.argv[1]).read_bytes() if len(sys.argv)>1 else sys.stdin.buffer.read()
        data=json.loads(raw.decode('utf-8-sig'))
        items=checked(data)
        result={'coverage':{p['id']:p['status'] for p in data['pages']},
                'evidence':items,'analysis':analyze(items)}
        if unpaired: result['unpaired']=unpaired(items)
        if any(p.get('file') for p in data['pages']): result['unread']=unread(data)[1]
        sys.stdout.reconfigure(encoding='utf8')
        print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
    except (KeyError,TypeError,ValueError,AttributeError,OSError,ArithmeticError) as exc:
        sys.exit('Invalid evidence packet: '+str(exc))
