"""Find statements about a registered rule in any page, whatever the wording or layout.

Registered sentences are read exactly, by facts.py, and may block a merge. This module is
the wide net behind them: it reduces prose, tables, HTML cells and MDX attributes to
(topic, plan, amount) and reports amounts that differ. Its findings are hints only."""

import re
from decimal import Decimal
from functools import lru_cache

from audit import FACTORS, WORDS
from documents import NUMBER, UNIT_WORD, cells_of, clean, core, pieces
from wording import LOWER, PERIODS, digits, tense

# Traditional characters used by the words below.
SIMPLE = str.maketrans(
    '專業團隊費級標準儲閱戶個週時價額備份還復檔單圖間點為與內從這區碼磁碟滿達總開擴縮調買購錢員數據庫',
    '专业团队费级标准储阅户个周时价额备份还复档单图间点为与内从这区码磁盘满达总开扩缩调买购钱员数据库',
)
PLANS = {
    'free': r'免费(?:版|套餐|计划|用户)?|\bfree\b|\bhobby\b',
    'pro': r'专业(?:版|套餐|计划|用户)|\bpro\b',
    'team': r'团队(?:版|套餐|计划)|\bteam\b(?=\s+(?:plan|tier|costs?|includes?|supports?))',
    'enterprise': r'企业(?:版|套餐|计划|用户)|\benterprise\b',
    'basic': r'(?:基础|入门)(?:版|套餐)|\b(?:basic|starter)\b',
    'standard': r'标准(?:版|套餐)|\bstandard plan\b',
    'premium': r'(?:高级|旗舰|尊享)(?:版|套餐)|\bpremium\b',
    'business': r'商业(?:版|套餐)|\bbusiness\b(?=\s+(?:plan|tier|costs?|includes?))',
    'personal': r'(?:个人|家庭)(?:版|套餐)|\bpersonal plan\b',
}
# topic: (dimension of the amount, words that name it)
TOPICS = {
    'storage': ('B', r'磁盘|硬盘|单盘|存储|储存|\b(?:disk|storage)\b'),
    'traffic': ('B', r'流量|带宽|\b(?:traffic|bandwidth|egress|data transfer)\b'),
    'backup': ('ms', r'备份|\b(?:backups?|retention|restore)\b'),
    'price': ('money', r'价格|月费|费用|售价|定价|只要|仅需|\b(?:price|pricing|costs?|fee|billed)\b'),
}
# In a sentence, the amount must be stated as an allowance. Tables and attributes state it by their layout.
ALLOWANCE = {
    'storage': r'上限|最大|最高|最多|至多|限额|额度|容量|空间|可达|可用|可以|达到|开到|升至|提升|提高|调整|增至|能|支持|提供|包含|[为是有]|[：:]|'
    r'\b(?:up to|max(?:imum)?|limit(?:ed)?|includes?|supports?|offers?|is|are|gets?|with|quota|capped)\b',
    'backup': r'保留|保存|留存|最近|以内|内的|任意|\b(?:kept|keep|retain(?:ed)?|retention|last|past|any)\b',
}
ALLOWANCE['traffic'] = ALLOWANCE['storage'] + r'|送|每个?月'
ALLOWANCE['price'] = r''
RATE = re.compile(r'\s*(?:/\s*s(?:ec)?\b|/\s*秒|ps\b|每秒)', re.I)
MONTH = 30 * FACTORS['day'][1]
# These amounts are real, but they measure something else.
OTHER = re.compile(
    r'默认|初始|新建|创建|起步|单个文件|单文件|单次|每次|单表|单库|附件|上传|导入|对象存储|日志|内存|缓存|快照大小|'
    r'已用|已使用|用了|使用了|剩余|还剩|用量|平均|日均|通常|大约需要|耗时|过程|吞吐|告警|提醒|阈值|步长|'
    r'每[条张笔台人]|/\s*[条张笔台]|赠送|充值|'
    r'超出部分|超额|每\s*[GTM]B|/\s*[GTM]B|例如|示例|假设|如果|折扣|优惠|立减|省|退款|不再|并非|不是|'
    r'\b(?:default|initial|per file|file size|upload|import|memory|ram|cache|used|usage|remaining|overage|'
    r'additional|extra|per [GTM]B|example|suppose|if|discount|refund|save|no longer|not)\b',
    re.I,
)
YEARLY = re.compile(r'年付|按年|' + PERIODS['年'], re.I)
CURRENCY = {'¥': 'CNY', '￥': 'CNY', '元': 'CNY', '人民币': 'CNY', 'CNY': 'CNY', 'RMB': 'CNY'}
CURRENCY |= {'$': 'USD', '美元': 'USD', 'USD': 'USD', '€': 'EUR', '欧元': 'EUR', 'EUR': 'EUR'}
CURRENCY |= {'£': 'GBP', '英镑': 'GBP', 'GBP': 'GBP'}
SIGN = re.compile(r'(?<![A-Za-z])([¥￥$€£]|CNY|RMB|USD|EUR|GBP)\s*$')
SUFFIX = re.compile(r'\s*(万)?\s*(人民币|美元|欧元|英镑|元|CNY|RMB|USD|EUR|GBP)')
AMOUNT = re.compile(r'(?<![A-Za-z0-9_.,])' + NUMBER + r'(?![0-9])')
CELL = re.compile(r'<(t[hd])\b[^>]*>(.*?)</\1\s*>', re.I | re.S)
ATTRIBUTE = re.compile(r'([A-Za-z][\w-]*)\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|\{\s*["\'`]?([^{}"\'`]*)["\'`]?\s*\})')


def simplify(text):
    return digits(clean(text).translate(SIMPLE))


def money(text, a, b):
    """Currency and scale of the number at text[a:b], or None."""
    after = SUFFIX.match(text[b:])
    if after:
        return CURRENCY[after[2]], 10000 if after[1] else 1, after[0]
    before = SIGN.search(text[:a])
    return (CURRENCY[before[1]], 1, '') if before else None


@lru_cache(maxsize=200000)
def amounts(text):
    """(dimension, value, text as written, start, end) for every number that has a unit."""
    out = []
    for m in AMOUNT.finditer(text):
        unit = UNIT_WORD.match(text[m.end() :])
        value = Decimal(m[0].replace(',', ''))
        if cash := money(text, *m.span()):
            sign = SIGN.search(text[: m.start()])
            raw = (sign[1] if sign and not cash[2] else '') + m[0] + cash[2]
            out.append(('money', value * cash[1], cash[0], raw, *m.span()))
        elif unit:
            base, scale = FACTORS[WORDS.get(unit[1], unit[1])]
            out.append((base, value * scale, base, f'{m[0]} {unit[1]}', *m.span()))
    return tuple(out)


@lru_cache(maxsize=200000)
def named(text, kind):
    table = PLANS if kind == 'plan' else {k: v[1] for k, v in TOPICS.items()}
    return tuple(k for k, rx in table.items() if re.search(rx, text, re.I))


def subject(rule):
    """Topic, plan and dimension of a rule, or None when its title does not name them clearly."""
    scope = simplify(rule['scope'])
    topics, plans = named(scope, 'topic'), named(scope, 'plan')
    units = {s['unit'] for s in rule['sources'] if s.get('values') is None}
    if len(topics) != 1 or len(plans) != 1 or not units:
        return None
    unit = sorted(units)[0]
    kind = CURRENCY.get(unit) or FACTORS.get(WORDS.get(unit, unit), (None,))[0]
    want = TOPICS[topics[0]][0]
    if kind is None or (want == 'money') != (unit in CURRENCY) or want != 'money' and kind != want:
        return None
    return topics[0], plans[0], kind


def words_before(name):
    """maxDisk -> max disk"""
    return re.sub(r'(?<=[a-z])(?=[A-Z])|[-_]', ' ', name)


def grids(lines):
    """Markdown and HTML tables as (line number, cells) rows."""
    block = []
    for n, t in [*lines, (0, '')]:
        if t.startswith('|'):
            row = [core(c) for c in cells_of(t)[1:]]
            if row and not row[-1]:
                row.pop()
            if not re.fullmatch(r'[|\s:-]+', t):
                block.append((n, row))
        else:
            if len(block) > 1:
                yield block
            block = []
    text, starts = '', []
    for n, t in lines:
        starts.append((len(text), n))
        text += t + '\n'
    line_at = lambda i: next(n for s, n in reversed(starts) if s <= i)
    for table in re.finditer(r'<table\b.*?</table\s*>', text, re.I | re.S):
        rows = []
        for row in re.finditer(r'<tr\b.*?(?=<tr\b|</table)', table[0], re.I | re.S):
            found = list(CELL.finditer(row[0]))
            cells = [core(re.sub(r'<[^>]+>', ' ', c[2])) for c in found]
            if cells:
                rows.append((line_at(table.start() + row.start() + found[-1].start()), cells))
        if len(rows) > 1:
            yield rows


def joined_tags(lines):
    """Put a component tag that is spread over several lines on its first line."""
    out, tag = [], None
    for n, t in lines:
        if tag:
            if t:
                tag[1] += ' ' + t
            if '>' in t or len(tag[1]) > 2000:
                out.append(tuple(tag))
                tag = None
        elif re.match(r'<[A-Z][\w.]*(?:\s[^>]*)?$', t):
            tag = [n, t]
        else:
            out.append((n, t))
    return out + ([tuple(tag)] if tag else [])


def statements(lines):
    """(line, words that give the context, words that hold the amount, plan named above) for the whole page."""
    for block in grids(lines):
        head = block[0][1]
        for n, row in block[1:]:
            for i, c in enumerate(row[1:], 1):
                if re.search(r'\d', c) and i < len(head):
                    yield n, f'{head[i]} · {row[0]}', c, ''
    owner = {}  # plan named by the heading above, and by the line that introduces a list
    for n, t in joined_tags(lines):
        plan = named(simplify(t), 'plan')
        if heading := re.match(r'(#{1,6})\s', t):
            level = len(heading[1])
            owner = {k: v for k, v in owner.items() if isinstance(k, int) and k < level}
            if len(plan) == 1:
                owner[level] = plan[0]
            continue
        item = re.match(r'(?:[-*+]|\d+[.)])\s', t)
        if t and not item:
            owner.pop('list', None)
            if t.endswith(('：', ':')) and len(plan) == 1:
                owner['list'] = plan[0]
        if t.startswith('|') or not re.search(r'\d|[一二两三四五六七八九十]', t):
            continue
        above = owner.get('list') or next(
            (owner[k] for k in sorted((k for k in owner if k != 'list'), reverse=True)), ''
        )
        for tag in re.finditer(r'<[A-Z][\w.]*\s([^<>]*)', t):
            pairs = [(words_before(k), next((x for x in v if x), '')) for k, *v in ATTRIBUTE.findall(tag[1])]
            label = ' '.join(v for k, v in pairs if k in ('name', 'plan', 'title', 'tier'))
            for k, v in pairs:
                if re.search(r'\d', v) and k not in ('name', 'plan', 'title', 'tier'):
                    yield n, f'{label} · {k}', v, ''
        plain = re.sub(r'\]\([^)]*\)', ']', re.sub(r'<[^>]*>', ' ', t))
        for piece in pieces(plain):
            yield n, '', piece, above if not plan else ''


def nearest(text, at, kind):
    """The last plan or topic named before the amount in this sentence, else the first one after it."""
    table = PLANS if kind == 'plan' else {k: v[1] for k, v in TOPICS.items()}
    spots = [(m.start(), k) for k, rx in table.items() for m in re.finditer(rx, text, re.I)]
    before = [x for x in spots if x[0] < at]
    return max(before)[1] if before else min(spots)[1] if spots else None


def clause(text, a, b):
    return re.split(r'[，,；;。：:]', text[:a])[-1] + ' ' + re.split(r'[，,；;。\])）]', text[b:])[0]


def claims(lines):
    """Every amount on the page that has both a topic and a plan."""
    out = []
    for n, context, holder, above in statements(lines):
        context, text = simplify(context), simplify(holder)
        if '~~' in text:
            continue
        for kind, value, code, raw, a, b in amounts(text):
            here = clause(text, a, b)
            near = f'{context} {here}'
            if OTHER.search(near) or tense(text, a, b) == 'past' or LOWER.search(here):
                continue
            if context:
                topics, plans = named(context, 'topic'), named(context, 'plan')
                topic = topics[0] if len(topics) == 1 else None
                plan = plans[0] if len(plans) == 1 else None
            else:
                after = re.match(r'\s*[A-Za-z]*\s*(?:的|of\b)?\s*(?:[A-Za-z]+\s+)?', text[b:], re.I)
                named_after = [
                    k
                    for k, (_, rx) in TOPICS.items()
                    if after and re.match(rf'(?:{rx})', text[b + after.end() :], re.I)
                ]
                topic = named_after[0] if named_after else nearest(text, a, 'topic')
                plan = nearest(text, a, 'plan') or above or None
            if kind == 'month' and topic == 'backup':
                kind, code, value = 'ms', 'ms', value * MONTH
            if RATE.match(text[b:] if kind == 'money' else re.sub(r'^\s*[A-Za-z]+', '', text[b:])):
                continue
            if kind == 'money':
                if YEARLY.search(f'{context} {text}'):
                    continue
                monthly = re.search(PERIODS['月'], text, re.I)
                if topic not in (None, 'price') and not monthly:
                    continue
                topic = 'price' if topic == 'price' or monthly else None
            elif topic is None or TOPICS[topic][0] != kind:
                continue
            elif kind == 'ms' and re.search(r'每\s*$|\bevery\s*$', text[:a], re.I):
                continue  # "every 7 days" is a schedule, not a retention period
            if topic and plan and (context or re.search(ALLOWANCE[topic], text, re.I)):
                when = tense(text, a, b)
                out.append(
                    dict(
                        line=n,
                        topic=topic,
                        plan=plan,
                        kind=code,
                        value=value,
                        raw=raw,
                        when=when,
                        excerpt=holder if not context else f'{context}：{holder}',
                    )
                )
    return out


def differing(rule, value, page_claims):
    """Claims about the same topic and plan that give another amount than `value`."""
    want = subject(rule)
    if not want:
        return []
    return [c for c in page_claims if (c['topic'], c['plan'], c['kind']) == want and c['value'] != value]


def unrelated(text):
    """Every amount in this sentence plainly measures something else: a speed, a step, an alert threshold."""
    text = simplify(text)
    found = amounts(text)
    rate = lambda b: RATE.match(re.sub(r'^\s*[A-Za-z]+', '', text[b:]))
    return bool(found) and all(OTHER.search(clause(text, a, b)) or rate(b) for *_, a, b in found)


def agreeing(rule, value, page_claims):
    """Sentences that state the expected amount for this rule and give every other amount a topic of its own."""
    want = subject(rule)
    whole = {}
    for c in page_claims:
        whole.setdefault((c['line'], c['excerpt']), []).append(c)
    return {
        key
        for key, found in whole.items()
        if len(amounts(simplify(key[1]))) == len(found)
        and {c['value'] for c in found if (c['topic'], c['plan'], c['kind']) == want} == {value}
    }
