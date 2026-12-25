"""报告里的固定措辞。原则：读者两分钟看完；同一句话不出现两次；没有新信息就不写。

所有由程序写的字都在这一个文件里，改这里就能改整份报告。

结论、判断依据、修改建议的主句由程序按证据生成，换哪个模型都一样。
模型只写四处短句：title、impact、reason、fix，并受下面 check 的长度和用词限制。"""
import re

GROUPS={'conflict':('矛盾',''),'risk':('需留意','没有直接矛盾，但可能误导读者'),'context':('待确认','现有资料无法判断'),
        'excluded':('无关内容',''),'match':('一致','')}
LEVEL_NAMES={'high':'高风险','medium':'中风险','low':'低风险','na':''}
RECHECK={'aligned':'已改为一致','persists':'仍然矛盾','regressed':'原来一致，现在矛盾','unchanged':'没有变化','changed':'内容有变化',
         'new':'这次新发现的矛盾','review':'请人工确认','relabelled':'适用条件有变，请人工确认','not_rechecked':'这次没有查到，不能确定是否已改好'}
FIELDS=dict(product='产品',plan='套餐',region='地区',period='周期',version='版本',audience='对象',condition='条件',effective='生效时间')
STATUS={'blocked':'未能读取','full':'已读取','partial':'只读取了一部分'}
UNKNOWN={'','?','不适用','未知','待核实','unknown','na','n/a','none','-'}

APPENDIX='附录'
APPENDIX_COLUMNS=('资料','读取情况','含数字的行','已比较','未比较的行号')

def line_numbers(lines):
    """连续三行以上写成“13–16”。"""
    runs=[]
    for n in sorted(set(lines)):
        if runs and n==runs[-1][1]+1: runs[-1][1]=n
        else: runs.append([n,n])
    return '、'.join(str(a) if a==b else f'{a}、{b}' if b==a+1 else f'{a}–{b}' for a,b in runs)

def notes(uncompared,assumed_names):
    """附录说明，只写读者自己看不出来的事。"""
    result=['风险按后果划分。高：丢数据、多花钱或收错费；中：买错套餐、功能用不了；低：只影响理解。']
    if assumed_names: result.append(assumed(assumed_names))
    result.append('「待确认」表示资料里没有依据判断哪种写法正确。')
    if uncompared: result.append('「未比较」的行只在一处出现，或与其他资料无关。')
    return result

def known(value): return str(value or '').strip() if str(value or '').strip().casefold() not in UNKNOWN else ''

def title(report,refs):
    """只核对一个产品时，标题固定为「产品名＋文档核对报告」。"""
    products={known(x.get('scope',{}).get('product')) for x in refs if x.get('type')!='context'}-{''}
    return spaced(f'{products.pop()}文档核对报告') if len(products)==1 else report['title']

def kind_of_source(pages):
    docs=sum(p['key'].startswith('doc:') for p in pages)
    return '份文档' if docs==len(pages) else '个页面' if not docs else '份资料'

def conclusion(pages,counts,order=()):
    """开头的结论，最多三句。"""
    pages=list(pages); unit=kind_of_source(pages)
    read=[p for p in pages if p['status']!='blocked']
    text=f"核对 {len(read)} {unit}，"+(f"发现 {counts['conflict']} 处矛盾。" if counts['conflict'] else '没有发现矛盾。')
    if counts['conflict']>1 and order: text+=f"先处理第 1 条：{order[0][2].split('；')[0]}。"
    short=len(pages)-sum(p['status']=='full' for p in pages)
    return text+(f'有 {short} {unit}没有读全，结论可能不完整。' if short else '')

def coverage(pages):
    pages=list(pages); unit=kind_of_source(pages)
    full,part,none=(sum(p['status']==s for p in pages) for s in ('full','partial','blocked'))
    if full==len(pages): return f'{full} {unit}，全部读完'
    return f'共 {len(pages)} {unit}：'+'，'.join(t for n,t in ((full,f'{full} {unit}读完'),(part,f'{part} {unit}只读了一部分'),(none,f'{none} {unit}未能读取')) if n)

def places(items,pages):
    spots={}
    for x in items: spots.setdefault(x['page'],[]).append(str(x['block']))
    def one(page,blocks):
        if not pages[page]['key'].startswith('doc:'): return pages[page]['label']
        lines=[re.fullmatch(r'第 (\d+) 行',b) for b in blocks]
        where='第 '+line_numbers([int(m[1]) for m in lines])+' 行' if all(lines) else ' '+'、'.join(dict.fromkeys(blocks))
        return f"{pages[page]['label']}{where}"
    return '、'.join(one(k,v) for k,v in spots.items())

def advice(finding,items,pages,found,refs,claim):
    """“怎么改”一栏。没有依据时直说，不写“先确认再统一”之类人人都知道的话。"""
    if finding['kind']!='conflict': return str(finding.get('fix') or '').strip()
    if not found: text='待确认。'
    else:
        ref,basis,by=found
        label=pages[refs[ref]['page']]['label']
        why=dict(erratum=lambda:places([refs[by[0]]],pages)+'的勘误',newer=lambda:f'{label}的更新日期最新',majority=lambda:'多数资料这样写')[basis]()
        text=f"很可能是{'' if claim[0]>='一' else ' '}{claim}，"+f'依据：{why}。'
    return text+str(finding.get('fix') or '').strip()

COLUMNS=('','问题','各处写法','怎么改')
def assumed(names): return f"两处原文没有都写明{'、'.join(FIELDS.get(k,k) for k in names)}，按相同处理。"

VAGUE=re.compile(r'可能存在|建议优化|予以|进行(?:核实|修改|优化|确认|调整)|相关(?:问题|内容|信息)|一定程度|赋能|闭环|抓手|综上|值得注意|不难发现|显著|冲突候选|证据包|结构化')
LIMITS=dict(title=('问题',26),impact=('影响',24),reason=('补充说明',50),fix=('怎么改',40))

def spaced(text): return re.sub('(?<=[\u4e00-\u9fff])(?=[A-Za-z0-9])|(?<=[A-Za-z0-9])(?=[\u4e00-\u9fff])',' ',text)

def width(text): return sum(.5 if ord(c)<256 else 1 for c in text)

UNSURE=re.compile(r'若不是|如果不是|未必是|不一定是|可能不是|按同一(?:功能|项|指标)|标为误报')
MAX_RISKS=5

def check(finding):
    """模型写的短句不合规则时报错，由模型改写后重试。"""
    if finding.get('auto'): return
    for key,(name,limit) in LIMITS.items():
        text=str(finding.get(key) or '').strip()
        if (key=='title' or key=='impact' and finding['kind']!='match') and not text: raise ValueError(f'缺少{name}（{key}）')
        if width(text)>limit: raise ValueError(f'{name}（{key}）太长，请缩到 {limit} 字以内：{text[:40]}')
        found=VAGUE.search(text)
        if found: raise ValueError(f'{name}（{key}）用词空泛或太专业，请改写「{found[0]}」：{text[:40]}')
    needed=dict(risk=('fix',),context=('fix',),excluded=('reason',)).get(finding['kind'],())
    for key in needed:
        if not str(finding.get(key) or '').strip(): raise ValueError(f'缺少{LIMITS[key][0]}（{key}）')
    if finding['kind']=='conflict' and UNSURE.search(str(finding.get('reason') or '')+str(finding.get('fix') or '')):
        raise ValueError(f"「{finding['title'][:30]}」的说明表示还不确定两处说的是同一件事。请先查证；查不清就改用 context，不能算矛盾")
    if finding['kind']=='conflict' and not str(finding['title']).strip().endswith(('？','?')):
        raise ValueError(f"矛盾的标题要写成一个问句：{finding['title'][:40]}")
