"""Compare two versions of the documents and collect findings."""

import re
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path

import doc_context
import policy
from audit import FACTORS, WORDS, fingerprint
from contracts import contracts, policies, templates, unit_of
from documents import DOCS, NUMBER, UNIT_WORD, cells_of, clean, core, headings, paragraphs, pieces, read, visible
from facts import check, value_key, with_columns
from wording import (
    BASIS,
    CHANGE,
    DENY,
    LIMITS,
    PERIODS,
    PLAN_WORD,
    UPPER,
    alike,
    digits,
    find_all,
    plan_of,
    same_kind,
    tense,
    words_of,
)

NEW_LINE = 0.65  # how alike a new sentence must be before it is mentioned


def added(old, new):
    """Sentences with a number that this change wrote."""
    split = lambda t: [t] if t.startswith('|') else pieces(t)
    before = {core(digits(p)) for _, t in visible(old) for p in split(t)}
    before |= {core(p) for _, t in paragraphs(list(visible(old))) for p in split(t)}
    out = {}
    raw = list(visible(new))
    for n, t in paragraphs(raw) + raw:
        for p in split(t):
            p = digits(p)
            if (
                re.search(r'\d', p)
                and core(p) not in before
                and not any(core(p) in core(q) and m <= n <= m + 9 for m, q in out.values())
            ):
                out[n, core(p)] = (n, p)
    return sorted(out.values())


def newcomers(rule, result, name, fresh, heads=None):
    """New sentences that seem to be about the rule but give another number. A hint, not a verdict."""
    good = [h for h in result['evidence'] if h.get('value') and h['unit'] != 'enum']
    if result['state'] != 'match' or len(good) < (1 if rule.get('policy') else 2):
        return []
    value = Decimal(good[0]['value'])
    cited = {(h['file'], core(h.get('piece') or h['excerpt'])) for h in good}
    lines = {(h['file'], h['line']) for h in good}
    lost = any('gone' in h and h['file'] == name for h in result['evidence'])  # its own sentence is no longer found
    out = []
    plan_words = lambda t: (lambda u: set(re.findall(r'[\u3400-\u9fff]', u)) | {w for w in words_of(u) if w.isascii()})(
        UPPER.sub(' ', PLAN_WORD.sub(' ', t))
    )
    topic, plan_ = plan_words(rule['scope']), PLAN_WORD.search(rule['scope'])

    def scoped():
        for n, piece in fresh:
            if not piece.startswith('|') and len(doc_context.topics(piece)) > 1 and '，' in piece:
                for clause in doc_context.statements(piece, rule['scope']):
                    yield n, clause
            else:
                yield n, piece

    for n, piece in scoped():
        if (
            (name, core(piece)) in cited
            or re.search(r'\bfrom\b.{1,25}\bto\b|从.{1,15}到', piece)
            and not re.search(CHANGE, piece, re.I)
        ):
            continue
        top = None
        b = cells_of(piece)
        for s in rule['sources']:
            if s.get('values') is not None:
                continue
            for line in templates(s):
                a = cells_of(line)
                if bool(a) != bool(b):
                    continue
                if a:
                    if not words_of(a[1]) or words_of(a[1]) != words_of(b[1]):
                        continue
                    at = to = next(i for i, c in enumerate(a) if '{value}' in c)
                    names = (heads or {}).get(n, [])
                    if s.get('column') and names.count(clean(core(s['column'])).casefold()) == 1:
                        to = names.index(clean(core(s['column'])).casefold())
                    elif len(a) != len(b) or s.get('column') and names:
                        continue
                    if to >= len(b):
                        continue
                    found = [
                        (0.9, v, x, tense(b[to], i, j))
                        for v, x, _, i, j in same_kind(b[to], s, a[at], bool(s.get('column')))
                    ]
                else:
                    whole = alike(line, piece)
                    at = line.index('{value}')
                    found = []
                    for v, x, near, i, j in same_kind(piece, s, line):
                        score = (whole + near) / 2 if near >= 0 else whole
                        mine, theirs = plan_of(line, at, at + 7), plan_of(piece, i, j)
                        if mine and mine == theirs:
                            # "专业版备份保留 2 天" restates one clause of a longer sentence.
                            a_, b_ = (
                                re.split(r'[，,；;。]', t[:p])[-1] + ' ' + re.split(r'[，,；;。]', t[q:])[0]
                                for t, p, q in ((line, at, at + 7), (piece, i, j))
                            )
                            strip = lambda t: PLAN_WORD.sub(' ', t)
                            if len(words_of(strip(a_))) > 2:
                                score = max(score, 0.9 * alike(strip(a_), strip(b_)))
                        if (name, n) in lines and re.search(CHANGE, piece[:i], re.I):
                            score = max(score, 0.9)  # "...现已提升至 64 TB" right after the rule's sentence
                        if (
                            lost
                            and mine
                            and mine == theirs
                            and set(words_of(PLAN_WORD.sub(' ', line))) & set(words_of(PLAN_WORD.sub(' ', piece)))
                        ):
                            score = max(score, NEW_LINE)
                        if score >= NEW_LINE:
                            found.append((score, v, x, tense(piece, i, j)))
                if not b and len(topic) > 1 and plan_:
                    # The rule's own title names the subject and the plan.
                    for v, x, _, i, j in (
                        same_kind(piece, s, '{value} ' + str(s['unit'])) if unit_of(s) in FACTORS else ()
                    ):
                        if (
                            topic <= plan_words(piece)
                            and plan_of(piece, i, j) == (plan_[1] or plan_[2]).casefold()
                            or doc_context.explicit_match(rule['scope'], piece)
                            and not doc_context.NON_POLICY.search(piece)
                            and re.search(r'limit|quota|上限|只保存', piece, re.I)
                        ):
                            found.append((0.7, v, x, tense(piece, i, j)))
                found = [f for f in found if f[3] != 'past']
                if found and (top is None or max(found)[0] > top[0]):
                    other = [f for f in found if f[1] != value]
                    best = max(other or found)
                    top = (best[0], {best[1]}, best[2], best[3])
        if top and top[0] >= NEW_LINE and value not in top[1]:
            out.append(
                dict(
                    file=name,
                    line=n,
                    raw=top[2] + (f'（{top[3]}）' if top[3] else ''),
                    excerpt=piece,
                    score=round(top[0], 2),
                    expected=good[0]['raw'],
                )
            )
    return out


def context_changes(prev, cur, page, strict):
    """Review changed context, without treating it as a replacement fact."""
    if not cur or cur['state'] != 'match':
        return []
    prior = {h['file']: h for h in (prev or {}).get('evidence', []) if 'value' in h}
    results = []
    for hit in cur['evidence']:
        name = hit['file']
        if 'value' not in hit:
            continue
        for note in doc_context.changes(
            page(False, name) if name in prior else None, page(True, name), prior.get(name), hit, cur['scope']
        ):
            text = digits(core(note['text']))
            correction = equivalent = False
            if not note['removed'] and doc_context.assertion(text):
                for m in re.finditer(NUMBER, text):
                    unit = UNIT_WORD.match(text[m.end() :])
                    effective = re.search(r'(?:将于|自|从)\s*(20\d\d)\s*年', text[: m.start()])
                    if effective and int(effective[1]) > date.today().year:
                        continue
                    if not unit or tense(text, *m.span()):
                        continue
                    factor = FACTORS.get(WORDS.get(unit[1], unit[1]))
                    if factor and factor[0] == hit['unit']:
                        amount = Decimal(m[0].replace(',', '')) * factor[1]
                        if amount != value_key(hit):
                            correction = True
                            break
                        equivalent = True
            expired = not note['removed'] and bool(doc_context.expired(text))
            if (
                equivalent
                and not correction
                and not expired
                and not doc_context.LIMIT.search(text)
                and not any(find_all(text, group) for group in (BASIS, LIMITS, PERIODS))
                and not DENY.search(text)
                and len(re.findall(NUMBER, text)) == 1
            ):
                continue
            if not correction and not expired and not note['removed'] and not doc_context.LIMIT.search(text):
                if any(tense(text, *m.span()) == 'past' for m in re.finditer(NUMBER, text)):
                    continue
            if not (correction or expired) and note['lifecycle'] in ('persistent', 'observed'):
                continue
            note['fingerprint'] = fingerprint([cur['scope'], name, note['kind'], text])
            note['blocking'] = bool(strict or correction or expired)
            note['reason'] = (
                '附近存在不同数值的更正' if correction else '条款可能已失效' if expired else '适用范围可能变化'
            )
            results.append(note)
    return results


def context_label(note):
    action = dict(persistent='仍未解决', observed='当前发现', introduced='新增', removed='已移除')[note['lifecycle']]
    return f'{note["kind"]}{action}，{note["reason"]}（第 {note["reference"]} 行，{note["raw"]}）：{note["text"]}'


def follow(guard, cur):
    """The old rule cannot find its sentence, but the new rule reads the same page and the same value there: replaced, not lost."""
    if cur['state'] != 'match':
        return guard
    value = {h['file']: value_key(h) for h in cur['evidence'] if 'value' in h}
    agreed = {value_key(h) for h in guard['evidence'] if 'value' in h}
    for h in guard['evidence']:
        if 'gone' in h and h['file'] in value and agreed <= {value[h['file']]}:
            h['note'] = '已由新规则接替'
    if guard['state'] == 'review' and all('note' in h or 'value' in h for h in guard['evidence']):
        guard['state'] = 'match'
    return guard


def footnotes(h):
    return len(re.findall(r'(?<!\*)\*(?!\*)', re.sub(r'^\s*\*\s', '', h['excerpt']))) % 2, re.findall(
        r'[†‡¹²³]|\[\^', h['excerpt']
    )


def rewritten(prev, cur):
    """Registered sentences whose words changed in this version while the number stayed the same."""
    unit = re.compile(
        r'#(?:\s*(?:' + '|'.join(sorted(map(re.escape, {*FACTORS, *WORDS}), key=len, reverse=True)) + r')(?![A-Za-z]))?'
    )

    def words(h):
        t = digits(h.get('piece') or h['excerpt'])
        cells, number = cells_of(t), re.search(NUMBER, h['raw'])
        if cells:
            t = ' '.join(
                [cells[1]] + [c for c in cells[2:] if number and number[0] in c][:1]
            )  # this row's name and this value's cell
        return Counter(words_of(unit.sub(' ', re.sub(NUMBER, '#', core(t)))))

    out = []
    for a, b in zip(prev['evidence'], cur['evidence']):
        if 'value' not in a or 'value' not in b or a['unit'] == 'enum':
            continue
        if Decimal(a['value']) != Decimal(b['value']):
            continue
        old, new = (h.get('piece') or h['excerpt'] for h in (a, b))
        if b.get('heading') and not a.get('heading'):
            old, new = '表头：' + b['heading'][0], '表头：' + b['heading'][1]
        elif words(a) == words(b) and footnotes(a) == footnotes(b):
            continue
        elif words(a) == words(b):
            new = b['excerpt']
        out.append(dict(file=b['file'], line=b['line'], old=old, new=new, raw=b['raw']))
    return out


def compare(root, base=None):
    new = contracts(root)
    old = contracts(base) if base else {}
    table, old_table = policies(root), policies(base) if base else {}
    # The link to an approved value is judged on its own; it does not change what the rule reads.
    links, old_links = ({k: r.get('policy') for k, r in x.items()} for x in (new, old))
    new, old = ({k: {a: b for a, b in r.items() if a != 'policy'} for k, r in x.items()} for x in (new, old))
    out = []
    # "replaces" renames a rule; the old wording is still checked under the new name.
    pages = {}

    def page(candidate, name):
        key = candidate, name
        if key not in pages:
            pages[key] = doc_context.Page(visible(read(root if candidate else base, name)))
        return pages[key]

    claimed = set()
    for k, r in new.items():
        if r.get('replaces') in old and r['replaces'] not in new and k not in old:
            claimed.add(r['replaces'])
            old[k] = old[r['replaces']]
            old_links[k] = old_links[r['replaces']]
    for k in sorted(new.keys() | old.keys()):
        was = with_columns(base, old[k]) if k in old else None
        prev = check(base, was) if was else None
        cur = check(root, was if was and old[k] == new.get(k) else new[k]) if k in new else None
        if k in claimed:
            continue
        before = prev['state'] if prev else None
        after = cur['state'] if cur else None
        if cur is None:
            status = 'removed'
        elif prev and old[k] != new[k]:
            status = 'contract_changed'
        elif after in ('review', 'unmapped'):
            status = after
        elif after == 'conflict':
            status = 'introduced' if before == 'match' else ('persists' if before == 'conflict' else 'conflict')
        elif before == 'conflict':
            status = 'aligned'
        elif before == 'review':
            status = 'readable'
        elif prev and any('value' in a and 'value' not in b for a, b in zip(prev['evidence'], cur['evidence'])):
            status = 'reduced'
        elif prev and [value_key(x) for x in prev['evidence']] != [value_key(x) for x in cur['evidence']]:
            status = 'changed_together'
        else:
            status = 'match'
        # Contract edits cannot certify a fix; run both versions against candidate docs.
        guard = follow(check(root, was), cur) if status == 'contract_changed' else None
        lost = []
        if prev and cur:
            now = {h['file'] for h in cur['evidence'] if 'value' in h or 'error' in h and 'note' not in h}
            lost = [
                dict(file=h['file'], line=h.get('line'), raw=h.get('raw'))
                for h in prev['evidence']
                if 'value' in h and h['file'] not in now
            ]
            if cur['state'] == 'match' and status != 'contract_changed':
                lost = (
                    [h for h in lost if h['file'] not in {x['file'] for x in cur['evidence'] if 'value' in x}]
                    if len([x for x in cur['evidence'] if 'value' in x])
                    < len([x for x in prev['evidence'] if 'value' in x])
                    else []
                )
        strict = bool(new.get(k, {}).get('strict') or old.get(k, {}).get('strict'))
        context = context_changes(prev, cur, page, strict)
        prior_findings = context_changes(None, prev, lambda _, name: page(False, name), False) if prev else []
        active = {n['fingerprint'] for n in context if n['blocking']}
        closed = []
        for note in prior_findings:
            if note['fingerprint'] in active:
                continue
            verified = (
                cur
                and cur['state'] == 'match'
                and status != 'contract_changed'
                and any(h['file'] == note['file'] and 'value' in h for h in cur['evidence'])
            )
            closed.append(dict(note, lifecycle='cleared' if verified else 'unverified', blocking=False))
        if any(h['blocking'] for h in context) and (not guard or guard['state'] == 'match'):
            status = 'context_review'
        ruling = policy.judge(links.get(k), table, old_links.get(k), old_table, cur)
        if (
            ruling
            and ruling['blocking']
            and cur['state'] == 'match'
            and status != 'context_review'
            and (not guard or guard['state'] == 'match')
        ):
            status = 'policy'
        out.append(
            dict(
                id=k,
                policy=ruling,
                status=status,
                before=prev,
                current=cur,
                prior_rule_on_current=guard,
                lost=lost,
                context=context,
                history=closed,
                strict=strict,
                rewritten=rewritten(prev, cur) if prev and cur and old[k] == new[k] else [],
            )
        )
    return out


def hints(root, base, rows, rules, skipped=None):
    """Look at every sentence this change added, in the folders the rules cover. Hints never block."""
    tops = {Path(s['file']).parts[0] for r in rules.values() for s in r['sources']}
    columned = {
        k: with_columns(base if all((base / s['file']).is_file() for s in r['sources']) else root, r)
        for k, r in rules.items()
    }
    out = []
    for p in sorted(x for top in tops for x in ([root / top] if (root / top).is_file() else (root / top).rglob('*'))):
        name = p.relative_to(root).as_posix()
        if not p.is_file():
            continue
        why = ''
        if re.search(r'(?:^|/)(?:changelog|release-?notes|更新日志)(?:/|\.[a-z]+$)', name, re.I):
            why = '更新日志'
        elif p.suffix.lower() not in DOCS:
            if p.suffix.lower() in ('.rst', '.adoc', '.html', '.ipynb', '.docx', '.pdf'):
                why = '不支持的格式'
            else:
                continue
        if not why:
            try:
                new = read(root, name)
                old = read(base, name) if (base / name).is_file() else ''
            except ValueError as err:
                why = str(err)
        if why:
            if skipped is not None:
                skipped.append((name, why))
            continue
        if new == old:
            continue
        fresh = added(old, new)
        heads = headings(list(visible(new)))
        for row in rows:
            if fresh and row['current'] and row['id'] in rules:
                out += [
                    dict(h, rule=row['current']['scope'], id=row['id'])
                    for h in newcomers(columned[row['id']], row['current'], name, fresh, heads)
                ]
    return out


def failing(row):
    return (
        bool((row.get('policy') or {}).get('blocking'))
        or not row['current']
        or row.get('status') == 'context_review'
        or bool(row.get('strict') and row.get('lost'))
        or row['current']['state'] != 'match'
        or (row['prior_rule_on_current'] or {'state': 'match'})['state'] != 'match'
    )
