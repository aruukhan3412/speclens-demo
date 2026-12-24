"""Read registered facts from the documents. Never guesses between several values."""

import difflib
import re
from collections import Counter
from decimal import Decimal
from pathlib import Path

import doc_context
from contracts import source_lines, templates, unit_of
from documents import (
    DOCS,
    NUMBER,
    UNIT_WORD,
    Unreadable,
    cells_of,
    clean,
    core,
    headings,
    page_lines,
    paragraphs,
    pieces,
    pin,
)
from units import COUNTERS, FACTORS, measure, money, multiplier
from wording import (
    PLAN_WORD,
    TERMS,
    alike,
    digits,
    marks_of,
    plan_of,
    row_key,
    row_likeness,
    same_basis,
    same_kind,
    shift,
    tense,
    words_of,
)


def bound_cell(raw, s, line):
    """Read a table cell by its row name and column heading, so moved columns are followed."""
    old, heads = cells_of(core(line)), headings(raw)
    at = next(i for i, c in enumerate(old) if '{value}' in c)
    want = clean(core(s['column'])).casefold()
    out = []
    for n, t in raw:
        new = cells_of(core(t)) if n in heads else None
        if new and len(new) > 1 and heads[n].count(want) > 1 and row_key(new[1]) == row_key(old[1]):
            raise ValueError(f'第 {n} 行对应多个同名列“{want}”，无法确定目标值')
        if (
            not new
            or len(new) < 3
            or heads[n].count(want) != 1
            or row_key(new[1]) != row_key(old[1])
            or not row_key(old[1])
        ):
            continue
        i = heads[n].index(want)
        out.append((n, t, clean(new[i]) if i < len(new) else '', clean(old[at])))
    return out


def with_columns(root, rule):
    """Fill in the heading above each table value, as it stands in this version of the documents."""
    out = []
    for s in rule['sources']:
        lines = templates(s)
        if 'column' not in s and s.get('values') is None and len(lines) == 1 and lines[0].startswith('|'):
            try:
                n = field(root, s)['line']
                head = headings(source_lines(root, s)).get(n)
                at = next(i for i, c in enumerate(cells_of(core(lines[0]))) if '{value}' in c)
                if head and at < len(head) and head[at] and head.count(head[at]) == 1:
                    s = dict(s, column=head[at])
            except (ValueError, OSError, KeyError):
                pass
        out.append(s)
    return dict(rule, sources=out)


def line_scale(s):
    """The rule's own sentence may multiply the number: "{value} 万次" counted in 次."""
    if measure(unit_of(s))[1] != 1 or unit_of(s) in FACTORS:
        return 1
    return multiplier(core(templates(s)[0]).split('{value}')[1])[0]


def as_written(line, raw, s):
    """The number with its unit, for people: "64 TB", "¥99", "10 万次". Not just "64"."""
    left, right = core(line).split('{value}')
    if cash := money(left + raw + right, len(left), len(left) + len(raw)):
        return cash[2]
    word = multiplier(right)[1]
    unit = UNIT_WORD.match(right[len(word) :]) or COUNTER.match(right[len(word) :])
    if unit:
        return raw + (word.rstrip() + unit[1] if word else ' ' + unit[1])
    return raw + (word.rstrip() or (' ' + s['unit'] if unit_of(s) in FACTORS else ''))


def field(root, s):
    values = s.get('values')
    if values is not None:
        if not isinstance(values, dict) or not values or any(not isinstance(x, str) or not x for x in values.values()):
            raise ValueError('Invalid enum')
        token = '|'.join(re.escape(v) for v in sorted(values, key=len, reverse=True))
    else:
        token = NUMBER

    def pattern(line):
        # {value} is compared; {_} stands for another number that this rule ignores.
        left, right = (re.escape(x).replace(re.escape('{_}'), NUMBER) for x in core(line).split('{value}'))
        return re.compile(left + '(' + token + ')' + right)

    patterns = [pattern(x) for x in templates(s)]
    raw_lines = source_lines(root, s)
    lines = [x for x in raw_lines if x[1]]
    found = []
    if s.get('column') and values is None and templates(s)[0].startswith('|'):
        cells = bound_cell(raw_lines, s, templates(s)[0])
        for n, t, new, old in cells:
            left, right = (re.escape(x).replace(re.escape('{_}'), NUMBER) for x in old.split('{value}'))
            if m := re.fullmatch(left + '(' + token + ')' + right, new):
                found.append((n, m[1], t, t))
        if not found and cells:
            raise ValueError('No line matches the rule')
        if len(found) != len(cells):
            rows = '、'.join(str(n) for n, *_ in cells)
            raise ValueError(f'同名行中的数值或单位无法统一解析（行 {rows}）')
    for group in () if found else (lines, paragraphs(raw_lines)):
        for n, t in group:
            for candidates in ([core(t)], pieces(t)):
                hits = [(n, m[1], t, c) for c in candidates for rx in patterns if (m := rx.fullmatch(c))]
                if hits:
                    found += hits
                    break
        if found:
            break
    if s.get('after'):
        found = found[:1]
    if not found:
        near = difflib.get_close_matches(core(templates(s)[0]), [t for _, t in lines], 1, 0.5)
        hint = next((f'. Closest is line {n}: {t}' for n, t in lines if near and t == near[0]), '')
        raise ValueError('No line matches the rule' + hint)
    if values is None and any(len(x[1]) > 20 for x in found):
        raise ValueError('Oversized number')
    distinct = {values[x[1]] if values is not None else Decimal(x[1].replace(',', '')) for x in found}
    if len(distinct) > 1:
        raise ValueError('同一文档存在多个不同数值：' + '、'.join(f'第 {n} 行为 {raw}' for n, raw, _, _ in found))
    n, raw, excerpt, piece = found[0]
    renamed = ''
    if s.get('column') and excerpt.startswith('|'):
        # Read by position: stop if the heading above now names another plan.
        head = headings(raw_lines).get(n)
        if not head:
            raise ValueError(f'表头缺失，无法确认该数值属于“{s["column"]}”')
        at = next((i for i, c in enumerate(cells_of(core(templates(s)[0]))) if '{value}' in c), 0)
        now = head[at] if head and at < len(head) else ''
        a, b = PLAN_WORD.search(s['column']), PLAN_WORD.search(now)
        renamed = now if s['column'].casefold() not in head else ''
        if renamed and doc_context.expired(renamed):
            raise ValueError(f'表头包含失效声明：{renamed}')
        if head and s['column'].casefold() not in head and a and b and a[0].casefold() != b[0].casefold():
            raise ValueError(f'表头已变更：原为“{s["column"]}”，现为“{now}”')
    if values is not None:
        unit, value = 'enum', values[raw]
    else:
        unit, scale = measure(unit_of(s))
        value = Decimal(raw.replace(',', '')) * scale * line_scale(s)
    if values is None:
        raw = as_written(templates(s)[0], raw, s)
    if unit != 'enum':
        value = format(value.normalize(), 'f')
    return dict(
        file=s['file'],
        line=pin(root, s['file'], n, raw),
        excerpt=excerpt,
        piece=piece,
        raw=raw,
        unit=unit,
        value=str(value),
        noun=core(templates(s)[0])
        .split('{value}')[1][:20]
        .removeprefix(multiplier(core(templates(s)[0]).split('{value}')[1])[1]),
        **(dict(heading=[s['column'], renamed]) if renamed else {}),
    )


COUNTER = re.compile(r'\s*(' + '|'.join(sorted(COUNTERS, key=len, reverse=True)) + ')')
NEAR = 0.7  # how much of the old sentence must remain before a missing number is questioned


STARTING = re.compile(r'默认|初始|新建|\b(?:default|initial(?:ly)?)\b', re.I)


def reworded(root, rule, s, taken):
    """Find a sentence that was rewritten or moved. Returns every number it may hold, never a guess about which."""
    if s.get('values') is not None:
        return None
    files = [s['file']]
    if not (root / s['file']).is_file():
        # The page was renamed: look through the pages next to the ones this rule knows.
        tops = {Path(x['file']).parts[0] for x in rule['sources']}
        files = (
            [
                p.relative_to(root).as_posix()
                for p in sorted((root / tops.pop()).rglob('*'))
                if p.suffix.lower() in DOCS and p.is_file() and not p.is_symlink()
            ]
            if len(tops) == 1
            else []
        )
    best, close_by = [], []
    for name in files:
        try:
            raw = source_lines(root, dict(s, file=name))
        except (Unreadable, ValueError):
            continue
        heads = headings(raw) if s.get('column') else {}
        seen = set()
        for n, t in [x for x in raw if x[1]] + paragraphs(raw):
            for piece in map(digits, [t] if t.startswith('|') else pieces(t)):
                if piece in seen or (name, n) in taken or '~~' in piece:
                    continue
                seen.add(piece)
                if not piece.startswith('|') and not any(
                    same_kind(piece, s, x) for x in templates(s) if not cells_of(x)
                ):
                    for x in templates(s):
                        if cells_of(x):
                            continue
                        a, b = Counter(words_of(x)), Counter(words_of(piece))
                        # Most of the old sentence is still here, but the number is not.
                        if sum(a.values()) > 3:
                            close_by.append(
                                (min(sum((a & b).values()) / sum(a.values()), alike(x, piece) + 0.15), name, n, piece)
                            )
                if not re.search(r'\d', piece):
                    continue
                for line in templates(s):
                    old, new = cells_of(line), cells_of(piece)
                    if bool(old) != bool(new):
                        continue
                    if old:
                        score = row_likeness(old, new, next(i for i, c in enumerate(old) if '{value}' in c))
                        if not score:
                            continue
                        at = next(i for i, c in enumerate(old) if '{value}' in c)
                        if len(files) > 1 and not s.get('column'):
                            continue  # another page: the same row name is not enough
                        if s.get('column'):
                            want = clean(core(s['column'])).casefold()
                            if heads.get(n, []).count(want) == 1:
                                at = heads[n].index(want)
                            elif len(files) > 1:
                                continue
                        at_old = next(i for i, c in enumerate(old) if '{value}' in c)
                        found = same_kind(new[at], s, old[at_old], bool(s.get('column'))) if at < len(new) else []
                        if not found and score == 0.9:
                            close_by.append((1, name, n, piece))  # the cell is there, its number is not
                        for v, shown, _, x, y in found:
                            best.append(
                                (
                                    score,
                                    name,
                                    n,
                                    piece,
                                    v,
                                    shown,
                                    tense(new[at], x, y),
                                    shift(
                                        old[1] + ' ' + old[at_old],
                                        new[1] + ' ' + new[at],
                                        x + len(new[1]) + 1,
                                        y + len(new[1]) + 1,
                                    ),
                                    False,
                                    x,
                                    same_basis(old[at_old], new[at], x, y),
                                )
                            )
                    else:
                        a, b = words_of(line), words_of(piece)
                        both = sum((Counter(a) & Counter(b)).values())
                        whole = max(2 * both / max(1, len(a) + len(b)), 0.9 * both / max(1, len(b)) if both > 2 else 0)
                        kept = {v for v, *_ in same_kind(line.replace('{value}', '').replace('{_}', ''), s, line)}
                        for v, shown, near, x, y in same_kind(piece, s, line):
                            at = line.index('{value}')
                            mine = plan_of(line, at, at + 7)
                            if near >= 0 and len(files) == 1 and mine and mine == plan_of(piece, x, y):
                                near += 0.2  # same plan, same page, same unit
                            best.append(
                                (
                                    (whole + near) / 2 if near >= 0 else whole,
                                    name,
                                    n,
                                    piece,
                                    v,
                                    shown,
                                    tense(piece, x, y),
                                    shift(line, piece, x, y),
                                    v in kept,
                                    x,
                                    same_basis(line, piece, x, y),
                                )
                            )
    floor = 0.5 if len(files) == 1 else 0.8
    best = sorted((b for b in best if b[0] >= floor), key=lambda x: -x[0])
    if not best:
        near = max(close_by, default=None)
        if near and near[0] >= NEAR:
            return dict(file=near[1], line=near[2], excerpt=near[3], error='存在相近语句，但其中没有可识别的数值')
        return None
    today = [b for b in best if not b[6]]
    if not today or best[0][0] > today[0][0] + 0.15:
        _, name, n, piece, _, shown, when = best[0][:7]
        return dict(
            file=name,
            line=n,
            excerpt=piece,
            error='仅找到' + ('历史' if when == 'past' else '尚未生效的') + f'数值 {shown}，缺少当前数值',
        )
    close = [b for b in today if b[0] > today[0][0] - 0.08]
    # Numbers the old sentence already gave next to {value} belong to something else.
    close = [b for b in close if not b[8]] or close
    _, name, n, piece = close[0][:4]
    if len({b[4] for b in close}) > 1:
        # "1 GB per project, 20 GB in total" for a rule that was per project
        kept = [b for b in close if b[10]]
        if len({b[4] for b in kept}) == 1:
            close = kept
    if len({b[4] for b in close}) > 1 and all(b[3] == piece for b in close):
        # "最大 60 TB，新建时默认 100 GB": the starting size is not the limit.
        limit = [b for b in close if not STARTING.search(re.split(r'[，,；;。]', piece[: b[9]])[-1])]
        if limit and not any(STARTING.search(x) for x in templates(s)):
            close = limit
    if len({b[4] for b in close}) > 1 and all(b[3] == piece for b in close):
        ordered = sorted(close, key=lambda b: b[9])
        for line in templates(s):
            part = cells_of(line)
            if part:
                part = next(c for c in part if '{value}' in c)
            k = in_order(part or line, s, ordered)
            if k is not None:
                close = [ordered[k]]
                break
    return dict(
        old=set().union(*(marks_of(x) for x in templates(s))),
        file=name,
        line=pin(root, name, n, close[0][5]),
        excerpt=piece,
        piece=piece,
        options={b[4]: b[5] for b in close},
        shifts={b[4]: b[7] for b in close if b[7]},
        note='表述已调整',
    )


def repeats(rule, hits, text):
    """The line only restates the value every registered page gives."""
    agreed = {Decimal(h['value']) for h in hits if 'value' in h and h['unit'] != 'enum'}
    s = next((s for s in rule['sources'] if s.get('values') is None), None)
    if len(agreed) != 1 or not s or unit_of(s) not in FACTORS:
        return False
    found = same_kind(text, s, '{value} ' + s['unit'])
    return (
        len(re.findall(NUMBER, text)) == len(found) > 0
        and {v for v, *_ in found} == agreed
        and not any(tense(text, x, y) or shift('最大 {value}', text, x, y) for *_, x, y in found)
    )


def strays(root, rule, hits):
    """Numeric lines that mention the watched keywords but no rule source covers."""
    known = {(h['file'], h.get('line')) for h in hits}
    ignored = {core(x) for x in rule.get('ignore', [])}
    out = []
    for name in sorted(
        {p.relative_to(root).as_posix() for g in rule.get('scan', []) for p in root.glob(g) if p.is_file()}
    ):
        try:
            lines = page_lines(root, name)
        except ValueError as err:
            out.append(dict(file=name, error='Cannot scan: ' + str(err)))
            continue
        for n, t in lines:
            low = t.casefold()
            if any(core(t) in core(h.get('excerpt', '')) for h in hits if h['file'] == name and t):
                continue
            if (
                (name, n) not in known
                and core(t) not in ignored
                and re.search(r'\d', t)
                and any(all(w.casefold() in low for w in group) for group in rule['watch'])
                and not repeats(rule, hits, digits(t))
            ):
                out.append(dict(file=name, line=n, excerpt=t, error='Unmapped line about this rule'))
    return out


def in_order(line, s, options):
    """Several numbers, as many as the rule's own line has: the compared one keeps its place in the order."""
    marks = re.findall(r'\{(?:value|_)\}', line)
    filled = re.sub(r'\{(value|_)\}', lambda m, i=iter(range(len(marks))): str(9000 + next(i)), line)
    at = marks.index('{value}')
    same = [
        re.search(r'900\d', x[1])[0]
        for x in same_kind(filled.replace(str(9000 + at), '{value}', 1).replace('{value}', str(9000 + at)), s, line)
        if re.search(r'900\d', x[1])
    ]
    return same.index(str(9000 + at)) if str(9000 + at) in same and len(same) == len(options) > 1 else None


def settle(hits):
    """Read each document on its own. Several possible numbers are a question for a person, never a guess."""
    for h in hits:
        if 'options' not in h:
            continue
        options, shifts = h.pop('options'), h.pop('shifts')
        if len(options) > 1:
            h['error'] = '表述已调整，存在多个数值，无法确定对应项：' + '、'.join(options.values())
        else:
            ((value, raw),) = options.items()
            if value in shifts:
                h['shift'], h['kept'], h['adds'] = shifts[value], (value, raw), marks_of(h['piece']) - h['old']
            if value in shifts:
                h['error'] = f'表述含义可能改变：{shifts[value]}（{raw}）'
            else:
                h.update(value=str(value), raw=raw)
        h.pop('old', None)


def check(root, rule):
    hits = []
    for source in rule['sources']:
        try:
            hits.append(field(root, source))
        except Unreadable:
            raise
        except (ValueError, OSError, KeyError) as err:
            hits.append(dict(file=source['file'], error=str(err)))
    if any('error' in h for h in hits):
        taken = {(h['file'], h['line']) for h in hits if 'line' in h}
        for i, (s, h) in enumerate(zip(rule['sources'], hits)):
            if h.get('error', '').startswith(('No line', 'Missing')):
                if new := reworded(root, rule, s, taken):
                    hits[i] = dict(new, unit=measure(unit_of(s))[0])
                else:
                    h['gone'] = '文档不存在' if h['error'].startswith('Missing') else '未找到对应语句'
        settle(hits)
        moved = [h for h in hits if 'shift' in h]
        rest = [(s, h) for s, h in zip(rule['sources'], hits) if 'shift' not in h and 'gone' not in h]
        fresh = set.intersection(*(h['adds'] for h in moved)) if moved else set()
        if (
            fresh
            and all(x.startswith(TERMS) for h in moved for x in h['shift'].split('；'))
            and len({h['shift'] for h in moved}) == 1
            and all(
                'value' in h
                and Decimal(h['value']) == moved[0]['kept'][0]
                and fresh <= (marks_of(h.get('piece') or h['excerpt']))
                for _, h in rest
            )
            and len({h['kept'][0] for h in moved}) == 1
            and len(moved) + len(rest) > 1
        ):
            for h in moved:
                h.pop('error')
                h.update(
                    value=format(h['kept'][0].normalize(), 'f'), raw=h['kept'][1], note='含义已同步变化：' + h['shift']
                )
        for h in hits:
            h.pop('kept', None)
            h.pop('adds', None)
    good = [h for h in hits if 'value' in h]
    if (
        not rule.get('strict')
        and len(good) > 1
        and len({h['unit'] for h in good}) == 1
        and all(h.get('unit') != 'enum' for h in good)
    ):
        # Two or more documents still say it. A sentence that is simply gone is worth a note, not a stop.
        for h in hits:
            if 'gone' in h:
                h['note'] = h['gone']
    for h in hits:
        if 'error' in h and 'gone' not in h:
            h.pop('note', None)
    if any('error' in h and 'note' not in h for h in hits) or len({h['unit'] for h in good}) > 1:
        state = 'review'
    else:
        values = [h['value'] if h['unit'] == 'enum' else Decimal(h['value']) for h in good]
        state = 'match' if len(set(values)) == 1 else 'conflict'
    if rule.get('watch'):
        extra = strays(root, rule, hits)
        if extra and state == 'match':
            state = 'unmapped'
        hits += extra
    return dict(state=state, scope=rule['scope'], evidence=hits)


def value_key(hit):
    if 'value' not in hit or hit.get('unit') == 'enum':
        return hit.get('value')
    return Decimal(hit['value'])
