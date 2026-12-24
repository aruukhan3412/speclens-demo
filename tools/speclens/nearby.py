"""Statements that say too little to be matched by topic and plan.

"勘误：应为 64 TB" names neither. What ties it to a rule is its place: the same section as a
registered sentence, with an amount of the same kind. Findings are hints. Whatever is still not
understood is listed as unread, so that a new number is never passed over in silence."""

import re
from decimal import Decimal

import mentions
from documents import core, pieces
from units import CURRENCIES
from wording import DENY, PAST, tense

NOT_A_RULE = re.compile(
    r'示例|例如|举例|假设|请勿|未改为|未提升|未调整|未增加|并非|曾|不计入|不包含在|快照|\b(?:example|suppose|not)\b',
    re.I,
)
USED = re.compile(r'已用|已使用|用了|余额|剩余|还剩|用量|\b(?:used|usage|remaining|left)\b', re.I)
# Without a word of correction, a new amount must at least be stated as a limit.
CUE = re.compile(
    r'现在?[可已]|更新|最高|最大|最多|至多|上限|下限|只|仅|按|保留|限|可用|可达|应|不超过|不得|改|例外|[:：]|'
    r'\b(?:up to|max(?:imum)?|limit(?:ed)?|only|at most|kept|allow(?:s|ed)?|capped)\b',
    re.I,
)
OLD_YEAR = re.compile(r'(?:19|20)\d\d\s*年(?:时|底|初|间)|\b(?:in|back in) (?:19|20)\d\d\b', re.I)
REACH = 12  # lines after or before the registered sentence, within its section
CORRECTION = re.compile(
    r'勘误|更正|纠正|修正|有误|错误|笔误|应为|应该是|正确(?:值|数值|的是)|实为|实际(?:为|是|上限)|不对|写错|'
    r'已(?:经)?(?:缩短|延长|扩容|缩减|提升|提高|降低|下调|上调|调整|改为|变更|增加|减少|升级)|新(?:的)?(?:上限|额度|价格|标准|限额)|'
    r'\b(?:correction|erratum|errata|corrected|should (?:be|read|say)|actually|typo|has (?:been )?(?:changed|raised|increased|reduced|lowered)|'
    r'now|new (?:limit|price|quota))\b',
    re.I,
)
# A change that needs no number to make the registered one wrong.
WITHOUT_NUMBER = re.compile(
    r'减半|翻倍|翻番|加倍|(?:已|已经)(?:过期|过时|下线|停用|取消|失效|作废|废弃|停售)|以(?!上|下|前|后|内|外|及|便)[^。，]{1,14}为准|'
    r'\b(?:halved|doubled|tripled|out of date|outdated|no longer (?:applies|available|offered)|has been (?:retired|removed|discontinued)|'
    r'is (?:retired|discontinued))\b',
    re.I,
)
UNRELATED = re.compile(
    r'链接|密码|验证码|优惠码|优惠券|活动|版本号|\b(?:link|password|token|coupon|promo code|api version)\b', re.I
)
CONDITION = re.compile(r'如果|假如|若|当.{0,12}时|\b(?:if|when|once)\b', re.I)


def sections(lines):
    """Line number -> number of the heading it stands under."""
    out, current = {}, 0
    for n, t in lines:
        if re.match(r'#{1,6}\s', t):
            current = n
        out[n] = current
    return out


def sentences(lines):
    for n, t in lines:
        if t and not t.startswith(('|', '#')):
            for piece in pieces(t):
                yield n, piece


def kind_of(hit):
    return hit['unit'] if hit['unit'] in {'B', 'ms', 'month', *CURRENCIES.values()} else None


def closest(n, hits, place, order):
    """The registered sentences that a statement on line n can refer to: the last one before it, else the next one."""
    near = [h for h in hits if place.get(n) == place.get(h['line']) and abs(order[n] - order[h['line']]) <= REACH]
    before = [h['line'] for h in near if h['line'] <= n]
    at = max(before) if before else min((h['line'] for h in near), default=None)
    return [h for h in near if h['line'] == at]


def find(rule, row, name, lines, fresh, words, registered):
    """Hints for one rule on one page. `fresh` holds the sentences that this change wrote, or None without a base.
    `registered` holds the evidence of all rules, because a statement belongs to the sentence next to it."""
    order = {n: i for i, (n, t) in enumerate(x for x in lines if x[1])}
    hits = [h for h in registered if h['file'] == name and h.get('line') in order and 'value' in h]
    mine = [h for h in row['current']['evidence'] if h['file'] == name and h.get('line') in order and 'value' in h]
    if not mine:
        return []
    place, own = sections(lines), {core(h.get('piece') or h['excerpt']) for h in hits}
    want = words.subject(rule)
    out = []
    for n, piece in sentences(lines):
        text = re.sub(r'以[^，。]{1,14}为准', '', mentions.simplify(piece))  # names another page, not another topic
        near = closest(n, hits, place, order)
        hit = next((h for h in mine if h in near), None)
        if not hit or core(piece) in own or UNRELATED.search(text) or NOT_A_RULE.search(text):
            continue
        plans = {k for *_, k in words.named(text, 'plan')}
        topics = {k for *_, k in words.named(text, 'topic')}
        if want and (plans and want[1] not in plans or topics and want[0] not in topics):
            continue  # it says that it is about something else
        corrects = bool(CORRECTION.search(text))
        new = fresh is None or (n, core(piece)) in fresh
        found = [x for x in mentions.amounts(text) if x[2] == kind_of(hit) and tense(text, x[4], x[5]) != 'past']
        if want:
            found = [x for x in found if words.nearest(text, x[4], 'plan') in (None, want[1])]
        if USED.search(text):
            continue
        found = [x for x in found if not CONDITION.search(text[: x[4]])]
        aside = lambda x: mentions.OTHER.search(mentions.clause(text, x[4], x[5]))
        found = [x for x in found if corrects or not aside(x)]
        found = [x for x in found if not mentions.is_rate(text, x[5]) and not OLD_YEAR.search(text)]
        other = [x for x in found if x[1] != Decimal(hit['value'])]
        if other and len(other) == len(found):
            if corrects or new and fresh is not None and CUE.search(text):
                out.append(dict(line=n, raw=other[0][3], excerpt=piece, new=new))
        elif not found and WITHOUT_NUMBER.search(piece) and not re.search(r'尚未|并未|没有|\bnot\b', text):
            out.append(dict(line=n, raw='未写明新数值', excerpt=piece, new=new))
    return out


def unread(lines, fresh, explained, words):
    """New sentences with an amount or a correction that no rule, hint or known claim accounts for."""
    known = {(c['line'], c['excerpt']) for c in words.claims(lines)}
    out = []
    for n, piece in sentences(lines):
        if (n, core(piece)) not in fresh or n in explained or (n, piece) in known:
            continue
        text = mentions.simplify(piece)
        if mentions.amounts(text) or CORRECTION.search(text) and re.search(r'\d', text) or WITHOUT_NUMBER.search(text):
            if not PAST.search(text) or CORRECTION.search(text) or DENY.search(text):
                out.append(dict(line=n, excerpt=piece))
    return out
