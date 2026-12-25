"""Units, currencies and multipliers: what an amount such as "10 万次", "$20k" or "64 TB" is worth."""

import json
import re
import unicodedata
from hashlib import sha256

FACTORS = {
    **{f'{p}B': ('B', 1000**i) for i, p in enumerate('KMGTP', 1)},
    **{f'{p}iB': ('B', 1024**i) for i, p in enumerate('KMGTP', 1)},
    'ms': ('ms', 1),
    's': ('ms', 1000),
    'min': ('ms', 60000),
    'h': ('ms', 3600000),
    'day': ('ms', 86400000),
    'week': ('ms', 604800000),
    'month': ('month', 1),
    'year': ('month', 12),
}
WORDS = {
    word: unit
    for unit, words in {
        'ms': 'millisecond milliseconds 毫秒',
        's': 'second seconds sec secs 秒 秒钟',
        'min': 'minute minutes mins 分钟',
        'h': 'hour hours hr hrs 小时',
        'day': 'days 天',
        'week': 'weeks 周 星期',
        'month': 'months 个月',
        'year': 'years 年',
        'KB': 'kilobyte kilobytes 千字节',
        'MB': 'megabyte megabytes 兆字节',
        'GB': 'gigabyte gigabytes 吉字节',
        'TB': 'terabyte terabytes 太字节',
        'PB': 'petabyte petabytes 拍字节',
    }.items()
    for word in words.split()
}
COUNTERS = '个 人 位 席 名 次 条 份 项 字 字符 词 张 台 套 家 间 步 段 列 行'.split()
CURRENCIES = {
    name: code
    for code, names in dict(
        CNY='元 ¥ ￥ CNY RMB 人民币 块 块钱',
        USD='$ US$ USD 美元 dollar dollars',
        EUR='€ EUR 欧元 euro euros',
        GBP='£ GBP 英镑',
        HKD='HK$ HKD 港元 港币',
        SGD='S$ SGD 新元 新加坡元',
        JPY='JPY 日元',
    ).items()
    for name in names.split()
}
# "10 万次", "10k requests", "$2 million". Without this the number before it would be read alone.
MULTIPLIERS = {
    '百': 100,
    '千': 1000,
    '万': 10**4,
    '十万': 10**5,
    '百万': 10**6,
    '千万': 10**7,
    '亿': 10**8,
    '万亿': 10**12,
}
MULTIPLIERS |= {
    'k': 1000,
    'K': 1000,
    'thousand': 1000,
    'hundred': 100,
    'dozen': 12,
    'M': 10**6,
    'mn': 10**6,
    'million': 10**6,
}
MULTIPLIERS |= {'bn': 10**9, 'B': 10**9, 'billion': 10**9}
_names = lambda table: '|'.join(sorted(map(re.escape, table), key=len, reverse=True))
# "20w 次" is informal for 20 万次. Without a Chinese word after it, w may be a watt or a week.
MULTIPLIER = re.compile(
    rf'\s*({_names(MULTIPLIERS)}|[wW](?=\s*(?:{_names(COUNTERS)}|元|美元|块)))(?![A-Za-z]|米|克|字节|瓦)(?:\s*\+)?'
)
MONEY_BEFORE = re.compile(
    r'(?<![A-Za-z])(' + _names(c for c in CURRENCIES if not re.search('[a-z]|[\u4e00-\u9fff]', c)) + r')\s*$'
)
MONEY_AFTER = re.compile(
    r'\s*('
    + _names(c for c in CURRENCIES if re.search('[A-Za-z\u4e00-\u9fff]', c) and '$' not in c)
    + r')(?![A-Za-z])',
    re.I,
)
_by_name = {k.casefold(): v for k, v in CURRENCIES.items()}

SCALES = {*FACTORS, *CURRENCIES, *COUNTERS, *MULTIPLIERS}
SCALES |= {f'{a}{b}' for a in ('user', 'seat', 'member', 'project', 'request', 'time') for b in ('', 's')} | {
    '万元',
    'characters',
}
UNKNOWN = {'', '?', 'unknown', '待核实', '未知', 'unspecified', 'null', 'none', '-', 'tbd'}
PLANS = {
    'free': ('免费', '免费版', 'free plan', 'free tier'),
    'pro': ('专业', '专业版', 'pro plan'),
    'team': ('团队', '团队版', 'team plan', 'teams'),
    'enterprise': ('企业', '企业版', 'enterprise plan'),
}
PLAN_NAMES = {x: k for k, v in PLANS.items() for x in v}


def multiplier(after):
    """(scale, text) of the word that multiplies the number in front of `after`."""
    m = MULTIPLIER.match(after)
    return (MULTIPLIERS.get(m[1], 10**4), m[0]) if m else (1, '')


def money(text, a, b):
    """(currency, scale, text as written) of the number at text[a:b], or None when it is not money."""
    scale, word = multiplier(text[b:])
    end = b + len(word)
    after, before = MONEY_AFTER.match(text[end:]), MONEY_BEFORE.search(text[max(0, a - 20) : a])
    if not after and not before:
        return None
    code = CURRENCIES[before[1]] if before else _by_name[after[1].casefold()]
    return code, scale, (before[1] if before else '') + text[a:end] + (after[0] if after else '')


def scale_for(base, unit, value):
    """(base, scale) of an amount found in a text. A year is 365 days when the rule counts days; a month has no fixed
    length, and a number such as 2026 is a date."""
    if unit == 'year' and value >= 1000:
        return None, 1
    if base == 'ms' and unit == 'year':
        return base, 365 * FACTORS['day'][1]
    return FACTORS[unit]


def measure(unit):
    """(base, scale) of a declared unit: 'TB' -> bytes, '万元' -> CNY x 10000, '万次' -> 次 x 10000."""
    unit = WORDS.get(unit, unit)
    if unit in FACTORS:
        return FACTORS[unit]
    if unit in CURRENCIES:
        return CURRENCIES[unit], 1
    scale, word = multiplier(unit)
    rest = unit[len(word) :].strip()
    if word and rest:
        base, own = measure(rest)
        return base, own * scale
    return unit, 1


def key(x):
    if isinstance(x, (int, float)) and not isinstance(x, bool):
        x = str(x)
    return ' '.join(unicodedata.normalize('NFKC', x).casefold().split()) if isinstance(x, str) else ''


def plan(x):
    return PLAN_NAMES.get(key(x), key(x))


def fingerprint(v):
    return sha256(json.dumps(v, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]
