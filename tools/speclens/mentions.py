"""Find statements about a registered rule in any page, whatever the wording or layout.

Registered sentences are read exactly, by facts.py, and may block a merge. This module is
the wide net behind them: it reduces prose, tables, HTML cells and MDX attributes to
(topic, plan, amount) and reports amounts that differ. Its findings are hints only."""

import re
from bisect import bisect_right
from decimal import Decimal
from functools import lru_cache

from documents import NUMBER, UNIT_WORD, cells_of, clean, core, pieces
from units import CURRENCIES, FACTORS, WORDS, measure, money, multiplier, scale_for
from wording import LOWER, PERIODS, digits, tense, today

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
    'storage': r'上限|最大|最高|最多|至多|限额|额度|容量|空间|可达|可用|可以|达到|开到|升至|提升|提高|调整|增至|能|支持|提供|包含|[为是有]|[：:]|\s[-–—]\s|'
    r'\b(?:up to|max(?:imum)?|limit(?:ed)?|includes?|supports?|offers?|gives?|provides?|have|has|is|are|gets?|with|quota|capped)\b',
    'backup': r'保留|保存|留存|最近|以内|内的|任意|\b(?:kept|keep|retain(?:ed)?|retention|last|past|any)\b',
}
ALLOWANCE['traffic'] = ALLOWANCE['storage'] + r'|送|每个?月'
ALLOWANCE['price'] = r''
ALLOWANCE['count'] = (
    r'上限|最多|至多|限额|额度|可|支持|包含|含|提供|限制|限|允许|[：:]|\s[-–—]\s|'
    r'\b(?:up to|max(?:imum)?|limit(?:ed)?|includes?|supports?|allows?|lets?|gives?|provides?|gets?|can|offers?|with)\b'
)
RATE = re.compile(r'\s*(?:/\s*s(?:ec(?:ond)?)?\b|/\s*秒|ps\b|每秒)', re.I)
MONTH, YEAR = 30 * FACTORS['day'][1], 365 * FACTORS['day'][1]
# These amounts are real, but they measure something else.
OTHER = re.compile(
    r'默认|初始|新建|创建|起步|单个文件|单文件|单次|每次|单表|单库|分片|附件|上传|导入|对象存储|日志|内存|缓存|快照大小|'
    r'已用|已使用|用了|使用了|剩余|还剩|用量|平均|日均|通常|大约需要|耗时|过程|吞吐|告警|提醒|阈值|步长|'
    r'每[条张笔台人]|/\s*[条张笔台]|赠送|充值|试用|体验期|迁移|临时|压缩|约需|去年|上一?年度|已有|上线|每[个台](?!月)|'
    r'超出部分|超额|每\s*[GTM]B|/\s*[GTM]B|例如|示例|假设|如果|折扣|优惠|立减|省|退款|不再|并非|不是|'
    r'\b(?:default|initial|ephemeral|temporary|compressed|each(?! month)|per file|file size|upload|import|memory|ram|cache|used|usage|remaining|overage|'
    r'additional|extra|per [GTM]B|example|suppose|if|discount|refund|save|no longer|not)\b',
    re.I,
)
METERED = re.compile(
    r'(?:/|\bper\s+)\s*(?!mo|user|seat|月|用户|人)[A-Za-z\u3400-\u9fff]|每\s*(?!个?月|人|用户|席)', re.I
)
EXAMPLE = re.compile(r'虚构|示例|举例|假想|\b(?:fictional|hypothetical|example of|for example|sample)\b', re.I)
MONTHLY = re.compile(PERIODS['月'] + r'|一个?月|1 ?个月|包月', re.I)  # "一个月 99 块"
BY_MONTH = re.compile(r'billed monthly|month[- ]to[- ]month|按月|月付', re.I)
PAST_YEAR = re.compile(r'(20\d\d)\s*年(?:时|底|初|间)(?!起|开始|以来|以后|之后|后)')
YEARLY = re.compile(r'年付|按年|' + PERIODS['年'], re.I)
AMOUNT = re.compile(r'(?<![A-Za-z0-9_.,])' + NUMBER + r'(?![0-9])')
CELL = re.compile(r'<(t[hd])\b[^>]*>(.*?)</\1\s*>', re.I | re.S)
ATTRIBUTE = re.compile(r'([A-Za-z][\w-]*)\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|\{\s*["\'`]?([^{}"\'`]*)["\'`]?\s*\})')


def simplify(text):
    return digits(clean(text).translate(SIMPLE))


# Sloppy spellings that a reader still understands: 64T, 64 tb, 64 太字节.
LOOSE = re.compile(r'\s*(?:([TG])(?![A-Za-z/])|((?i:[KMGTP]i?b))(?![A-Za-z/])|([太吉兆])字节)')
CHINESE_BYTES = dict(太='TB', 吉='GB', 兆='MB')
UNLIMITED = re.compile(
    r'不限(?:制|量|容量|流量|空间)?|无限(?:制|量|容量|流量|空间)?|(?:没有|无|不设)(?:容量|数量|人数|空间)?(?:上限|限制)|'
    r'\bunlimited\b|\b(?:no|without(?: a| any)?) (?:\w+ )?limits?\b',
    re.I,
)


def loose_unit(text):
    m = LOOSE.match(text)
    if not m:
        return None
    if m[3]:
        return CHINESE_BYTES[m[3]], m[0].strip()
    letters = (m[1] or m[2]).upper()
    return letters[0] + ('i' if 'I' in letters else '') + 'B', m[0].strip()


@lru_cache(maxsize=200000)
def amounts(text):
    """(dimension, value, text as written, start, end) for every number that has a unit."""
    out = []
    for m in AMOUNT.finditer(text):
        unit = UNIT_WORD.match(text[m.end() :])
        value = Decimal(m[0].replace(',', ''))
        if cash := money(text, *m.span()):
            out.append(('money', value * cash[1], cash[0], cash[2].strip(), *m.span()))
        elif unit:
            base, scale = scale_for(None, WORDS.get(unit[1], unit[1]), value)
            if base:
                out.append((base, value * scale, base, f'{m[0]} {unit[1]}', *m.span()))
        elif found := loose_unit(text[m.end() :]):
            base, scale = FACTORS[found[0]]
            out.append((base, value * scale, base, f'{m[0]} {found[1]}', *m.span()))
    return tuple(out)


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
    line_at = lambda i: starts[bisect_right(starts, (i, float('inf'))) - 1][1]
    lower, at = text.lower(), 0
    while (first := lower.find('<table', at)) >= 0 and (last := lower.find('</table', first)) >= 0:
        first = lower.rfind('<table', first, last)  # an unclosed table before this one holds nothing
        table, at = text[first : last + 7], last + 7
        rows = []
        for row in re.finditer(r'<tr\b.*?(?=<tr\b|</table)', table, re.I | re.S):
            found = list(CELL.finditer(row[0]))
            cells = [core(re.sub(r'<[^>]+>', ' ', c[2])) for c in found]
            if cells:
                rows.append((line_at(first + row.start() + found[-1].start()), cells))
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


def is_rate(text, end):
    """500 MB/s is a speed. `end` is where the number ends, before its unit."""
    return bool(RATE.match(re.sub(r'^\s*[A-Za-z]+', '', text[end:])))


def of_the_past(text):
    """An earlier year, as in "2023 年时专业版提供 200 GB", is history and not the current rule."""
    return any(int(y) < today().year for y in PAST_YEAR.findall(text))


def unrelated(text):
    """Every amount in this sentence plainly measures something else: a speed, a step, an alert threshold."""
    text = simplify(text)
    found = amounts(text)
    rate = lambda b: RATE.match(re.sub(r'^\s*[A-Za-z]+', '', text[b:]))
    aside = lambda a, b: OTHER.search(clause(text, a, b)) or LOWER.search(clause(text, a, b))
    return of_the_past(text) or bool(found) and all(aside(a, b) or rate(b) for *_, a, b in found)


def with_unit(cell, *labels):
    """A bare number under a heading such as "最大磁盘（TB）" takes its unit from there."""
    if re.fullmatch(NUMBER, cell):
        for label in labels:
            for m in re.finditer(r'[（(]([^（()）]{1,12})[)）]', label):
                if amounts(f'{cell} {m[1].strip()}'):
                    return f'{cell} {m[1].strip()}'
    return cell


def clause(text, a, b):
    return re.split(r'[，,；;。：:]', text[:a])[-1] + ' ' + re.split(r'[，,；;。\])）]', text[b:])[0]


def any_of(words):
    """Pattern for literal names. Latin names match whole words, also in the plural."""
    return '|'.join(
        rf'(?<![A-Za-z]){re.escape(w)}s?(?![A-Za-z])' if w.isascii() else re.escape(w)
        for w in sorted({simplify(w) for w in words}, key=len, reverse=True)
    )


class Vocabulary:
    """The plans and measures that this project's rules talk about.

    Storage, traffic, backups and prices are known. A rule adds its own measure with `terms`,
    and speclens.json adds plan names with `plans`."""

    def __init__(self, rules=None, plans=None):
        self.plans, self.topics = dict(PLANS), {k: v[1] for k, v in TOPICS.items()}
        self.own = {}  # topic: dimension, for measures that rules bring along
        for name, words in (plans or {}).items():
            # A registered name may also be a known one. Then both mean the same plan, under the registered name.
            # "Team" alone is an ordinary word, so the known pattern asks for "Team plan".
            whole = lambda rx, w: (m := re.match(rx, w + ' plan', re.I)) and m.end() >= len(w)
            same = [k for k, rx in PLANS.items() if any(whole(rx, simplify(w)) for w in words)]
            taken = [self.plans.pop(k) for k in same if k in self.plans]
            self.plans[f'plan:{name}'] = '|'.join([any_of(words), *taken])
        self.cache = {}
        for rule in (rules or {}).values():
            if rule.get('terms'):
                self.learn(rule['terms'], rule)
        self.guessed = {}
        for rule in (rules or {}).values():
            self.guess(rule)
        self.cache = {}
        # A word such as "存储" can be both a known measure and one that a rule brought along. The rule's own measure
        # wins, unless another rule relies on the known one. Otherwise the statement would be matched with no rule.
        relied = {
            k
            for r in (rules or {}).values()
            if not self.terms(r)
            for *_, k in self.named(simplify(r['scope']), 'topic')
        }
        self.weak = set(TOPICS) - relied if self.own else set()
        self.cache = {}
        self.cell = None  # heading and text of the table cell that is being read

    def learn(self, terms, rule):
        topic = 'terms:' + '|'.join(sorted(terms))
        self.topics[topic] = any_of(terms)
        self.own[topic] = self.dimension(rule) or 'count'

    def guess(self, rule):
        """A title such as "席位 · 启动版" already names the measure and the plan. Use them when nothing else does."""
        parts = [p.strip() for p in rule['scope'].split('·')]
        if len(parts) != 2:
            return
        columns = {s.get('column') for s in rule['sources']}
        known = lambda p: any(re.match(rx, simplify(p) + ' plan', re.I) for rx in self.plans.values())
        plans = [p for p in parts if known(p) or p in columns or p.endswith(('版', '套餐'))]
        if len(plans) != 1 or len(plans[0]) < 2:
            return
        if not known(plans[0]):
            self.plans[f'plan:{plans[0]}'] = any_of(plans)
            self.cache = {}
        topic = next(p for p in parts if p not in plans)
        if rule.get('terms') or self.dimension(rule) or not 2 <= len(topic) <= 20:
            return
        if topic in self.guessed.values() or not self.named(simplify(topic), 'topic'):
            self.guessed[rule['scope']] = topic
            self.learn([topic], rule)

    def terms(self, rule):
        guess = getattr(self, 'guessed', {}).get(rule['scope'])
        return rule.get('terms') or ([guess] if guess else None)

    def named(self, text, kind):
        """Names in the text. A longer name wins over a shorter one inside it."""
        if (text, kind) not in self.cache:
            table = self.plans if kind == 'plan' else self.topics
            spans = [(m.start(), m.end(), k) for k, rx in table.items() for m in re.finditer(rx, text, re.I)]
            weak = getattr(self, 'weak', ())
            hidden = lambda s, o: (
                o[0] <= s[0] and s[1] <= o[1] and (o[1] - o[0] > s[1] - s[0] or s[2] in weak and o[2] in self.own)
            )
            self.cache[text, kind] = [s for s in spans if not any(hidden(s, o) for o in spans)]
        return self.cache[text, kind]

    def one(self, text, kind):
        """The only plan or topic named in the text, or None."""
        found = {k for *_, k in self.named(text, kind)}
        return found.pop() if len(found) == 1 else None

    def nearest(self, text, at, kind):
        """The last name before the amount in this sentence, else the first one after it."""
        spots = self.named(text, kind)
        before = [s for s in spots if s[0] < at]
        return max(before)[2] if before else min(spots)[2] if spots else None

    def dimension(self, rule):
        units = sorted({s['unit'] for s in rule['sources'] if s.get('values') is None})
        if not units:
            return None
        base = measure(units[0])[0]
        return base if base in CURRENCIES.values() or base in {b for b, _ in FACTORS.values()} else None

    def subject(self, rule):
        """Topic, plan and dimension of a rule, or None when its title does not name them clearly."""
        scope = simplify(rule['scope'])
        plan, kind = self.one(scope, 'plan'), self.dimension(rule)
        if not plan or not any(s.get('values') is None for s in rule['sources']):
            return None
        if terms := self.terms(rule):
            return 'terms:' + '|'.join(sorted(terms)), plan, kind or 'count'
        topic = self.one(scope, 'topic')
        if topic not in TOPICS or kind is None:
            return None
        want = TOPICS[topic][0]
        if want == 'money' and METERED.search(' '.join(str(s['line']) for s in rule['sources'])):
            return None  # a price per GB or per hour is not the price of the plan
        if kind != want and not (want == 'money' and kind in CURRENCIES.values()):
            return None
        return topic, plan, kind

    def counts(self, text, context, plan_above=''):
        """Plain counts such as "10 个席位" or "10 seats", for measures that rules bring along."""
        for topic, kind in self.own.items():
            if kind != 'count':
                continue
            name = self.topics[topic]
            for m in AMOUNT.finditer(text):
                scale, word = multiplier(text[m.end() :])
                end = m.end() + len(word)
                rest, counter = text[end:], r'(?:[个位名人次条项份台只张]\s*)?'
                after = re.match(
                    rf'\s*{counter}(?:(?!per|each)[A-Za-z]+\s+|[^\W\d_a-zA-Z的每]{{2}})?(?:{name})', rest, re.I
                )
                before = re.search(
                    rf'(?<!每)(?<!每个)(?<!每位)(?<!per )(?<!each )(?:{name})[^，,；;。\d]{{0,12}}$',
                    text[: m.start()],
                    re.I,
                )
                before = before and re.match(rf'\s*{counter}(?:[。，,；;）)\].]|$)', rest)
                alone = re.search(name, context, re.I) and re.fullmatch(
                    rf'\s*{counter}\s*(?:(?:/|per|a|每)\s*(?:个?月|months?|mo)\.?)?\s*', rest, re.I
                )
                listed = plan_above and not text[: m.start()].strip()  # "- 40 users" under a plan
                if alone or after and listed or (after or before) and re.search(ALLOWANCE['count'], text, re.I):
                    raw = text[m.start() : end].strip()
                    yield topic, 'count', Decimal(m[0].replace(',', '')) * scale, 'count', raw, *m.span()

    def names_only(self, text):
        """The plan, when the line is nothing but its name: "**专业版**", "- Pro:"."""
        text = core(simplify(text)).strip(' :：')
        spots = self.named(text, 'plan')
        return spots[0][2] if len(spots) == 1 and spots[0][:2] == (0, len(text)) else None

    def statements(self, lines):
        """(line, words that give the context, words that hold the amount, plan named above) for the whole page."""
        lead, before = '', {}
        for n, t in lines:
            before[n] = lead
            if t and not t.startswith(('|', '<t', '</t')):
                lead = t
        for block in grids(lines):
            if (intro := before.get(block[0][0], '')).endswith((':', '：')) and EXAMPLE.search(intro):
                continue  # "a fictional example of pricing tiers"
            head = block[0][1]
            for n, row in block[1:]:
                for i, c in enumerate(row[1:], 1):
                    if i < len(head) and (re.search(r'\d', c) or UNLIMITED.search(c)):
                        self.cell = (head[i], c)
                        yield n, f'{head[i]} · {row[0]}', with_unit(c, head[i], row[0]), ''
        self.cell = None
        asked = ''  # a question, answered by the next line
        owner = {}  # plan named by the heading above, and by the line that introduces a list
        for n, t in joined_tags(lines):
            plan = {k for *_, k in self.named(simplify(t), 'plan')}
            if t.startswith('</'):
                owner.pop('tag', None)
            elif t.startswith('<') and not t.endswith('/>') and '</' not in t:
                for value in re.findall(r'\b(?:label|title|name)=["\']([^"\']+)["\']', t):
                    if inside := self.names_only(value):  # <TabItem label="Pro">
                        owner['tag'] = inside
            question, asked = asked, '' if t else asked
            if core(t).endswith(('?', '？')) and '|' not in t:
                asked = core(t)
            if heading := re.match(r'(#{1,6})\s', t):
                level = len(heading[1])
                owner = {k: v for k, v in owner.items() if k == 'tag' or isinstance(k, int) and k < level}
                if len(plan) == 1:
                    owner[level] = min(plan)
                continue
            item = re.match(r'(?:[-*+]|\d+[.)])\s', t)
            only = self.names_only(t) if len(plan) == 1 else None
            if t and not item:
                owner.pop('list', None)
            if only or t and not item and t.endswith(('：', ':')) and len(plan) == 1:
                owner['list'] = min(plan)
            if t.startswith('|') or not re.search(r'\d', words := simplify(t)) and not UNLIMITED.search(words):
                continue
            above = (
                owner.get('list')
                or owner.get('tag')
                or next((owner[k] for k in sorted((k for k in owner if isinstance(k, int)), reverse=True)), '')
            )
            for tag in re.finditer(r'<[A-Z][\w.]*\s([^<>]*)', t):
                pairs = [(words_before(k), next((x for x in v if x), '')) for k, *v in ATTRIBUTE.findall(tag[1])]
                label = ' '.join(v for k, v in pairs if k in ('name', 'plan', 'title', 'tier'))
                for k, v in pairs:
                    if re.search(r'\d', v) and k not in ('name', 'plan', 'title', 'tier'):
                        yield n, f'{label} · {k}', v, ''
            plain = re.sub(r'\]\([^)]*\)', ']', re.sub(r'<[^>]*>', ' ', t))
            for i, piece in enumerate(pieces(plain)):
                answer = question and not i and not self.named(simplify(piece), 'plan')
                yield n, question if answer else '', piece, above if not plan else ''

    def claims(self, lines):
        """Every amount on the page that has both a topic and a plan."""
        out = []
        for n, context, holder, above in self.statements(lines):
            context, text = simplify(context), simplify(holder)
            if '~~' in text or of_the_past(text):
                continue
            found = [(None, *x) for x in amounts(text)] + list(self.counts(text, context, above))
            for m in UNLIMITED.finditer(text):
                topic = self.one(context, 'topic') or self.nearest(text, m.start(), 'topic')
                kind = 'count' if topic in self.own else TOPICS[topic][0] if topic in TOPICS else None
                if kind and kind != 'money':
                    found.append((topic, kind, Decimal('Infinity'), self.own.get(topic, kind), m[0], *m.span()))
            for topic, kind, value, code, raw, a, b in found:
                here = clause(text, a, b)
                if OTHER.search(f'{context} {here}') or tense(text, a, b) == 'past' or LOWER.search(here):
                    continue
                counted = topic is not None
                if context:
                    topic, plan = topic or self.one(context, 'topic'), self.one(context, 'plan')
                else:
                    after = re.match(r'\s*[A-Za-z]*\s*(?:的|of\b)?\s*(?:[A-Za-z]+\s+)?', text[b:], re.I)
                    named_after = [k for start, _, k in self.named(text, 'topic') if start == b + after.end()]
                    topic = topic or (named_after[0] if named_after else self.nearest(text, a, 'topic'))
                    plan = self.nearest(text, a, 'plan') or above or None
                if kind == 'month' and (topic == 'backup' or self.own.get(topic) == 'ms'):
                    years, months = divmod(value, 12)
                    kind, code, value = 'ms', 'ms', years * YEAR + months * MONTH
                if RATE.match(text[b:] if kind == 'money' else re.sub(r'^\s*[A-Za-z]+', '', text[b:])):
                    continue
                if counted:
                    pass
                elif topic in self.own:
                    if self.own[topic] != code:
                        continue
                elif kind == 'money':
                    if YEARLY.search(f'{context} {here}') or YEARLY.search(text) and not BY_MONTH.search(here):
                        continue
                    monthly = MONTHLY.search(text)
                    if topic not in (None, 'price') and not monthly:
                        continue
                    topic = 'price' if topic == 'price' or monthly else None
                elif topic is None or TOPICS[topic][0] != kind:
                    continue
                elif kind == 'ms' and re.search(r'每\s*$|\bevery\s*$', text[:a], re.I):
                    continue  # "every 7 days" is a schedule, not a retention period
                if (
                    topic
                    and plan
                    and (
                        context
                        or value.is_infinite()
                        or above
                        and not text[:a].strip()
                        or re.search(ALLOWANCE.get(topic, ''), text, re.I)
                    )
                ):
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
                            cell=self.cell,
                            excerpt=holder if not context else f'{context}：{holder}',
                        )
                    )
        return out

    def differing(self, rule, value, page_claims):
        """Claims about the same topic and plan that give another amount than `value`."""
        want = self.subject(rule)
        if not want:
            return []
        return [c for c in page_claims if (c['topic'], c['plan'], c['kind']) == want and c['value'] != value]

    def agreeing(self, rule, value, page_claims):
        """Sentences that state the expected amount for this rule and give every other amount a topic of its own."""
        want = self.subject(rule)
        whole = {}
        for c in page_claims:
            whole.setdefault((c['line'], c['excerpt']), []).append(c)
        return {
            key
            for key, found in whole.items()
            if len(amounts(simplify(key[1]))) <= len(found)
            and {c['value'] for c in found if (c['topic'], c['plan'], c['kind']) == want} == {value}
        }
