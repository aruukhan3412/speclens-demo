"""Render a reviewed evidence packet as offline HTML and optionally a PNG brief."""
from html import escape
from pathlib import Path
from decimal import Decimal
import argparse, json, re, sys
from evidence import attached,checked,normalize,unread
from recheck import snapshot,diff,load
from audit import fingerprint
from severity import ranked,MONEY,unit as unit_of
import phrases
from phrases import GROUPS
from judge import agreed,likely
from values import cells,column,header,locate,said
from collections import Counter
from itertools import combinations
from base64 import b64encode
from hashlib import sha256

def e(x):
    return escape(str(x),quote=True)

def source(page,text):
    """A link for a web page; plain text for an attachment, which has nothing to open."""
    if page['key'].startswith('doc:'):
        return f'<b class="doc" data-source="{e(page["key"])}">{e(text)}</b>'
    return f'<a href="{e(page["url"])}" data-source="{e(page["url"])}" target="_blank" rel="noopener noreferrer">{e(text)} ↗</a>'

def passage(item,page):
    """原文。引用部分用正文颜色，前后文用灰色，被比较的数值加标记。返回 (HTML, 数值的写法)。"""
    text=normalize(page['blocks'][item['block']])
    row=cells(text)
    if row:
        top=header(page,text)
        n=column(item,top)
        if n is None:
            hit=[i for i,c in enumerate(row) if i and locate(item,c)]
            n=hit[0] if len(hit)==1 else None
        line=''.join(f'<td>{"<mark>"+e(c)+"</mark>" if i==n else e(c)}</td>' for i,c in enumerate(row))
        head='<thead><tr>'+''.join(f'<th>{e(c)}</th>' for c in top)+'</tr></thead>' if top else ''
        return f'<div class="table"><table>{head}<tbody><tr>{line}</tr></tbody></table></div>',said(item,row[n] if n is not None else None)
    start=item['offset']
    quote=normalize(item['quote'])
    at=locate(item,quote)
    inner=e(quote[:at[0]])+'<mark>'+e(quote[at[0]:at[1]])+'</mark>'+e(quote[at[1]:]) if at else e(quote)
    return '<blockquote>'+e(text[:start])+'<span>'+inner+'</span>'+e(text[start+len(quote):])+'</blockquote>',said(item)

def plain(item,value):
    """附录里没有原文可看：“仅 Enterprise”这类写法要说清对这个套餐是支持还是不支持。"""
    if item.get('unit')!='bool' or re.match('不|支持|提供',value): return value
    return f"{'支持' if item['value'] else '不支持'}（原文：{value}）"

def appendix(d,pages,matches,excluded,refs,assumed,used,save=''):
    """附录：一致的内容、无关内容、核对范围。网页上默认收起。"""
    pages=list(pages); by={p['id']:p for p in pages}
    html=''
    if matches:
        rows=''.join('<tr><td>'+e(f['title'])+'</td><td>'+'，'.join(e(f"{by[refs[j]['page']]['label']} {plain(refs[j],passage(refs[j],by[refs[j]['page']])[1])}") for j in f['refs'])+'</td></tr>' for f in matches)
        html+=f'<h3>一致的内容</h3><div class="table"><table class="agree"><tbody>{rows}</tbody></table></div>'
    if excluded:
        html+='<h3>没有计入的内容</h3><ul>'+''.join(f'<li>{e(phrases.places([refs[j] for j in f["refs"]],by))}：{e(f["title"])}。{e(f["reason"])}</li>' for f in excluded)+'</ul>'
    files=list(dict.fromkeys(p.get('file') for p in pages if p.get('file')))
    rows='';uncompared=False
    for key in files+[None]:
        group=[p for p in pages if p.get('file')==key]
        for n,p in enumerate(group):
            cells=f'<td>{source(p,p["label"])}</td><td>{phrases.STATUS[p["status"]]}</td>'
            if files and key is None: cells+='<td>–</td>'*3
            elif files and n==0:
                ids={x['id'] for x in group}
                total,left=unread(dict(d,pages=group,items=[x for j,x in enumerate(d['items']) if j in used and x['page'] in ids]))
                uncompared=uncompared or bool(left)
                cells+=''.join(f'<td rowspan="{len(group)}">{e(v)}</td>' for v in (total,total-len(left),phrases.line_numbers([x['line'] for x in left]) or '无'))
            rows+=f'<tr>{cells}</tr>'
    head=phrases.APPENDIX_COLUMNS if files else phrases.APPENDIX_COLUMNS[:2]
    html+='<h3>核对范围</h3><div class="table"><table><thead><tr>'+''.join(f'<th>{x}</th>' for x in head)+f'</tr></thead><tbody>{rows}</tbody></table></div>'
    html+='<ul>'+''.join(f'<li>{e(x)}</li>' for x in phrases.notes(uncompared,assumed))+'</ul>'
    title=phrases.APPENDIX+'：'+'、'.join(([f'{len(matches)} 项一致的内容'] if matches else [])+(['没有计入的内容'] if excluded else [])+['核对范围'])
    return f'<details class="appendix"><summary>{title}</summary>{html}{save}</details>'

def bars(chart):
    rows=chart['rows']
    values=[Decimal(str(v)) for _,v in rows]
    if not values or any(not x.is_finite() or x<0 for x in values):
        raise ValueError("Invalid chart values")
    peak=max(values) or Decimal(1)
    result='<section class="chart"><h2>'+e(chart['title'])+'</h2>'
    for (label,_),v in zip(rows,values):
        result+=f'<div class="bar"><span>{e(label)}</span><div><i style="width:{100*(v/peak):.3f}%"></i></div><b>{v:,}</b></div>'
    return result+f'<small>{e(chart["note"])}</small></section>'

def complete(d,refs,state):
    """报告里的全部条目：模型写的，加上程序核对后一致的。"""
    return d['report']['findings']+agreed(state['pairs'].values(),refs,d['report']['findings'])

money=lambda x: unit_of(x) in MONEY
PRICE=re.compile(r'(?:US\$|HK\$|S\$|[¥￥$€£])\s*(\d[\d,]*(?:\.\d+)?)|(\d[\d,]*(?:\.\d+)?)\s*元')

def fees(d,refs,findings):
    """收费最不能漏：附件里的每个金额都要登记；只在价格最全的那份资料以外出现的收费，要作出说明。"""
    lost=[]
    for p in d['pages']:
        if not p.get('file'): continue
        shared={q['id'] for q in d['pages'] if q.get('file')==p['file']}
        mine=[x for x in refs if x['page'] in shared]
        for n,row in enumerate(attached(p),1):
            line=normalize(row)
            for m in PRICE.finditer(line):
                value=Decimal((m[1] or m[2]).replace(',',''))
                if not any(m[0] in x['quote'] and (x['quote'] in line) and (x.get('type')=='context' or money(x) and Decimal(str(x['value']))==value) for x in mine):
                    lost.append(f"{p['label']}第 {n} 行的 {m[0].strip()}")
    if lost: raise ValueError('漏登记金额：'+'、'.join(dict.fromkeys(lost))+'。请登记为 item；与产品无关的用 type context')
    prices=[(j,x) for j,x in enumerate(refs) if x.get('type')!='context' and money(x)]
    if not prices: return
    main=Counter(x['source'] for _,x in prices).most_common(1)[0][0]
    where={}
    for j,x in prices: where.setdefault((x['metric'],x['scope'].get('plan')),set()).add(x['source'])
    done={j for f in findings for j in f['refs']}
    for j,x in prices:
        if j not in done and x['source']!=main and len(where[x['metric'],x['scope'].get('plan')])==1:
            label=next(p['label'] for p in d['pages'] if p['id']==x['page'])
            raise ValueError(f"「{x['metric']}」这项收费只写在{label}，别处没有。请加一条 finding：读者会漏看就用 risk，与本产品无关就用 excluded（refs 含 {j}）")

def render(d,previous=None):
    state=snapshot(d)
    delta=diff(state,previous) if previous else []
    changes=''
    if previous:
        # 只说和矛盾有关的变化；同一件事有几处写法时合成一条，取最需要处理的状态。
        found={}
        order=list(phrases.RECHECK)
        for x in delta:
            if 'conflict_candidate' not in (x['before'],x['after']): continue
            pair=state['pairs'].get(x['id']) or previous['pairs'].get(x['id'],{})
            plan=next((c['scope']['plan'] for c in pair.get('claims',[]) if c['scope'].get('plan')),'')
            name=next((str(d['items'][j]['metric']) for j in pair.get('refs',[])[:1] if x['id'] in state['pairs']),x['metric'])
            found.setdefault(phrases.spaced(plan+name),set()).add(x['status'])
        groups={}
        for name,said in found.items(): groups.setdefault(next((s for s in ('persists','regressed','new','review','relabelled','changed','not_rechecked','aligned') if s in said),'review'),[]).append(name)
        lines=''.join(f'<p>{phrases.RECHECK[s]}（{len(groups[s])}）：{e("、".join(groups[s]))}</p>' for s in order if s in groups)
        changes='<div id="changes"><b>和上次相比</b>'+(lines or '<p>上次和这次都没有矛盾</p>')+'</div>'
    js=Path(__file__).with_name('controls.js').read_text(encoding='utf8')
    sha=b64encode(sha256(js.encode()).digest()).decode()
    state_text=e(json.dumps(state,ensure_ascii=False))
    pairmap={tuple(sorted(v['refs'])):v for v in state['pairs'].values()}
    refs=checked(d)
    pages={p['id']:p for p in d['pages']}
    r=d['report']
    findings=complete(d,refs,state)
    if len({p['key'] for p in d['pages'] if p['status']!='blocked'})<2 and any(f['kind'] in ('risk','match') for f in findings):
        raise ValueError('Insufficient independent URLs')
    fees(d,refs,findings)
    shown=[set(f['refs']) for f in findings]
    missing=[p for p in state['pairs'].values() if p['verdict']=='conflict_candidate' and not any(set(p['refs'])<=s for s in shown)]
    if missing:
        raise ValueError('Conflict candidates missing from findings: '+'; '.join(f"{p['metric']} refs {p['refs']}" for p in missing))
    content=''
    counts=Counter(f['kind'] for f in findings)
    heading=phrases.title(r,refs)
    order=ranked(findings,refs)
    for f,_,_ in order: phrases.check(f)
    if counts['risk']>phrases.MAX_RISKS: raise ValueError(f"需留意有 {counts['risk']} 条，最多 {phrases.MAX_RISKS} 条。只留后果最重、证据最直接的，收费类优先")
    main=[x for x in order if x[0]['kind'] in ('conflict','risk','context')]
    matches=[f for f,_,_ in order if f['kind']=='match']
    excluded=[f for f,_,_ in order if f['kind']=='excluded']
    lead=phrases.conclusion(pages.values(),counts,order)
    assumed=sorted({k for p in state['pairs'].values() if p['verdict'] in ('conflict_candidate','consistent') for k in p['assumed']})
    # 登记过不等于比较过：只有比出结果的，或写进问题里的，才算“已比较”。
    used={j for p in state['pairs'].values() if p['verdict'] in ('conflict_candidate','consistent') for j in p['refs']}|{j for f in findings for j in f['refs']}
    same=lambda a,b: a==b or (pairmap.get(tuple(sorted((a,b)))) or {}).get('verdict')=='consistent'
    for f in matches:
        verdicts=[(pairmap.get(x) or {}).get('verdict') for x in combinations(sorted(set(f['refs'])),2)]
        if len({refs[j]['source'] for j in f['refs']})<2 or any(refs[j]['status']!='full' for j in f['refs']) or 'consistent' not in verdicts or set(verdicts)-{'consistent',None}:
            raise ValueError('Claim not supported by structured comparison')
    group=None
    for n,(f,risk,why) in enumerate(main,1):
        kind=f['kind']
        items=[refs[j] for j in f['refs']]
        found,right,claim=None,[],''
        if kind=='conflict':
            if any(x['status']!='full' for x in items): raise ValueError('Insufficient evidence')
            # Three or more claims: every pair must be comparable, and at least one must clash.
            verdicts=[(pairmap.get(x) or {}).get('verdict') for x in combinations(sorted(set(f['refs'])),2)]
            if 'conflict_candidate' not in verdicts or set(verdicts)-{'consistent','conflict_candidate'}:
                raise ValueError('Claim not supported by structured comparison')
            if f.get('reviewed') is not True: raise ValueError('Conflict requires contextual review')
            found=likely(f,refs,same)
            if found:
                claim=passage(refs[found[0]],pages[refs[found[0]]['page']])[1]
                right=[refs[j] for j in f['refs'] if same(j,found[0])]
        if kind!=group:
            content+=('</section>' if group else '')+f'<section class="group {kind}">'
            if kind!='conflict': content+=f'<h2>{GROUPS[kind][0]}<small>{GROUPS[kind][1]}</small></h2>'
            if n==1: content+='<div class="cols">'+''.join(f'<span>{x}</span>' for x in phrases.COLUMNS)+'</div>'
            group=kind
        pair=pairmap.get(tuple(sorted(f['refs'])))
        fid=pair['id'] if pair else fingerprint([kind,f['title'],sorted(x['source'] for x in items)])
        evidence=claims=''
        for x in items:
            p=pages[x['page']]
            body,value=passage(x,p)
            where=str(x['block']) if p['key'].startswith('doc:') else ''
            # 网页没有行号：位置名写得出来（如「File storage / Plus」）就显示在原文上方。
            spot=where or (str(x['block']) if re.search(r'[A-Za-z\u4e00-\u9fff]{2}',str(x['block'])) and phrases.width(str(x['block']))<=30 else '')
            if kind=='conflict' and x.get('unit')=='bool' and not spot and phrases.width(x['quote'])<=8:
                raise ValueError(f"「{x['quote']}」单看不知道说的是什么。请把{p['label']}里这一格的 block 命名为「行名 / 列名」")
            evidence+=f'<div>{source(p,p["label"]+(" "+spot if spot else ""))}{body}</div>'
            if value and kind=='conflict':
                claims+=f'<span{" class=ok" if x in right else ""}><small>{e(p["label"])}<i>{e(where.replace("第 ","").replace(" 行"," 行"))}</i></small><b>{e(value)}</b></span>'
            elif kind!='conflict' and (row:=f'<span><small>{e(p["label"])}<i>{e(where.replace("第 ",""))}</i></small></span>') not in claims: claims+=row
        fix=phrases.advice(f,items,pages,found,refs,claim)
        level=phrases.LEVEL_NAMES[risk]
        tag=f'<em class="{risk}" title="{e(why)}">{level}</em>' if level else ''
        content+=f"""<details data-id="{fid}" data-kind="{kind}" data-priority="{risk}"><summary><span class="no">{n}</span><div class="title"><strong>{e(f['title'])}</strong><p>{tag}<span>{e(f['impact'])}</span></p></div><span class="versus">{claims}</span><span class="fix">{e(fix)}</span></summary><aside><div class="grid">{evidence}</div>{'<p>'+e(f['reason'])+'</p>' if f.get('reason') else ''}<label><input type="checkbox"> 标为误报</label></aside></details>"""
    content+='</section>' if group else ''
    tab=lambda k,name,n: f'<button data-pick="{k}" class="{k}" aria-pressed="{"true" if k=="all" else "false"}">{name} <b>{n}</b></button>'
    # 条目少时一眼能看完，不需要筛选。
    filters='<div class="counts" role="group" aria-label="筛选">'+tab('all','全部',len(main))+''.join(tab(k,GROUPS[k][0],counts[k]) for k in ('conflict','risk','context') if counts[k])+'</div>' if len(main)>8 else ''
    save='<button id="base">保存本次结果，供下次复查</button>' if state['pairs'] else ''
    tools=f'<div id="tools" hidden><span>点开条目可看原文</span><button id="download">导出清单</button></div>' if main else ''
    css=Path(__file__).with_name('report.css').read_text(encoding='utf8')
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline';script-src 'sha256-{sha}';base-uri 'none';form-action 'none'">
<title>{e(heading)} · SpecLens</title><style>{css}</style><main>
<header><h1>{e(heading)}</h1><p class="meta"><span>{e(r['scope'])}</span>{'' if all(p['status']=='full' for p in pages.values()) else '<span>'+e(phrases.coverage(pages.values()))+'</span>'}<span>{e(r['date'])}</span></p><p class="lead">{e(lead)}</p></header>
{bars(r['chart']) if r.get('chart') else ''}
<article>{changes}{filters}{tools}{content}</article>
{appendix(d,pages.values(),matches,excluded,refs,assumed,used,save)}<pre id="snapshot" hidden>{state_text}</pre></main><script>{js}</script></html>"""

if __name__=='__main__':
    cli=argparse.ArgumentParser()
    cli.add_argument('html',type=Path)
    cli.add_argument('--png',type=Path)
    cli.add_argument('--previous',type=Path)
    args=cli.parse_args()
    data=json.loads(sys.stdin.buffer.read().decode('utf-8-sig'))
    doc=render(data,load(args.previous) if args.previous else None)
    if args.html.suffix!='.html' or (args.png and (args.png.exists() or args.png.suffix!='.png')):
        cli.error('Choose new .html and .png paths')
    with args.html.open('x',encoding='utf8') as f:
        f.write(doc)
    if args.png:
        from brief import preview
        preview(data,args.png)
