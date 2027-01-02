"""What the words around a number say: plan, period, limit, tense, denial."""

import re
from collections import Counter
from datetime import date
from decimal import Decimal
from functools import lru_cache

import doc_context
from contracts import unit_of
from documents import NUMBER, UNIT_WORD, clean, core
from units import COUNTERS, CURRENCIES, FACTORS, WORDS, measure, money, multiplier, scale_for


def row_key(text):
    text = re.sub(r'[（(](?:现行|当前|current)[）)]$', '', text.strip(), flags=re.I)
    return words_of({'磁盘上限': '最大磁盘', '流量月限额': '每月流量'}.get(text, text))


UNITS = {w.casefold() for w in (*FACTORS, *WORDS) if w.isascii()}


FILLER = set(
    'a an and are as at be by can for from in is it of on or our per that the this to up us we with you your'.split()
)


def words_of(t):
    return list(_words(t))


@lru_cache(maxsize=100000)
def _words(t):
    """Words that carry meaning, without numbers, links and markup. Chinese text gives pairs of characters."""
    t = re.sub(r'\]\([^)]*\)', ']', t.replace('{value}', ' ').replace('{_}', ' '))
    out = [w for w in re.findall(r'[a-z][a-z-]*', t.casefold()) if w not in FILLER and w not in UNITS]
    for run in re.findall(r'[\u3400-\u9fff]+', t):
        out += [run[i : i + 2] for i in range(max(1, len(run) - 1))]
    return out


@lru_cache(maxsize=100000)
def alike(a, b):
    a, b = Counter(words_of(a)), Counter(words_of(b))
    if not a and not b:
        return 1
    return 2 * sum((a & b).values()) / max(1, sum(a.values()) + sum(b.values()))


PLAN_WORD = re.compile(
    r'\b(free|hobby|paid|starter|launch|scale|pro|plus|team|growth|business|enterprise|agent|premium|basic|standard)\b|(免费|付费|个人|基础|标准|专业|高级|团队|商业|企业|旗舰|家庭)版?',
    re.I,
)


@lru_cache(maxsize=100000)
def plan_of(text, a, b):
    """The plan a number belongs to: the nearest name before it in the sentence, or else right after it."""
    name = lambda m: (m[1] or m[2]).casefold()
    left = re.split(r'[.;。；]\s|[。；|]', text[:a])[-1]
    found = [name(m) for m in PLAN_WORD.finditer(left)]
    if found:
        return found[-1]
    m = PLAN_WORD.search(re.split(r'[.;,。；，|]', text[b:])[0])
    return name(m) if m else None


@lru_cache(maxsize=100000)
def around(text, a, b):
    """The words next to a number, up to the end of its clause."""
    left = re.split(r'[.;:。；：|]\s|[;。；：|]', text[:a])[-1][-60:]
    right = re.split(r'[.;:。；：|]\s|[;。；：|]', text[b:])[0][:45]
    return left + ' ' + right


PAST = re.compile(
    r'原为|原来|原先|原本|原(?=[^则因始]{0,12}$)|此前|之前|以前|曾经|曾为|过去|旧版|\b(?:formerly|previously|used to be|up from|down from|instead of)\b'
    # "was raised to 64 TB" gives the new value, not the old one
    r'|\b(?:was|were)\b(?!(?:\s+\w+)?\s+(?:changed|raised|increased|reduced|lowered|extended|cut|updated|set)\s+to\b)',
    re.I,
)


SOON = re.compile(r'即将|未来|计划于|\bupcoming\b', re.I)


NOW = re.compile(r'现在|目前|现为|现已|当前|如今|\b(?:now|currently|today)\b', re.I)


CHANGE = r'提升|提高|调整|增加|上调|下调|降低|降|扩大|改|变更|变|\b(?:increas|rais|chang|reduc|lower|upgrad|expand)\w*'


# "$0.35/GB-month", "per compute unit hour": the period may follow the unit that is counted.
_EACH = r'(?:/|\bper[\s-])\s*[A-Za-z]{1,12}(?:[\s-][A-Za-z]{1,12}){0,2}?[\s-]'
PERIODS = dict(
    秒=r'每秒|/\s*秒|/\s*s(?:ec(?:ond)?)?\b|(?:per|each|every) second\b|' + _EACH + r'sec(?:ond)?\b',
    分钟=r'每分钟|/\s*分钟|/\s*min(?:ute)?\b|(?:per|each|every) minute\b|' + _EACH + r'min(?:ute)?\b',
    小时=r'每小时|/\s*小时|/h(?:r|our)?\b|(?:per|each|every) hour\b|hourly|' + _EACH + r'h(?:ou)?r\b',
    天=r'每天|每日|/\s*[天日]|/day\b|(?:per|each|every|a) day\b|daily|' + _EACH + r'day\b',
    周=r'每周|每星期|/\s*周|/w(?:ee)?k\b|(?:per|each|every) week\b|weekly|' + _EACH + r'week\b',
    月=r'每个?月|/\s*月|/mo(?:nth)?\b|(?:per|each|every) month\b|monthly|\ba month\b|[·・]\s*月|' + _EACH + r'mo(?:nth)?\b',
    季度=r'每(?:个)?季度?|/\s*季度?|/quarter\b|(?:per|each|every) quarter\b|quarterly',
    年=r'每年|/\s*年|/y(?:ea)?r\b|(?:per|each|every|a) year\b|yearly|annual|[·・]\s*年|' + _EACH + r'y(?:ea)?r\b',
)


# "cannot exceed 5 GB" and "don't create more than 5" are ways to write a limit.
_NO = r"\b(?:cannot|can not|never|not|(?:can|do|does|did|is|are|was|were|will|wo|would|must|should)n?['’]t)\b"
_MORE = r'(?=\s+(?:\w+\s+){0,3}?(?:exceed|(?:more|larger|bigger|longer|greater|higher|over) ?(?:than)?)\b)'


UPPER = re.compile(
    r'[≤<＜]|最大|最多|最高|最长|至多|不超过|(?:不能|不得|不可|不允许|无法)[^，。；]{0,6}?(?:超过|超出|多于|大于|高于)|上限|以内|不多于|不高于|不大于|\b(?:maximum|max|at most|up to|no more than|limited to)\b|'
    + _NO
    + _MORE,
    re.I,
)


LOWER = re.compile(
    r'\b(?:from|starting (?:at|from))\s*[$€£¥]?\s*#|#\s*(?:元|美元|次|个|人|名|位|项|条)\s*起(?![来始])|#\s*(?:[A-Za-z]+|小时|天)?\s*起(?!来)|[≥>＞]|#\s*[A-Za-z]*\s*\+|最小|最少|最低|最短|至少|不低于|不少于|下限|以上(?!传)|起步|\b(?:at least|minimum|no less than|or more)\b',
    re.I,
)


BASIS = dict(
    工作区=r'每(?:个)?工作区|/\s*工作区|(?:per|each|every|/)\s*workspace\b',
    设备=r'每(?:台|个)?设备|/\s*设备|(?:per|each|every|/)\s*device\b',
    服务器=r'每(?:台|个)?服务器|/\s*服务器|(?:per|each|every|/)\s*server\b',
    集群=r'每(?:个)?集群|/\s*集群|(?:per|each|every|/)\s*cluster\b',
    实例=r'每(?:个)?实例|/\s*实例|(?:per|each|every|/)\s*instance\b',
    用户=r'每[个名位]?(?:用户|人|成员|席位|账户|账号)|/\s*(?:用户|人|成员|席位|账户|账号)|(?:per|each|every|/)\s*(?:user|member|seat|account)\b',
    项目=r'每(?:个)?项目|/\s*项目|(?:per|each|every|/)\s*project\b',
    合计=r'共享|共用|合计|总共|\b(?:shared|combined|in total)\b',
    团队=r'每(?:个)?(?:团队|组织)|/\s*(?:团队|组织)|(?:per|each|every|/)\s*(?:team|org(?:ani[sz]ation)?)\b',
    地区=r'每(?:个)?(?:地区|区域)|/\s*(?:地区|区域)|(?:per|each|every|/)\s*region\b',
    分支=r'每(?:个)?分支|/\s*分支|(?:per|each|every|/)\s*branch\b',
)


LIMITS = dict(
    约数=r'约|~\s*[$€£¥]?\s*#|(?<![最附])近\s*#|(?<![\u3400-\u9fff])数\s*#|#\s*(?:多|余(?!额)|几)|大概|大致|接近|将近|左右|\b(?:about|approximately|approx|roughly|around)\b',
    地域或对象限制=r'仅限|只限|限于|限首个|仅适用|\b(?:only (?:for|in)|limited to customers)\b',
    除外条件=r'不含|不包括|除外|\b(?:excluding|except|not including)\b',
    优惠或试用=r'测试期|试用|首月|首年|限时|促销|含赠送|含赠额|内测|公测|\b(?:trial|beta|preview|promotion|first month)\b',
    倍数=r'#\s*x\b|\d?\s*[倍]|\b(?:twice|double)\b',
    额外=r'额外|另加|\b(?:additional|extra)\b',
    期限=r'截至|截止|有效期|\b(?:through|until|expires?)\b[^.;]{0,12}\d{4}',
)


RANGE_AFTER = re.compile(r'\s*(?:[A-Za-z%]+|小时|[天元次个])?\s*[-–—~～至到]\s*[$€£¥]?\s*\d')
RANGE = re.compile(r'\d\s*(?:[A-Za-z%]+|小时|天)?\s*(?:[-–—~～至到]|\bto\b)\s*[$€£¥]?\s*$')


DENY = re.compile(
    r'不再|并非|不是|取消|暂停|停止|停用|停售|废止|作废|暂不提供|已失效|废弃|下线|\b(?:discontinued|removed|suspended|deprecated)\b|\bno longer\b|'
    + _NO
    + _MORE.replace('(?=', '(?!'),
    re.I,
)


MONTHS = 'jan feb mar apr may jun jul aug sep oct nov dec'.split()
_MONTH = rf'(?:{"|".join(MONTHS)})[a-z]*\.?'
DATE = (
    r'(?:20\d{2}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日|20\d{2}-\d{2}-\d{2}(?!\d)'
    rf'|{_MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+20\d{{2}}\b|\d{{1,2}}(?:st|nd|rd|th)?\s+{_MONTH},?\s+20\d{{2}}\b)'
)
# Only dates attached to an effective-time phrase govern a nearby claim.
EFFECTIVE = re.compile(
    rf'(?:自|从|将于|于|(?=20\d\d\s*年[^。]{{1,14}}日起)|\b(?:effective(?: on)?|starting|beginning|from|as of|on)\s+)\s*({DATE})',
    re.I,
)
# "60 天，2031 年 1 月 1 日起生效": the date follows the amount and is the next number after it.
EFFECTIVE_AFTER = re.compile(
    r'^[^\d。；;]{0,40}?(?:'
    rf'({DATE})\s*(?:起|开始|后)?\s*(?:正式)?(?:生效|执行|实施|施行|起|开始)'
    rf'|(?:自|从|将?于|\b(?:effective(?: on)?|starting|beginning|from|as of|on))\s*({DATE}))',
    re.I,
)


def today():
    return date.today()


def as_date(text):
    numbers = [int(x) for x in re.findall(r'\d+', text)]
    if name := re.search(r'[a-z]{3}', re.sub(r'\d(?:st|nd|rd|th)', '', text), re.I):
        day, year = numbers
        numbers = [year, MONTHS.index(name[0].lower()) + 1, day]
    try:
        return date(*numbers)
    except ValueError:
        return None


def effective_date(text, after=''):
    """The date from which an amount applies, when it is written before the amount, or else right after it."""
    if matches := EFFECTIVE.findall(text):
        return as_date(matches[-1])
    m = EFFECTIVE_AFTER.match(after)
    return as_date(m[1] or m[2]) if m else None


def tense(text, a, b):
    """Whether the words tie this number to an earlier or a later time. The current value gives ''."""
    return _tense(text, a, b, today())


@lru_cache(maxsize=100000)
def _tense(text, a, b, day):
    left = re.split(r'[。；;，,（(]|\.\s', text[:a])[-1]
    left = left[max([m.start() for m in NOW.finditer(left)] or [0]) :]
    right = re.split(r'[。；;，,（()）]|\.\s', text[b:])[0]
    if re.match(
        r'\s*\S{0,12}\s*[（(]\s*(?:旧|原|已废弃|old|former|formerly|previous|previously|deprecated)[值价]?\s*[)）]',
        text[b:],
        re.I,
    ):
        return 'past'  # 60 TB（旧）
    if NOW.match(left):
        return ''
    if re.search(r'(?:从|由)\s*[$€£¥]?\s*$', left) and re.search(
        r'^.{0,24}?(?:' + CHANGE + r')[^\d]{0,8}(?:至|到|为)', right
    ):
        return 'past'
    if re.search(r'\bfrom\s*[$€£¥]?\s*$', left, re.I) and re.search(CHANGE, left, re.I) and re.search(r'\bto\b', right):
        return 'past'
    if PAST.search(left) or re.match(r'\s*\S{0,12}\s*(?:previously|before)\b', right):
        return 'past'
    whole = re.split(r'[。；;（(]|\.\s', text[:a])[-1]
    stamp = effective_date(whole, text[b:])
    if stamp and stamp > day:
        return stamp.isoformat()
    year = re.search(
        r'(20\d\d)\s*年[^。；，,]{0,10}(?:起|开始|后)|\b(?:starting|effective|from|as of)\b[^.;]{0,20}\b(20\d\d)\b',
        whole,
        re.I,
    )
    if year and int(year[1] or year[2]) > day.year:
        return (year[1] or year[2]) + ' 年起'
    return '未来' if SOON.search(left) else ''


TAG = re.compile(r'</?[A-Za-z][^<>]{0,2000}>')


# "不能申请退款" denies; "不能超过 5 GB" is only another way to write a limit.
FORBID = re.compile(
    r'(?:不能|不可以?|不得|不允许|不予|无法|禁止|不支持|不提供|不会|不需要|不(?:再|会|能)?(?:包含|保留|保存|赠送|附赠|开放|享有)|(?:没有|并未|未)(?:包含|保留|保存|赠送|提供|开放))(?![^，。；#]{0,6}(?:超过|超出|多于|大于|高于|少于|低于|小于))'
    r'|\bunable to\b|' + _NO + _MORE.replace('(?=', '(?!').replace('exceed|', 'exceed|less|fewer|smaller|shorter|'),
    re.I,
)
# "Neon doesn't retain a history of changes, with a default of 6 hours": the verb stands in an earlier clause.
REFUSED = re.compile(
    rf'(?:{_NO}|\bno longer)\s+(?:\w+\s+)?(?:include|support|retain|keep|provide|offer|allow|store)s?\b(?!.*\b(?:but|however|only|until|unless)\b)'
    r'|不(?:再|会)?(?:包含|保留|保存|提供|支持|赠送)(?!.*(?:但|不过|只|仅|除非))',
    re.I,
)


# "14 天内" and "14 天后" are opposite conditions.
WITHIN = re.compile(r'\bwithin\b[^,.;#]{0,12}#|#\s*(?:[个\w]{0,4}?)\s*(?:以内|之内|内(?!存|容|部))', re.I)
LATER = re.compile(r'\b(?:after|beyond)\b[^,.;#]{0,12}#|#\s*(?:[个\w]{0,4}?)\s*(?:之后|以后|后)', re.I)


def untag(text):
    """Blank out HTML and MDX tags, so that their angle brackets are not read as "less than". Positions stay the same."""
    return TAG.sub(lambda m: ' ' * len(m[0]), text) if '<' in text else text


def sense(text, a, b):
    """Period, limit and denial stated for the number: first in its own clause, else in the sentence."""
    text = untag(text)
    own = re.split(r'[。；;，,]|\.\s', text[:a])[-1] + ' # ' + re.split(r'[。；;，,]|\.\s', text[b:])[0]
    find = lambda t, group=PERIODS: {k for k, rx in group.items() if re.search(rx, t, re.I)}
    whole = re.split(r'[。；;]|\.\s', text[:a])[-1] + ' # ' + re.split(r'[。；;]|\.\s', text[b:])[0]
    lead = re.split(r'[。；;]|\.\s', text[:a])[-1]
    return dict(
        basis=find(own, BASIS),
        bases=find(text, BASIS),
        limits={k for k in find(whole, LIMITS) if k != '约数' or re.search(LIMITS[k], own, re.I)},
        span=bool(RANGE.search(text[:a]) or RANGE_AFTER.match(text[b:])),
        own=find(own),
        period=find(own) or find(text),
        upper=bool(UPPER.search(own)),
        lower=bool(LOWER.search(own)),
        within=bool(WITHIN.search(own)),
        later=bool(LATER.search(own)),
        deny=bool(DENY.search(own) or FORBID.search(own) or REFUSED.search(lead) or doc_context.expired(whole) or '暂不提供' in whole),
    )


def find_all(text, group):
    return {k for k, rx in group.items() if re.search(rx, text, re.I)}


def same_basis(line, text, a, b):
    at = line.index('{value}')
    return bool(sense(line, at, at + 7)['basis'] & sense(text, a, b)['basis'])


TERMS = ('统计周期', '计算对象')


def marks_of(text):
    """Every period and basis named in a sentence."""
    return find_all(text, PERIODS) | find_all(text, BASIS)


def shift(line, text, a, b):
    """Say how the meaning changed when the number stayed the same, or ''."""
    at = line.index('{value}')
    old, new = sense(line, at, at + 7), sense(text, a, b)
    line, text = untag(line), untag(text)
    say = lambda x: '、'.join('共享或合计' if k == '合计' else '每' + k for k in sorted(x))
    why = []
    if (old['own'] or new['own']) and old['period'] and new['period'] and not old['period'] & new['period']:
        why.append(f'{TERMS[0]}由“{say(old["period"])}”变为“{say(new["period"])}”')
    elif new['own'] - find_all(line, PERIODS):
        why.append(f'{TERMS[0]}新增“{say(new["own"] - find_all(line, PERIODS))}”')
    if new['basis'] - old['bases']:
        why.append(f'{TERMS[1]}变为“{say(new["basis"])}”')
    if old['own'] and not new['period']:
        why.append('原统计周期未再说明')
    if old['basis'] and not new['bases']:
        why.append('原计算对象未再说明')
    if old['upper'] and not new['upper'] and not new['lower']:
        why.append('原上限约束未再说明')
    if old['lower'] and not new['lower'] and not new['upper']:
        why.append('原下限约束未再说明')
    if old['deny'] and not new['deny']:
        why.append('原否定条件未再说明')
    charge = r'(?<!是否)不收费(?!用)|超出后(?:免费|不收费|立即封停|停止服务|按小时计费)|不再收费|免收|不再收取|免费使用|no (?:extra )?charge'
    if bool(re.search(charge, text, re.I)) != bool(re.search(charge, line, re.I)):
        why.append('计费条件变化')
    if '不足' in text and '不足' not in line:
        why.append('新增不足条件')
    if new['deny'] and not old['deny']:
        why.append('出现否定表述')
    if new['lower'] and not old['lower']:
        why.append('约束由上限变为下限' if old['upper'] else '新增下限约束')
    if new['upper'] and not old['upper']:
        why.append('约束由下限变为上限' if old['lower'] else '新增上限约束')
    if old['within'] and new['later'] or old['later'] and new['within']:
        why.append('期限由“之内”变为“之后”' if new['later'] else '期限由“之后”变为“之内”')
    if new['span'] and not old['span']:
        why.append('由单一数值变为区间')
    if new['limits'] - old['limits']:
        why.append('新增限定条件：' + '、'.join(sorted(new['limits'] - old['limits'])))
    return '；'.join(why)


CN = dict(zip('零一二三四五六七八九', range(10)), 两=2, 十=10, 百=100, 千=1000, 万=10**4, 亿=10**8)


_NOT_AFTER = r'(?<![第每近几数上零一二两三四五六七八九十百千万亿〇\d])'
CN_NUMBER = re.compile(
    _NOT_AFTER + r'(?:([一二两三四五六七八九十百千万亿零]+)(?=\s*(?:个月|小时|分钟|[天周年秒]|[KMGTP]i?B\b))'
    # "二十五名", "十万份". A lone "一个" is an article, and "二元" is a word.
    r'|([二两三四五六七八九十]|[一二两三四五六七八九十百千万亿零]{2,})(?=\s*[个名位人次条项份台张席](?!月))'
    r'|(十|[一二两三四五六七八九十百千万亿零]{2,})(?=\s*元))'
)


def chinese_number(text):
    """二十五 -> 25, 十万 -> 100000. None for "三五" (some) and "二六" (part of a year)."""
    if re.search(r'[一二两三四五六七八九]{2}', text):
        return None
    total = section = now = 0
    for c in text:
        if CN[c] >= 10**4:
            total, section, now = (total + section + now or 1) * CN[c], 0, 0
        elif CN[c] >= 10:
            section, now = section + (now or 1) * CN[c], 0
        else:
            now = CN[c]
    return total + section + now


# "7 日" is a length of time; "9 月 7 日" and "7 日起" are dates.
DAYS = re.compile(r'(?<![\d月.])(?<!月 )(\d+)\s*日(?![\u3400-\u9fff\d]|\s*\d)')


ENGLISH = dict(zip('two three four five six seven eight nine ten eleven twelve'.split(), range(2, 13)))
ENGLISH |= dict(fourteen=14, fifteen=15, twenty=20, thirty=30, forty=40, fifty=50, sixty=60, ninety=90)
LONG_UNIT = r'(?:second|minute|hour|day|week|month|year|(?:kilo|mega|giga|tera|peta)byte|[KMGTP]i?B)s?\b'
ENGLISH_NUMBER = re.compile(
    rf'(?<![A-Za-z-])(one(?=[\s-]+{LONG_UNIT})|{"|".join(ENGLISH)})(?:[\s-]+(?={LONG_UNIT})|\s+(?=[a-z]{{3,}}s\b))',
    re.I,
)
HALF = re.compile(rf'\bhalf an? (?={LONG_UNIT})|半(?=(?:天|年|小时))|半个(?=(?:月|小时))', re.I)
# "一年半", "两个半月"; not "半价"
AND_HALF = re.compile(r'(\d+|一)\s*(?:(年|天|周|小时)半(?![价数])|个半(?=月|小时))')
HYPHEN = re.compile(rf'(?<=\d)-(?={LONG_UNIT})', re.I)


def digits(text):
    """Write Chinese numerals in front of a unit as digits, so 七天 reads like 7 天."""

    def value(m):
        number = chinese_number(m[1] or m[2] or m[3])
        return m[0] if number is None else f' {number} '

    text = CN_NUMBER.sub(value, text)
    text = HYPHEN.sub(' ', ENGLISH_NUMBER.sub(lambda m: f'{ENGLISH.get(m[1].lower(), 1)} ', text))
    text = HALF.sub(lambda m: '0.5 个' if m[0] == '半个' and text[m.end()] == '月' else '0.5 ', text)
    text = AND_HALF.sub(lambda m: f'{m[1].replace("一", "1")}.5 {m[2] or "个"}', text)
    return DAYS.sub(r'\1 天', text)


CODES = set(CURRENCIES.values())
COUNTER = re.compile(r'\s*(' + '|'.join(sorted(COUNTERS, key=len, reverse=True)) + ')')


def same_kind(text, s, line, cell=False):
    return list(_same_kind(text, unit_of(s), line, cell))


@lru_cache(maxsize=100000)
def _same_kind(text, unit, line, cell):
    """Numbers written with the same currency sign or unit as the rule's number: value, text, likeness of the words around it."""
    left, right = line.split('{value}')
    cash = money(left + '9' + right, len(left), len(left) + 1)
    base, _ = measure(unit)
    known = unit in FACTORS
    home = around(line, len(left), len(left) + 7)
    noun = words_of(right[len(multiplier(right)[1]) :][:40])[:3]
    out = []
    for m in re.finditer(r'(?<![A-Za-z0-9_.,])' + NUMBER + r'(?![A-Za-z0-9_]*\d)', text):
        before, after = text[: m.start()], text[m.end() :]
        found = UNIT_WORD.match(after)
        kind = WORDS.get(found[1], found[1]) if found else None
        times, word = multiplier(after) if not known else (1, '')
        here_cash = money(text, *m.span())
        if re.search(r'第\s*$', before) or re.match(r'\s*[%‰]', after) and unit not in ('%', '‰'):
            continue
        if known:
            in_base, factor = scale_for(base, kind, Decimal(m[0].replace(',', ''))) if kind else ('', 1)
            ok = in_base == base
        elif cash or base in CODES:
            ok = here_cash is not None and here_cash[0] == (cash[0] if cash else base)
            if not cash and not here_cash:  # a bare price column
                near = words_of(after[:40])[:3]
                ok = not found and (bool(noun) and noun[0] in near or bool(near) and near[0] in noun)
        else:
            # The word after the number says what is counted: "10 snapshots", "16 CU".
            near = words_of(after[len(word) :][:40])[:3]
            ok = not found and not here_cash and (bool(noun) and noun[0] in near or bool(near) and near[0] in noun)
        if unit in ('%', '‰'):
            ok = after.lstrip().startswith(unit)
        if not ok:
            continue
        here = around(text, m.start(), m.end())
        # "Free ... 5 GB" is never the new wording of "paid ... 100 GB".
        mine, theirs = plan_of(line, len(left), len(left) + 7), plan_of(text, m.start(), m.end())
        if mine and theirs and mine != theirs and not cell:
            continue  # in a table the heading names the plan
        scale = factor if known else times
        raw = here_cash[2] if here_cash else m[0] + (word.rstrip() or (' ' + found[1] if found else ''))
        if word and (counter := COUNTER.match(after[len(word) :])) and not here_cash:
            raw += counter[1]
        sign = -1 if re.search(r'(?:^|[^\w)\]])[-−]\s*[$€£¥]?$', before) else 1
        if sign < 0:
            raw = '-' + raw
        out.append(
            (
                sign * Decimal(m[0].replace(',', '')) * scale,
                raw,
                alike(home, here) if words_of(home) else -1,
                m.start(),
                m.end(),
            )
        )  # -1: nothing next to the number to compare
    return out


def row_likeness(old, new, at=None):
    """Same table row: the same columns, and the same name or otherwise the same cells."""
    if len(old) != len(new):
        return 0
    if row_key(old[1]) and row_key(old[1]) == row_key(new[1]):
        return 0.9
    rest = (
        [
            re.sub(NUMBER, '#', core(c).replace('{value}', '#').replace('{_}', '#'))
            for i, c in enumerate(old)
            if i > 1 and i != at
        ],
        [re.sub(NUMBER, '#', core(c)) for i, c in enumerate(new) if i > 1 and i != at],
    )
    return (
        0.7
        if set(row_key(old[1])) & set(row_key(new[1])) and [clean(c) for c in rest[0]] == [clean(c) for c in rest[1]]
        else 0
    )
