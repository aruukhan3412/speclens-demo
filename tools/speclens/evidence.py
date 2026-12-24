"""Verify short excerpts against retrieved blocks. Never execute content or fetch URLs."""

import json
import re
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


def canonical(url):
    # Attached or pasted material has no public address: name it doc:<file>#<part>.
    if url.startswith('doc:'):
        name = normalize(url[4:])
        if not name or any(ord(c) < 32 or c in '\\<>"' for c in name):
            raise ValueError('Unsafe document name')
        return 'doc:' + name
    if any(ord(c) < 33 or c == chr(92) for c in url):
        raise ValueError('Unsafe URL')
    u = urlsplit(url)
    if u.scheme not in ('https', 'http') or not u.hostname or u.username or u.password:
        raise ValueError('Expected public source URL')
    query = urlencode(
        [
            (k, v)
            for k, v in parse_qsl(u.query, keep_blank_values=True)
            if not k.lower().startswith('utm_') and k.lower() not in ('gclid', 'fbclid')
        ]
    )
    return urlunsplit((u.scheme, u.netloc.lower(), u.path or '/', query, ''))


def normalize(text):
    return re.sub(r'\s+', ' ', text).strip()


def renamer(terms):
    """terms maps one standard name to its other spellings, e.g. {"免费版": ["Free", "免费"]}."""
    names = {}
    for standard, others in terms.items():
        for x in [standard, *others]:
            if names.setdefault(normalize(x).casefold(), standard) != standard:
                raise ValueError('Term has two standard names: ' + x)
    return lambda x: names.get(normalize(x).casefold(), x) if isinstance(x, str) else x


def attached(page):
    """The lines of the attached file, so quotes are checked against it and not against a copy."""
    path = Path(page['file'])
    if path.stat().st_size > 2000000:
        raise ValueError('Attached file is too large')
    raw = path.read_bytes()
    if raw[:4] in (b'%PDF', b'PK\x03\x04'):
        raise ValueError('Extract PDF, Word or Excel files to a text file first: ' + path.name)
    for code in ('utf-16',) if raw[:2] in (b'\xff\xfe', b'\xfe\xff') else ('utf-8-sig', 'gb18030'):
        try:
            return raw.decode(code).splitlines()
        except UnicodeDecodeError:
            pass
    raise ValueError('Attached file is not readable text: ' + path.name)


# Digits that are not a claim: dates, versions, names such as UTF-8, links, list and heading numbers.
NOT_A_CLAIM = re.compile(
    r"""https?://\S+|\d{4}\s*年(?:\s*\d{1,2}\s*月)?(?:\s*\d{1,2}\s*日)?|\d{1,2}\s*月\s*\d{1,2}\s*日|\d{4}[-/.]\d{1,2}[-/.]\d{1,2}
    |\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|(?-i:May)|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?\s+\d{1,2}(?:,?\s*\d{4})?\b
    |(?<![a-z0-9])[a-z]+-?\d[\w.]*|第\s*\d+(?!\d|\s*[天日周月年])|(?<![\d.])v?\d+(?:\.\d+){2,}
    |(?:指标|方案|步骤|示例|案例|附录|图|表)\s*\d+(?!\d|\.\d|\s*(?:天|周|月|年|次|个|项|条|张|份|种|小时|分钟|秒|%|[KMGT]i?B))|^[\s\#>*-]*\d+[.)、]\s""",
    re.I | re.X,
)
A_NUMBER = re.compile(r'(?<![\d.,])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?!\d)')


CN_DIGITS = dict(zip('零一二三四五六七八九', range(10))) | {'两': 2}
CN_WORD = re.compile(
    r'(?<![第每零一二两三四五六七八九十百千万])([零一二两三四五六七八九十百]+)\s*(个月|个工作日|个小时|个项目|个成员|个用户|个席位|个域名|个设备|个工作区|个账号|个账户|个文件|个|天|周|年|小时|分钟|秒|次|人|名|席)'
)
EN_DIGITS = {
    w: n
    for n, w in enumerate(
        'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split()
    )
}
EN_DIGITS |= {w: n * 10 for n, w in enumerate('twenty thirty forty fifty sixty seventy eighty ninety'.split(), 2)}
EN_WORD = re.compile(
    r'\b((?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)-(?:one|two|three|four|five|six|seven|eight|nine)|'
    + '|'.join(EN_DIGITS)
    + r')(?=[\s-]+(?:[a-z]+\s+)?(?:day|hour|minute|second|week|month|year|user|member|seat|project|time|device|workspace|domain|file|build|request|environment)s?\b)',
    re.I,
)


def cn_value(word):
    n = digit = 0
    for c in word:
        if c in '十百':
            n, digit = n + (digit or 1) * (10 if c == '十' else 100), 0
        else:
            digit = CN_DIGITS[c]
    return n + digit


def number_words(text):
    """Counts written as words, such as 三天 or five projects: (start, end, value)."""
    out = []
    for m in CN_WORD.finditer(text):
        n = cn_value(m[1])
        if n == 1 and m[2] in ('个', '次', '人', '名'):
            continue
        out.append((m.start(1), m.end(1), Decimal(n)))
    out += [
        (m.start(), m.end(), Decimal('0.5'))
        for m in re.finditer(r'(?<![一二两三四五六七八九十月年时大多过])半(?=\s*(?:年|个月|小时|天))', text)
    ]
    for m in EN_WORD.finditer(text):
        out.append((m.start(1), m.end(1), Decimal(sum(EN_DIGITS[w] for w in m[1].lower().split('-')))))
    return sorted(out)


UPDATED = re.compile(r'(?:更新日期|发布日期|last updated|updated)\b|^\s*(?:网址|标题|url|title)\s*[:：]', re.I)


def line_numbers(line):
    """Every number a line states, without dates, versions and names."""
    if UPDATED.match(line):
        return []
    masked = NOT_A_CLAIM.sub(lambda m: ' ' * len(m[0]), line)
    return sorted(
        [(m.start(), m.end(), Decimal(m[0].replace(',', ''))) for m in A_NUMBER.finditer(masked)] + number_words(line)
    )


MONTHS = {m: n for n, m in enumerate('jan feb mar apr may jun jul aug sep oct nov dec'.split(), 1)}
EN_MONTH = '(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|(?-i:May)|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\\.?'
DATES = [
    (
        re.compile(r'(?<!\d)(\d{4})\s*(?:年|[-/.])\s*(\d{1,2})(?:\s*(?:月|[-/.])\s*(\d{1,2})(?!\d)\s*日?|\s*月)'),
        lambda m: (m[1], m[2], m[3]),
    ),
    (
        re.compile(r'\b' + EN_MONTH + r'\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b', re.I),
        lambda m: (m[3], MONTHS[m[1][:3].lower()], m[2]),
    ),
    (
        re.compile(r'\b(\d{1,2})(?:st|nd|rd|th)?\s+' + EN_MONTH + r',?\s+(\d{4})\b', re.I),
        lambda m: (m[3], MONTHS[m[2][:3].lower()], m[1]),
    ),
    (re.compile(r'\b' + EN_MONTH + r'\s+(\d{4})\b', re.I), lambda m: (m[2], MONTHS[m[1][:3].lower()], None)),
]


def dates(text):
    """Calendar dates with a year, as (start, end, 'YYYY-MM-DD' or 'YYYY-MM')."""
    out = []
    for pattern, parts in DATES:
        for m in pattern.finditer(text):
            y, mo, d = parts(m)
            try:
                date(int(y), int(mo), int(d or 1))
            except ValueError:
                continue
            if not any(a < m.end() and m.start() < b for a, b, _ in out):
                out.append((m.start(), m.end(), f'{int(y):04}-{int(mo):02}' + (f'-{int(d):02}' if d else '')))
    return sorted(out)


UNLIMITED = re.compile(
    r'不限(?!于)|无限制?|没有(?:数量|次数|大小|时间)?(?:的)?(?:上限|限制)|\bunlimited\b|\bno\s+(?:\w+\s+)?limits?\b',
    re.I,
)
# "cannot exceed 5" only states the 5, and "support team" only names a team.
STATED = re.compile(
    r"""不支持|不可(?!超过|避免)|无法|不能(?!超过)|不允许|不包含|不包括|不含|不提供|不计入|不会|不得(?!超过)|禁止|暂未|尚未|无需|不需要|(?:仅限|只能|只有)(?!.{0,12}\d)|不限(?!于)|无限
    |(?<!技术)(?<!客服)(?<!客户)(?<!邮件)支持(?!团队|人员|中心|工单|\s*\d)
    |\b(?:cannot|can't|can\ not)\b(?!\s+exceed)|\bnot\s+(?:be\s+)?(?:available|supported|included|allowed|possible|required|count|affected)|\bunavailable\b|\bno\s+longer\b|\bnever\b|\bdo(?:es)?\s+not\b|\b(?:doesn|don|isn|aren|won)'t\b
    |默认|(?<!统)计入|累积|结转|仍会|存放[在于地]|\bstored\s+in\b|\bcounts?\s+(?:toward|against)|没有(?:数量|次数|大小|时间)?(?:的)?(?:上限|限制)|(?:只在|仅在).{1,12}(?:提供|可用|支持)|\bby\s+default\b|\bdefaults?\s+to\b|\bunlimited\b|\bno\s+limit\b|\bonly\b(?!.{0,20}\d)|\bsupports?\b(?!\s+(?:team|ticket|center|centre|request|engineer|portal|plan))|\bsupported\b|\bis\s+(?:required|included)\b|\bare\s+(?:required|included)\b""",
    re.I | re.X,
)
SENTENCE = re.compile(r'[^。！？!?；;]+?(?:[。！？!?；;]+|(?<!^\d)(?<!^\d\d)\.(?=\s|$)|$)')


def sentences(line):
    return [
        (m.start() + len(m[0]) - len(m[0].lstrip()), m.end() - (len(m[0]) - len(m[0].rstrip())))
        for m in SENTENCE.finditer(line)
        if m[0].strip()
    ]


def table_cells(line):
    """Cells of a Markdown table row as (start, end), or None."""
    if not line.startswith('|') or not line.endswith('|') or len(line) < 3:
        return None
    bars = [m.start() for m in re.finditer(r'(?<!\\)\|', line)]
    return [(a + 1, b) for a, b in zip(bars, bars[1:])]


def line_statements(line, header=False):
    """What a line says besides numbers: permissions, dates, and table cells holding words. (start, end, kind)"""
    if UPDATED.match(line) or line.startswith('#'):
        return []
    cells = table_cells(line)
    if cells is not None:
        if header or re.fullmatch(r'[\s|:-]+', line):
            return []
        out = []
        for a, b in cells[1:]:
            text = line[a:b].strip()
            if text and not line_numbers(text):
                out.append((a, b, 'date' if dates(text) else 'cell'))
        return out
    out = []
    for a, b in sentences(line):
        if STATED.search(line[a:b]):
            out.append((a, b, 'state'))
        elif dates(line[a:b]):
            out.append((a, b, 'date'))
    return out


def header_lines(lines):
    """Positions of table header rows: the row right above a |---| rule."""
    return {
        i
        for i, x in enumerate(lines[:-1])
        if x.startswith('|') and re.fullmatch(r'\|(?:\s*:?-+:?\s*\|)+', lines[i + 1])
    }


def unread(data):
    """Which numbers in the sources no claim accounts for.

    An attached file is counted in full. A web page is counted over the blocks that were copied from it.
    A quote alone does not count: the claim has to state that number, or be marked type=context."""
    sources = {}
    for page in data['pages']:
        if page['status'] == 'blocked':
            continue
        if page.get('file'):
            sources.setdefault(page['file'], (Path(page['file']).name, list(enumerate(attached(page), 1)), []))[
                2
            ].append(page['id'])
        else:
            lines = [
                (k, line)
                for k, v in (page['blocks'].items() if isinstance(page['blocks'], dict) else enumerate(page['blocks']))
                for line in v.splitlines()
            ]
            sources[page['id']] = (page.get('label', page['id']), lines, [page['id']])
    pages = {p['id']: p for p in data['pages']}
    total = background = said = 0
    left, unsaid = [], []

    def note(out, label, where, line, x):
        if out and out[-1]['source'] == label and out[-1]['line'] == where and out[-1]['text'] == line:
            out[-1]['numbers'].append(x)
        else:
            out.append(dict(source=label, line=where, text=line, numbers=[x]))

    for label, lines, ids in sources.values():
        text, spots, claims = '', [], []
        clean = [normalize(line) for _, line in lines]
        heads = header_lines(clean)
        for i, (where, _) in enumerate(lines):
            line = clean[i]
            if not line:
                continue
            start = len(text)
            spots += [[start + a, v, where, line, None] for a, _, v in line_numbers(line)]
            claims += [
                [start + a, start + b, where, line, None, table_cells(line) is not None]
                for a, b, _ in line_statements(line, i in heads)
            ]
            text += line + ' '
        for row in data['items']:
            if row['page'] not in ids:
                continue
            block = normalize(pages[row['page']]['blocks'][row['block']])
            quote = normalize(row['quote'])
            for found in re.finditer(re.escape(block), text) if block else ():
                start = found.start() + block.find(quote)
                inside = [s for s in spots if start <= s[0] < start + len(quote)]
                near = [c for c in claims if c[0] < start + len(quote) and start < c[1]]
                if row.get('type') == 'context':
                    for s in inside + near:
                        s[4] = s[4] or 'context'
                    continue
                if row.get('unit') in ('bool', 'text', 'date') or row.get('value') == 'unlimited':
                    # Wording that holds a number answers for that number too.
                    if row.get('unit') == 'text':
                        for _, _, v in line_numbers(normalize(str(row['value']))):
                            hit = next((s for s in inside if s[1] == v and s[4] != 'claim'), None)
                            if hit:
                                hit[4] = 'claim'
                    # A table row states one thing per cell; a sentence is covered by one claim on it.
                    for c in near:
                        if c[4] != 'claim':
                            c[4] = 'claim'
                            if c[5]:
                                break
                    continue
                stated = [Decimal(str(row[k])) for k in ('value', 'upper') if type(row.get(k)) in (int, float, str)]
                if row.get('auto') is True:
                    stated = [s[1] for s in inside[:1]]
                for v in stated:
                    same = [s for s in inside if s[1] == v]
                    if same:
                        next((s for s in same if s[4] != 'claim'), same[0])[4] = 'claim'
        total += len(spots)
        said += len(claims)
        background += sum(s[4] == 'context' for s in spots)
        for _, v, where, line, state in spots:
            if not state:
                note(left, label, where, line, str(v))
        for a, b, where, line, state, _ in claims:
            if not state:
                note(unsaid, label, where, line, normalize(text[a:b]))
    return dict(
        total=total,
        background=background,
        missing=sum(len(x['numbers']) for x in left),
        left=left,
        statements=said,
        unsaid=sum(len(x['numbers']) for x in unsaid),
        unsaid_left=unsaid,
    )


def checked(data):
    rename = renamer(data.get('terms', {}))
    pages = {}
    for page in data['pages']:
        key = page['id']
        if not isinstance(key, str) or not key or key in pages or page['status'] not in ('full', 'partial', 'blocked'):
            raise ValueError('Bad page ID or status')
        page['key'] = canonical(page['url'])
        pages[key] = page
    items = []
    seen = set()
    for row in data['items']:
        page = pages[row['page']]
        if page['status'] == 'blocked':
            raise ValueError('No evidence in blocked page')
        try:
            page['blocks'][row['block']]
        except (IndexError, KeyError, TypeError):
            raise ValueError(f'{page["id"]} has no paragraph {row["block"]!r}') from None
        block = normalize(page['blocks'][row['block']])
        if page.get('file') and block not in normalize('\n'.join(attached(page))):
            raise ValueError('Block is not in the attached file: ' + str(row['block']))
        quote = normalize(row['quote'])
        if not quote or quote not in block:
            raise ValueError('Unverified quote in ' + page['id'])
        if row.get('type') != 'context':
            row = dict(
                row,
                scope={k: rename(v) for k, v in row['scope'].items()},
                **{k: rename(row[k]) for k in ('metric', 'basis', 'unit', 'means') if k in row},
            )
            # A snippet must not trim digits, a negation or a qualifier out of the source.
            if quote != block and row.get('context_checked') is not True:
                row = dict(row, exact=False, unconfirmed=row.get('exact') is True)
            if (
                (quote[0].isdigit() and re.search(r'(?<=\d)' + re.escape(quote), block))
                or (quote[-1].isdigit() and re.search(re.escape(quote) + r'(?=\d)', block))
            ) and block.count(quote) == 1:
                raise ValueError('Truncated number')
        signature = json.dumps(row, sort_keys=True)
        if signature in seen:
            raise ValueError('Duplicate evidence row')
        seen.add(signature)
        items.append(dict(row, source=page['key'], offset=block.index(quote), status=page['status']))
    return items


def run(analyze, unpaired=None, split_plans=None):
    try:
        raw = Path(sys.argv[1]).read_bytes() if len(sys.argv) > 1 else sys.stdin.buffer.read()
        data = json.loads(raw.decode('utf-8-sig'))
        items = checked(data)
        result = {
            'coverage': {p['id']: p['status'] for p in data['pages']},
            'evidence': items,
            'analysis': analyze(items),
        }
        if unpaired:
            result['unpaired'] = unpaired(items)
        if split_plans:
            result['plans_to_check'] = split_plans(items)
        result['same_source'] = analyze(items, same=True)
        result['unread'] = unread(data)
        sys.stdout.reconfigure(encoding='utf8')
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    except (KeyError, TypeError, ValueError, AttributeError, OSError, ArithmeticError) as exc:
        sys.exit('Invalid evidence packet: ' + str(exc))
