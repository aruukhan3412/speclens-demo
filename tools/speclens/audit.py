"""Deterministic comparison of evidence-linked, typed claims. Python 3.10+."""

import json
import re
import unicodedata
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from difflib import SequenceMatcher
from hashlib import sha256
from itertools import combinations

from evidence import UNLIMITED, cn_value, dates, normalize, number_words, run

SCOPE = ('product', 'plan', 'region', 'period', 'version', 'audience', 'condition', 'effective')
UNKNOWN = {'', '?', 'unknown', '待核实', '未知', 'unspecified', 'null', 'none', '-', 'tbd'}
FACTORS = {
    'PB': ('B', 10**15),
    'PiB': ('B', 2**50),
    'TB': ('B', 10**12),
    'TiB': ('B', 2**40),
    'MB': ('B', 10**6),
    'GB': ('B', 10**9),
    'MiB': ('B', 2**20),
    'GiB': ('B', 2**30),
    'KB': ('B', 1000),
    'KiB': ('B', 1024),
    'h': ('ms', 3600000),
    'min': ('ms', 60000),
    's': ('ms', 1000),
    'ms': ('ms', 1),
    'day': ('ms', 86400000),
    'week': ('ms', 604800000),
    'month': ('month', 1),
    'year': ('month', 12),
}
# Plain counts: the metric says what is counted, so 5 个 and 5 users are the same amount.
COUNTS = {
    x: ('count', 1)
    for x in (
        '个',
        '人',
        '位',
        '席',
        '名',
        '次',
        '条',
        '份',
        '项',
        'user',
        'users',
        'seat',
        'seats',
        'member',
        'members',
        'project',
        'projects',
        'request',
        'requests',
        'time',
        'times',
    )
}
COUNTS |= {
    x: ('count', 1) for x in ('字', '字符', '词', '张', '台', '套', '家', '间', '步', '段', '列', '行', 'characters')
}
COUNTS |= {
    '万': ('count', 10**4),
    'k': ('count', 1000),
    'K': ('count', 1000),
    'M': ('count', 10**6),
    'million': ('count', 10**6),
}
MONEY = {
    x: (code, 1)
    for code, names in dict(
        CNY=('元', '¥', '￥', 'CNY', 'RMB', '人民币'),
        USD=('$', 'USD', '美元'),
        EUR=('€', 'EUR', '欧元'),
        GBP=('£', 'GBP', '英镑'),
    ).items()
    for x in names
}
MONEY['万元'] = ('CNY', 10000)
SCALES = {**COUNTS, **MONEY, **FACTORS}
METRICS = {
    'storage_limit': ('storage limit', 'storage quota', '存储上限', '存储限额'),
    'max_file_size': ('maximum file size', 'max file size', '单文件上限', '最大文件大小'),
    'retention': ('retention period', 'retention duration', '保留时间', '保留期'),
    'seat_price': ('price per seat', '每席价格', '每席位价格'),
}
ALIASES = {x: k for k, v in METRICS.items() for x in v}
NUM = re.compile(r'(?<![\d.,])[-+]?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?(?!\d|[.,]\d)')
HEDGE = re.compile(
    r'约为|大约|预计|可能|仅供参考|大致|\b(?:approx(?:imately)?|estimated|roughly|typically|usually|about)\b|(?-i:\bmay\b)',
    re.I,
)
ALL_PLANS = {
    '所有套餐',
    '全部套餐',
    '各套餐',
    '每个套餐',
    '所有版本',
    '全部',
    '所有',
    'all plans',
    'all',
    'every plan',
    'any plan',
}
PLANS = {
    'free': ('免费', '免费版', 'free plan', 'free tier'),
    'pro': ('专业', '专业版', 'pro plan'),
    'team': ('团队', '团队版', 'team plan', 'teams'),
    'enterprise': ('企业', '企业版', 'enterprise plan'),
}
PLAN_NAMES = {x: k for k, v in PLANS.items() for x in v}
CLASH = ('conflict_candidate', 'text_differs')
OPS = {'eq', 'lt', 'le', 'gt', 'ge', 'range'}


def key(x):
    if isinstance(x, (int, float)) and not isinstance(x, bool):
        x = str(x)
    return ' '.join(unicodedata.normalize('NFKC', x).casefold().split()) if isinstance(x, str) else ''


def plan(x):
    return PLAN_NAMES.get(key(x), key(x))


def fingerprint(v):
    return sha256(json.dumps(v, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]


def bounds(row):
    unit = WORDS.get(row['unit'], row['unit']) if isinstance(row['unit'], str) else row['unit']
    op = row.get('op', 'eq')
    if op not in OPS or not isinstance(unit, str) or key(unit) in UNKNOWN:
        raise ValueError('Invalid comparison type or unit')
    if unit == 'basis':
        if not row.get('basis') or row.get('literal', '') not in row['quote'] or not row.get('literal'):
            raise ValueError('Missing basis phrase')
        return unit, (0, True, 0, True), row.get('binding_checked') is True
    if unit == 'bool':
        if type(row['value']) is not bool or op != 'eq':
            raise ValueError('Expected true or false')
        return unit, (row['value'], True, row['value'], True), row.get('polarity_checked') is True
    if unit == 'text':
        said = row.get('value')
        if not isinstance(said, str) or not normalize(said) or normalize(said) not in normalize(row['quote']):
            raise ValueError('Text value must be copied from the excerpt')
        meaning = key(row.get('means') or said)
        return 'text', (meaning, True, meaning, True), row.get('binding_checked') is True
    if unit == 'date':
        if row['value'] not in [d for _, _, d in dates(row['quote'])]:
            raise ValueError(
                'Date missing from excerpt, expected one of ' + str([d for _, _, d in dates(row['quote'])])
            )
        parts = [int(x) for x in row['value'].split('-')]
        first = date(*parts, *[1] * (3 - len(parts)))
        last = first if len(parts) == 3 else (first.replace(day=28) + timedelta(4)).replace(day=1) - timedelta(1)
        if op == 'range':
            raise ValueError('Give a date range as two rows')
        low, high = Decimal(first.toordinal()), Decimal(last.toordinal())
        return (
            'date',
            (
                None if op in ('le', 'lt') else high if op == 'gt' else low,
                op != 'gt',
                None if op in ('ge', 'gt') else low if op == 'lt' else high,
                op != 'lt',
            ),
            row.get('binding_checked') is True,
        )
    if row.get('value') == 'unlimited':
        if re.search(
            r'\b(?:not|no longer|isn.t|never)\s+(?:\w+\s+)?unlimited|(?:不是|并非|不再)\s*(?:无限|不限)',
            row['quote'],
            re.I,
        ):
            raise ValueError('The excerpt denies unlimited')
        if not UNLIMITED.search(row['quote']) and not re.search(
            r'\b(?:no|not|without)\b.{0,60}\blimit|(?:没有|无|不设).{0,12}(?:上限|限制)', row['quote'], re.I
        ):
            raise ValueError('The excerpt does not say unlimited')
        top = Decimal('Infinity')
        return SCALES.get(unit, (unit, 1))[0], (top, True, top, True), row.get('binding_checked') is True
    nums = [(m.start(), m.end(), Decimal(m[0].replace(',', ''))) for m in NUM.finditer(row['quote'])]
    stable = not HEDGE.search(row['quote']) or row.get('hedge_checked') is True
    base, scale = SCALES.get(unit, (unit, 1))

    def extract(field):
        nonlocal stable
        try:
            n = Decimal(str(row[field]))
        except ArithmeticError:
            raise ValueError(f'“{row[field]}”不是数字；要比较文字，请加 unit: text') from None
        if not n.is_finite() or abs(n.adjusted()) > 30 or len(n.as_tuple().digits) > 18:
            raise ValueError('Invalid numeric magnitude')
        matches = [m for m in nums if m[2] == n] or [m for m in number_words(row['quote']) if m[2] == n]
        matches = matches or [
            (m.start(), m.end(), n)
            for m in re.finditer('[零一二两三四五六七八九十百]+', row['quote'])
            if cn_value(m[0]) == n
        ]
        if not matches:
            raise ValueError(f'Numeric value missing from excerpt: {row[field]}')
        if len(nums) > (2 if op == 'range' else 1) and row.get('binding_checked') is not True:
            stable = False
        for match in matches:
            suffix = UNIT.match(row['quote'][match[1] :])
            if suffix and WORDS.get(suffix[1], suffix[1]) != unit:
                stable = False
            if row['quote'][match[1] :].lstrip().startswith('%') and unit != '%':
                stable = False
        return n * scale

    n = extract('value')
    hi = extract('upper') if op == 'range' else n
    if hi < n:
        raise ValueError('Inverted bounds')
    if (
        re.search(r'\b(?:starts? (?:at|from)|at least|more than|less than)\b|起价|至少|多于|低于', row['quote'], re.I)
        and op == 'eq'
    ):
        stable = False
    return base, (None if op in ('le', 'lt') else n, op != 'gt', None if op in ('ge', 'gt') else hi, op != 'lt'), stable


def before(a, b):
    return a[2] is not None and b[0] is not None and (a[2] < b[0] or (a[2] == b[0] and not (a[3] and b[1])))


WORDS = {
    'milliseconds': 'ms',
    'millisecond': 'ms',
    '毫秒': 'ms',
    'hours': 'h',
    'hour': 'h',
    '小时': 'h',
    'minutes': 'min',
    'minute': 'min',
    '分钟': 'min',
    'seconds': 's',
    'second': 's',
    '秒': 's',
    '天': 'day',
    'days': 'day',
    'weeks': 'week',
    '周': 'week',
    'months': 'month',
    'month': 'month',
    '个月': 'month',
    'years': 'year',
    'year': 'year',
    '年': 'year',
}
UNIT = re.compile(r'(?:\s*|-)(' + '|'.join(sorted({*FACTORS, *WORDS}, key=len, reverse=True)) + r')(?![a-zA-Z])')


def automatic(row):
    """Extract a single scalar, refusing ambiguous numbers or operators."""
    if 'unit' in row or 'value' in row:
        raise ValueError('Choose manual or automatic extraction')
    q = row['quote']
    numbers = list(NUM.finditer(q))
    if len(numbers) != 1:
        raise ValueError('Automatic mode requires one unambiguous number')
    n = numbers[0]
    match = re.match(
        r'\s*(TiB|GiB|MiB|KiB|TB|GB|MB|KB|ms|minutes?|min|hours?|seconds?|weeks?|days?|h|s|小时|分钟|秒|天|周|次|%)(?![a-zA-Z])',
        q[n.end() :],
    )
    if not match:
        raise ValueError('No supported unit next to value')
    unit = WORDS.get(match[1], match[1])
    if re.search(
        r'(?i)\b(?:under|above|less|over|more|from|minimum|between|at least|not|up to|maximum|max|min|at most)\b|[<>≤≥]|至少|超过|起步|不到|最多|最高|最少|最低|最大|最小|不低于|不超过|以内|以上|上限|下限',
        q,
    ):
        return dict(row, unit=unit, value=n[0].replace(',', ''), exact=False)
    return dict(row, unit=unit, value=n[0].replace(',', ''))


def unpaired(rows):
    """Metrics seen in one source only: a missing page, or one metric under two names."""
    seen = defaultdict(set)
    for r in rows:
        if r.get('type') != 'context' and not r.get('free'):
            metric = key(r['metric'])
            seen[ALIASES.get(metric, metric)].add(r['source'])
    return sorted(m for m, sources in seen.items() if len(sources) < 2)


def split_plans(rows, distinct=()):
    """Plan names used by one source only, when several sources have such names: maybe one plan under two names."""
    seen = defaultdict(set)
    shown = {}
    for r in rows:
        if r.get('type') != 'context':
            p = plan(r['scope'].get('plan'))
            if p not in UNKNOWN | ALL_PLANS | {'n/a'}:
                seen[p].add(r['source'])
                shown.setdefault(p, r['scope']['plan'])
    known = {plan(x) for pair in distinct for x in pair}
    lone = {p: next(iter(s)) for p, s in seen.items() if len(s) == 1 and p not in known}
    return sorted(shown[p] for p in lone) if len(set(lone.values())) > 1 else []


def todo(rows, unknown):
    """The confirmations that are all that stands between this pair and a verdict."""
    need = []
    for r in rows:
        if r['status'] != 'full' or unknown:
            return []
        if r.get('exact') is not True:
            if not r.get('unconfirmed'):
                return []
            need.append('context_checked')
        flag = 'polarity_checked' if r['unit'] == 'bool' else 'binding_checked'
        if not bounds(r)[2]:
            if not bounds(dict(r, **{flag: True}))[2]:
                return []
            need.append(flag)
    return sorted(set(need))


def calendar(a, b):
    """365 days is a year; 30 days and a month, or 180 days and half a year, only roughly agree. None: unrelated."""
    a, b = (dict(r, unit=WORDS.get(r['unit'], r['unit'])) for r in (a, b))
    if any(r.get('op', 'eq') != 'eq' for r in (a, b)):
        return False if {a['unit'], b['unit']} <= {'day', 'month', 'year'} else None
    if (
        {a['unit'], b['unit']} - {'day', 'month', 'year'}
        or 'day' not in (a['unit'], b['unit'])
        or 'unlimited' in (a['value'], b['value'])
        or any(r.get('op', 'eq') == 'range' for r in (a, b))
    ):
        return None
    days, other = (a, b) if a['unit'] == 'day' else (b, a)
    n, m = Decimal(str(days['value'])), Decimal(str(other['value']))
    if other['unit'] == 'year' and n == 365 * m:
        return True
    return False if n == 30 * m * (12 if other['unit'] == 'year' else 1) else None


BYTES = {'KB': 1, 'MB': 2, 'GB': 3, 'TB': 4}


def binary(a, b):
    """10 GB against 10,240 MB: one amount, counted by 1000 on one page and by 1024 on the other."""
    if (
        a['unit'] not in BYTES
        or b['unit'] not in BYTES
        or a['unit'] == b['unit']
        or 'unlimited' in (a['value'], b['value'])
    ):
        return False
    return Decimal(str(a['value'])) * 1024 ** BYTES[a['unit']] == Decimal(str(b['value'])) * 1024 ** BYTES[b['unit']]


def cross_plan(p):
    """Two claims about different named plans: nothing was compared."""
    return p['verdict'] == 'scope_differs' and p['different'] == ['plan']


RANK = (
    'conflict_candidate',
    'text_differs',
    'needs_context',
    'incomparable_units',
    'basis_review',
    'overlap',
    'consistent',
)


def groups(rows, pairs):
    """One entry per metric and scope, however many pages state it, so one wrong page counts once."""
    found = {}
    for p in pairs:
        if p['verdict'] == 'scope_differs':
            continue
        a, b = (rows[i] for i in p['refs'])
        scope = {}
        for k in sorted(set(a['scope']) | set(b['scope'])):
            x, y = (plan(r['scope'].get(k)) if k == 'plan' else key(r['scope'].get(k)) for r in (a, b))
            general = UNKNOWN | (ALL_PLANS if k == 'plan' else set())
            scope[k] = ('*' if y in ALL_PLANS else y) if x in general else x
            if scope[k] in UNKNOWN:
                scope.pop(k)
        found.setdefault((p['metric'], json.dumps(scope, sort_keys=True, ensure_ascii=False)), []).append(p)
    out = []
    for (metric, scope), ps in sorted(found.items()):
        verdict = min((p['verdict'] for p in ps), key=RANK.index)
        refs = sorted({i for p in ps for i in p['refs']})
        plans = sorted(
            {str(rows[i]['scope'].get('plan')) for i in refs},
            key=lambda x: (plan(x) in ALL_PLANS | UNKNOWN, x.isascii(), x),
        )
        said = sorted({(rows[i]['source'], str(rows[i].get('value')), str(rows[i].get('unit'))) for i in refs})
        # Claims that can stand side by side in one finding: a clash, plus whatever was comparable with it.
        known = {tuple(sorted(p['refs'])): p['verdict'] for p in ps}
        core = list(next((p['refs'] for p in ps if p['verdict'] in CLASH), ps[0]['refs']))
        for i in refs:
            if i not in core and all(
                rows[i]['source'] == rows[j]['source'] or known.get(tuple(sorted((i, j)))) in ('consistent', *CLASH)
                for j in core
            ):
                core.append(i)
        out.append(
            dict(
                id=fingerprint([metric, scope, said]),
                name=rows[refs[0]]['metric']
                + '/'
                + ('所有套餐' if plan(plans[0]) in ALL_PLANS | UNKNOWN | {'n/a'} else plans[0]),
                metric=metric,
                verdict=verdict,
                refs=refs,
                core=sorted(core),
                unknown=sorted({k for p in ps for k in p['unknown']}),
                todo=sorted({t for p in ps for t in p['todo']}),
            )
        )
    count = defaultdict(int)
    for g in out:
        count[g['name']] += 1
        if count[g['name']] > 1:
            g['name'] += f'#{count[g["name"]]}'
    return out


def lookalikes(rows, distinct=()):
    """Metrics that never met because each has its own name: same kind of value, different sources."""
    alone = set(unpaired(rows))
    apart = {frozenset(key(x) for x in pair) for pair in distinct}
    seen = {}
    for r in rows:
        if r.get('type') == 'context':
            continue
        metric = key(r['metric'])
        metric = ALIASES.get(metric, metric)
        if metric not in alone:
            continue
        unit, value, _ = bounds(automatic(r) if r.get('auto') is True else r)
        m = seen.setdefault(metric, dict(name=r['metric'], source=r['source'], unit=unit, values=set()))
        m['values'].add((plan(r['scope'].get('plan')), value))
    out = []
    for a, b in combinations(sorted(seen), 2):
        x, y = seen[a], seen[b]
        if x['source'] == y['source'] or x['unit'] != y['unit'] or frozenset((a, b)) in apart:
            continue
        likeness = SequenceMatcher(None, a, b).ratio()
        shared = len(x['values'] & y['values']) if x['unit'] not in ('bool', 'text') else 0
        if shared or likeness >= 0.5:
            out.append((-shared, -likeness, x['name'], y['name']))
    return [[a, b] for _, _, a, b in sorted(out)[:10]]


def audit(rows, same=False):
    """Compare claims from different sources, or with same=True find clashes inside one source."""
    by_metric = defaultdict(list)
    for i, r in enumerate(rows):
        if r.get('type') == 'context':
            continue
        metric = key(r['metric'])
        if metric in UNKNOWN or not isinstance(r['scope'], dict):
            raise ValueError('Missing metric/scope')
        if r.get('auto') is True:
            r = automatic(r)
        by_metric[ALIASES.get(metric, metric)].append((i, r, bounds(r)))
    out = []
    for metric, claims in sorted(by_metric.items()):
        for (i, a, (u, x, safe)), (j, b, (v, y, ok)) in combinations(claims, 2):
            if (
                (a['source'] == b['source']) != same
                or same
                and (a['block'], normalize(a['quote'])) == (b['block'], normalize(b['quote']))
            ):
                continue
            different, unknown, assumed = [], [], []
            for k in sorted(set(SCOPE) | set(a['scope']) | set(b['scope'])):
                left, right = ((plan if k == 'plan' else key)(r['scope'].get(k)) for r in (a, b))
                if k == 'plan' and (left in ALL_PLANS) != (right in ALL_PLANS) and not {left, right} & UNKNOWN:
                    continue  # A rule for every plan also binds the named one.
                if left in UNKNOWN and right in UNKNOWN:
                    assumed.append(k)  # Neither source mentions it, so it cannot tell them apart.
                elif left in UNKNOWN or right in UNKNOWN:
                    unknown.append(k)
                elif left != right:
                    different.append(k)
            bases = [key(r.get('basis')) for r in (a, b)]
            unclear = any(r['status'] != 'full' or r.get('exact') is not True for r in (a, b))
            if different:
                verdict = 'scope_differs'
            elif u != v and calendar(a, b) is not None and not (unknown or unclear or not safe or not ok):
                verdict = 'consistent' if calendar(a, b) and bases[0] == bases[1] else 'basis_review'
            elif u != v:
                verdict = 'incomparable_units'
            elif unknown or unclear or not safe or not ok:
                verdict = 'needs_context'
            elif bases[0] != bases[1]:
                verdict = 'basis_review' if not set(bases) & UNKNOWN else 'needs_context'
            elif u == 'basis' and set(bases) & UNKNOWN:
                verdict = 'needs_context'
            elif x == y:
                verdict = 'consistent'
            elif u == 'text':
                verdict = 'text_differs'
            elif binary(a, b):
                verdict = 'basis_review'
            elif before(x, y) or before(y, x):
                verdict = 'conflict_candidate'
            else:
                verdict = 'overlap'
            if same and verdict not in CLASH:
                continue
            # Slot stays stable when a value is corrected or pages reorder.
            slot = sorted(
                (r['source'], key(r.get('slot', '')), sorted((k, key(t)) for k, t in r['scope'].items()))
                for r in (a, b)
            )
            out.append(
                dict(
                    id=fingerprint([metric, slot]),
                    metric=metric,
                    pages=[a['page'], b['page']],
                    refs=[i, j],
                    verdict=verdict,
                    different=different,
                    unknown=unknown,
                    assumed=assumed,
                    todo=todo((a, b), unknown) if verdict == 'needs_context' else [],
                )
            )
    return out


if __name__ == '__main__':
    run(audit, unpaired, split_plans)
