"""Compare two versions of the documents and collect findings."""

import os
import re
from collections import Counter
from decimal import Decimal
from pathlib import Path

import doc_context
import mentions
import nearby
import policy
from contracts import contracts, policies, settings, templates, unit_of
from documents import CODE, DOCS, NUMBER, UNIT_WORD, cells_of, clean, core, headings, paragraphs, pieces, read, visible
from facts import check, value_key, with_columns
from units import COUNTERS, CURRENCIES, FACTORS, WORDS, fingerprint, money, multiplier, scale_for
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
    effective_date,
    find_all,
    plan_of,
    same_kind,
    tense,
    today,
    words_of,
)

NEW_LINE = 0.65  # how alike a new sentence must be before it is mentioned


def added(old, new):
    """Sentences with a number that this change wrote."""
    split = lambda t: [t] if t.startswith('|') else pieces(t)
    before = {core(digits(p)) for _, t in visible(old) for p in split(t)}
    before |= {core(p) for _, t in paragraphs(list(visible(old))) for p in split(t)}
    out, near = {}, {}  # near: line number -> sentences found on it
    raw = list(visible(new))
    for n, t in paragraphs(raw) + raw:
        for p in split(t):
            p = digits(p)
            if (
                re.search(r'\d', p)
                and core(p) not in before
                and not any(core(p) in q for m in range(n - 9, n + 1) for q in near.get(m, ()))
            ):
                out[n, core(p)] = (n, p)
                near.setdefault(n, set()).add(core(p))
    return sorted(out.values())


def newcomers(rule, result, name, fresh, heads=None):
    """New sentences that seem to be about the rule but give another number. A hint, not a verdict."""
    good = [h for h in result['evidence'] if h.get('value') and h['unit'] != 'enum']
    kinds = {FACTORS[unit_of(s)][0] for s in rule['sources'] if s.get('values') is None and unit_of(s) in FACTORS}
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
        if kinds and not any(a[0] in kinds for a in mentions.amounts(piece)):
            continue  # no number with this rule's kind of unit
        if (
            (name, core(piece)) in cited
            or re.search(r'\bfrom\b.{1,25}\bto\b|从.{1,15}到', piece)
            and not re.search(CHANGE, piece, re.I)
        ):
            continue
        top = None
        b = cells_of(piece)
        for s in rule['sources']:
            if s.get('values') is not None or s.get('after') and s['file'] == name:
                continue  # with `after`, the same wording elsewhere on the page is about something else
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


def prose_lines(root, name):
    """Notes and headings explain a sentence in a document. Neighbouring lines of code do not."""
    return [] if Path(name).suffix.lower() in CODE else visible(read(root, name))


def context_amount(text, match, hit):
    """'equivalent', 'different', 'currency' or None when unrelated. Exchange rates are never applied."""
    after = text[match.end() :]
    amount = Decimal(match[0].replace(',', ''))
    cash = money(text, *match.span())
    if hit['unit'] in CURRENCIES.values():
        if not cash:
            return None
        if cash[0] != hit['unit']:
            return 'currency'
        amount *= cash[1]
    elif hit['unit'] in {base for base, _ in FACTORS.values()}:
        unit = UNIT_WORD.match(after)
        base, scale = scale_for(hit['unit'], WORDS.get(unit[1], unit[1]), amount) if unit else (None, 1)
        if base != hit['unit']:
            return None
        amount *= scale
    else:
        # A count is about the same thing only when the same word follows it.
        scale, word = multiplier(after)
        rest, own = after[len(word) :].lstrip(), hit.get('noun', '').lstrip()
        noun = words_of(own)[:1]
        # "5 万份" after "10 万份答卷": the counter alone, and nothing after it that names another thing.
        bare = rest[:1] in COUNTERS and rest[:1] == own[:1] and not re.match(r'[\w]', rest[1:])
        if cash or not bare and (not noun or noun[0] not in words_of(rest[:20])[:2]):
            return None
        amount *= scale
    return 'equivalent' if amount == value_key(hit) else 'different'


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
            correction = equivalent = currency = False
            future = None
            if not note['removed'] and doc_context.assertion(text):
                for m in re.finditer(NUMBER, text):
                    relation = context_amount(text, m, hit)
                    if not relation:
                        continue
                    prefix = text[: m.start()]
                    stamp = effective_date(prefix, text[m.end() :])
                    # Keep an announcement that names only the year, without inventing a month or day.
                    year = re.search(r'(?:将于|自|从)\s*(20\d{2})\s*年', prefix)
                    if not stamp and year and int(year[1]) > today().year:
                        future = year[1] + ' 年'
                        continue
                    if stamp and stamp > today():
                        future = stamp.isoformat()
                        continue
                    if tense(text, *m.span()):
                        continue
                    if relation != 'equivalent':
                        correction, currency = True, relation == 'currency'
                        break
                    equivalent = True
            expired = not note['removed'] and bool(doc_context.expired(text))
            others = {x[2] for x in mentions.amounts(text) if not re.match(r'(?:19|20)\d\d 年', x[3])}  # not a date
            if others and hit['unit'] not in others and not (correction or expired):
                continue  # seconds next to a rule about seats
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
            if not (correction or expired or future) and note['lifecycle'] in ('persistent', 'observed'):
                continue
            note['fingerprint'] = fingerprint([cur['scope'], name, note['kind'], text])
            note['blocking'] = bool(strict or correction or expired)
            note['reason'] = (
                '附近更正使用不同币种，需核对'
                if currency
                else '附近存在不同数值的更正'
                if correction
                else '条款可能已失效'
                if expired
                else f'计划于 {future} 生效，请确认'
                if future
                else '适用范围可能变化'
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


def fresh_approvals(root, base):
    """Confirmations written in this very change. An old one never covers a later change."""
    now = settings(root)['approvals']
    before = settings(base)['approvals'] if base else []
    return {x['rule']: x['reason'].strip() for x in now if x not in before}


def approvable(cur, prev, guard, ruling, unlinked, leftover=None):
    """A person may retire a rule, unlink it or accept new wording. Wrong or conflicting numbers stay blocked."""
    values = lambda x: {value_key(h) for h in x['evidence'] if 'value' in h}
    if cur is None:
        return leftover['state'] != 'conflict'  # a rule cannot be retired to hide a conflict
    if cur['state'] != 'match':
        return False
    if ruling and ruling['blocking'] and not unlinked:
        return False
    if guard and guard['state'] == 'conflict':
        return False
    if not prev:
        return False  # a new rule has nothing to confirm
    # Without an approved value to compare with, the numbers must be the ones from before.
    checked = values(cur) == values(prev) or bool(ruling and (ruling['rebound'] or not unlinked))
    return checked and bool(unlinked or guard and guard['state'] != 'match')


def compare(root, base=None):
    new = contracts(root)
    old = contracts(base) if base else {}
    table, old_table = policies(root), policies(base) if base else {}
    approvals = fresh_approvals(root, base) if base else {}
    # The link to an approved value is judged on its own; it does not change what the rule reads.
    links, old_links = ({k: r.get('policy') for k, r in x.items()} for x in (new, old))
    tried, was_tried = ({k for k, r in x.items() if r.get('trial')} for x in (new, old))
    new, old = (
        {k: {a: b for a, b in r.items() if a not in ('policy', 'trial')} for k, r in x.items()} for x in (new, old)
    )
    out = []
    # "replaces" renames a rule; the old wording is still checked under the new name.
    pages = {}

    def page(candidate, name):
        key = candidate, name
        if key not in pages:
            pages[key] = doc_context.Page(prose_lines(root if candidate else base, name))
        return pages[key]

    claimed = set()
    for k, r in new.items():
        if r.get('replaces') in old and r['replaces'] not in new and k not in old:
            claimed.add(r['replaces'])
            old[k] = old[r['replaces']]
            old_links[k] = old_links[r['replaces']]
            was_tried |= {k} if r['replaces'] in was_tried else set()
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
            if not note['blocking'] or note['fingerprint'] in active:
                continue
            verified = (
                cur
                and cur['state'] == 'match'
                and status != 'contract_changed'
                and any(h['file'] == note['file'] and 'value' in h for h in cur['evidence'])
            )
            closed.append(dict(note, lifecycle='cleared' if verified else 'unverified', blocking=False))
        ruling = policy.judge(links.get(k), table, old_links.get(k), old_table, cur)
        # Leaving an approved value, or moving to another one, is a decision and not a correction.
        unlinked = bool(ruling and ruling['confirmable'])
        leftover = check(root, was) if cur is None else None
        approved = approvals.get(k) if approvable(cur, prev, guard, ruling, unlinked, leftover) else None
        if approved and unlinked:
            ruling['blocking'] = False
        if any(h['blocking'] for h in context) and (approved or not guard or guard['state'] == 'match'):
            status = 'context_review'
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
                # A rule that already blocks cannot be put on trial by the change that breaks it.
                trial=(k in tried or k not in new) and (k in was_tried or k not in old),
                approved=approved,
                rewritten=rewritten(prev, cur) if prev and cur and old[k] == new[k] else [],
            )
        )
    return out


LONG_LINE = 20000  # characters; a sentence is never this long, but a data dump or an attack is
SKIP_DIRS = {'node_modules', 'vendor', 'dist', 'build', 'tests', 'test', 'reports', 'fixtures'}


def doc_files(root, rules, scan):
    """Pages to look through: every folder that holds a registered page, plus the patterns in `scan`."""
    tops = {
        Path(s['file']).parts[0] for r in rules.values() for s in r['sources'] if Path(s['file']).suffix.lower() in DOCS
    }
    found = set()
    for top in tops:
        if (root / top).is_file():
            found.add(root / top)
        for folder, folders, names in os.walk(root / top):
            folders[:] = [d for d in folders if not d.startswith('.') and d != 'node_modules']
            found.update(Path(folder, n) for n in names)
    found |= {x for pattern in scan for x in root.glob(pattern)}
    return sorted(x for x in found if x.is_file())


def outside(root, rules, scan):
    """Documentation that nobody asked to scan. Reported, so that silence is not mistaken for a pass."""
    covered, out = set(doc_files(root, rules, scan)), []
    for folder, folders, names in os.walk(root):
        folders[:] = sorted(d for d in folders if not d.startswith('.') and d not in SKIP_DIRS)
        out += [Path(folder, n) for n in sorted(names) if Path(n).suffix.lower() in DOCS]
    return [p.relative_to(root).as_posix() for p in out if p not in covered]


def expected_value(row, rule, table):
    """The amount every page should give: the approved value, or else what the registered pages agree on."""
    if rule.get('policy') in table:
        return table[rule['policy']]['value'], table[rule['policy']]['raw']
    good = [h for h in row['current']['evidence'] if 'value' in h and h.get('unit') != 'enum']
    if row['current']['state'] != 'match' or len(good) < 2:
        return None
    return Decimal(good[0]['value']), good[0]['raw']


def hints(root, base, rows, rules, skipped=None, unclear=None):
    """Look through every page for statements that give another number. Hints never block.

    Old statements are reported again on every run, until they are corrected or listed under `ignore`."""
    config, table = settings(root), policies(root)
    use = base if base and all((base / s['file']).is_file() for r in rules.values() for s in r['sources']) else root
    columned = {k: with_columns(use, r) for k, r in rules.items()}
    silenced = {}
    for x in config['ignore']:
        silenced.setdefault(x['file'], set()).add(core(x['text']))
    active = [r for r in rows if r['current'] and r['id'] in rules]
    words = mentions.Vocabulary(rules, config['plans'])
    registered = [h for r in active for h in r['current']['evidence']]
    owned = [
        (r['id'], h)
        for r in active
        if r['current']['state'] == 'match'
        for h in r['current']['evidence']
        if 'line' in h
    ]
    out = []
    for p in doc_files(root, rules, config['scan']):
        name = p.relative_to(root).as_posix()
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
                old = read(base, name) if base and (base / name).is_file() else ''
            except ValueError as err:
                why = str(err)
        if why:
            if skipped is not None:
                skipped.append((name, why))
            continue
        lines = list(visible(new))
        if long := [n for n, t in lines if len(t) > LONG_LINE]:
            lines = [(n, t) for n, t in lines if len(t) <= LONG_LINE]
            new = '\n'.join(t if len(t) <= LONG_LINE else '' for t in new.splitlines())
            if skipped is not None:
                skipped.append((name, f'第 {long[0]} 行过长'))
        quiet = {n for n, t in lines if core(t) in silenced.get(name, ())}
        everything = added('', new)
        fresh = added(old, new) if new != old else []
        first_seen = {n for n, _ in fresh}
        heads = headings(lines)
        page_claims = words.claims(lines)
        old_claims = page_claims if new == old else words.claims(list(visible(old))) if old else ()
        before = {(c['topic'], c['plan'], c['value'], c['excerpt']) for c in old_claims}
        written = {(n, core(t)) for n, t in nearby.sentences(lines)}
        said = {core(t) for _, t in nearby.sentences(list(visible(old)))} if old else set()
        written = {(n, x) for n, x in written if x not in said}
        explained = set()
        for row in active:
            rule = rules[row['id']]
            # Table rows already read by the rule, and sentences reported by the context check, are not news.
            told = {h['line'] for h in row['current']['evidence'] if h['file'] == name and 'line' in h}
            noted = {h['line'] for h in row.get('context', ()) if h['file'] == name}
            told |= noted
            # Next to a registered sentence that disappeared, every candidate matters.
            missing = any('gone' in h and h['file'] == name for h in row['current']['evidence'])
            gone = {n for n, _ in everything} if missing else set()
            found = {h['line']: h for h in newcomers(columned[row['id']], row['current'], name, everything, heads)}
            found = {n: h for n, h in found.items() if n in gone or not mentions.unrelated(h['excerpt'])}
            # "总容量 5 GB" under another plan looks alike, but that amount is already checked by that plan's rule.
            taken = {(h['line'], h.get('raw')) for i, h in owned if i != row['id'] and h['file'] == name}
            found = {n: h for n, h in found.items() if (n, h['raw']) not in taken}
            # A sentence that names one other plan is not about this one, however alike the wording is.
            mine = words.one(mentions.simplify(rule['scope']), 'plan')
            other = lambda h: mine and words.one(mentions.simplify(h['excerpt']), 'plan') not in (None, mine)
            found = {n: h for n, h in found.items() if n in gone or not other(h)}
            for h in found.values():
                h['lifecycle'] = 'observed' if not base else 'introduced' if h['line'] in first_seen else 'persistent'
            want = expected_value(row, rule, table)
            # The sentence lists several amounts, and the one for this rule is right.
            right = words.agreeing(rule, want[0], page_claims) if want else set()
            found = {n: h for n, h in found.items() if n in gone or (n, h['excerpt']) not in right}
            for c in words.differing(rule, want[0], page_claims) if want else ():
                if c['line'] in found or c['line'] in told:
                    continue
                known_before = (c['topic'], c['plan'], c['value'], c['excerpt']) in before
                found[c['line']] = dict(
                    file=name,
                    line=c['line'],
                    raw=c['raw'] + (f'（{c["when"]}）' if c['when'] else ''),
                    excerpt=c['excerpt'],
                    expected=want[1],
                    lifecycle='observed' if not base else 'persistent' if known_before else 'introduced',
                )
            for h in nearby.find(rule, row, name, lines, written if base else None, words, registered):
                if h['line'] in found or h['line'] in noted:
                    continue
                state = 'observed' if not base else 'introduced' if h.pop('new') else 'persistent'
                expected = want[1] if want else next(x['raw'] for x in row['current']['evidence'] if 'raw' in x)
                found[h['line']] = dict(h, file=name, expected=expected, lifecycle=state)
            out += [dict(found[n], rule=row['current']['scope'], id=row['id']) for n in sorted(found) if n not in quiet]
            explained |= told | set(found)
        if base and unclear is not None:
            unclear += [dict(x, file=name) for x in nearby.unread(lines, written, explained | quiet, words)]
    return out


def guarded_changes(root, base):
    """Files that decide what is checked. A change to them deserves a look even when every number agrees."""
    names = {'.github/workflows/speclens.yml', '.github/CODEOWNERS', 'CODEOWNERS'}
    names |= {'.github/workflows/ai-hint.yml'}
    for side in (root, base):
        names |= {
            p.relative_to(side).as_posix() for d in ('speclens', 'ai_hint') for p in (side / 'tools' / d).glob('*.py')
        }
    data = lambda p: p.read_bytes() if p.is_file() else None
    return sorted(n for n in names if data(root / n) != data(base / n))


def loosened(root, base):
    """Settings in this change that make the check see or stop less than before."""
    now, before = settings(root), settings(base)
    out = [
        f'ignore 新增：{x["file"]}：{x["text"]}（{x["reason"]}）' for x in now['ignore'] if x not in before['ignore']
    ]
    out += [f'scan 移除：{x}' for x in before['scan'] if x not in now['scan']]
    rules, old_rules = contracts(root), contracts(base)
    words, old_words = mentions.Vocabulary(rules, now['plans']), mentions.Vocabulary(old_rules, before['plans'])
    for k, rule in rules.items():
        old = old_rules.get(k) or old_rules.get(rule.get('replaces'))
        if old and old_words.subject(old) and words.subject(rule) != old_words.subject(old):
            out.append(f'规则 {k} 的标题或 terms 有改动，全文扫描的对象随之改变：{old["scope"]} → {rule["scope"]}')
    if now['variables'] != before['variables']:
        out.append('variables 有改动，文档中引用的数值来源随之改变')
    for plan, names in before['plans'].items():
        if gone := [x for x in names if x not in now['plans'].get(plan, [])]:
            out.append(f'plans 移除：{plan}（{"、".join(gone)}）')
    return out + lowered(now, before) + demoted(root, base)


def lowered(now, before):
    """The mode decides what stops a merge, so lowering it can switch off every rule at once."""
    rank = dict(strict=2, standard=1, trial=0)
    if rank[now['mode']] >= rank[before['mode']]:
        return []
    effect = '，合并后不再阻止任何错误' if now['mode'] == 'trial' else ''
    return [f'mode 由 {before["mode"]} 改为 {now["mode"]}{effect}']


def demoted(root, base):
    """Rules that stop blocking after this change. A rule that is new in this change never blocked anything."""
    rules, old_rules = contracts(root), contracts(base)
    out = []
    for k, rule in rules.items():
        old = old_rules.get(k) or old_rules.get(rule.get('replaces'))
        if rule.get('trial') and old and not old.get('trial'):
            out.append(f'规则 {k} 改为试用，合并后不再阻止合并：{rule["scope"]}')
    return out


SETTINGS = '检查设置'  # used in `approvals`; a rule id is ASCII, so the two never clash


def excuse(root, base):
    """The reason written in this change for altering the check. Its author wrote it, so it is not an approval by
    somebody else: only the branch rules of the repository can require that."""
    altered = loosened(root, base) or guarded_changes(root, base)
    return fresh_approvals(root, base).get(SETTINGS, '') if altered else ''


def unconfirmed(root, base, weaker, guarded):
    """Changes to the check itself that stop the merge until this change gives a reason.
    Always a lower mode or a rule put on trial; in strict mode everything that weakens or alters the check."""
    if fresh_approvals(root, base).get(SETTINGS):
        return []
    before = settings(base)
    if before['mode'] == 'strict':
        return [*weaker, *(f'检查程序或流程有改动：{x}' for x in guarded)]
    return lowered(settings(root), before) + demoted(root, base)


def stale_ignores(root):
    """Entries under `ignore` whose sentence is gone or was reworded; they no longer hide anything."""
    out = []
    for x in settings(root)['ignore']:
        try:
            seen = any(core(t) == core(x['text']) for _, t in visible(read(root, x['file'])))
        except ValueError:
            seen = False
        if not seen:
            out.append(x)
    return out


def failing(row):
    """This rule stops the merge."""
    return broken(row) and not row.get('trial')


def broken(row):
    """The documents do not agree with this rule. A rule on trial says so without stopping the merge."""
    return (
        bool((row.get('policy') or {}).get('blocking'))
        or not row['current']
        and not row.get('approved')
        or row.get('status') == 'context_review'
        or bool(row.get('strict') and row.get('lost') and not row.get('approved'))
        or bool(row['current'] and row['current']['state'] != 'match')
        or not row.get('approved')
        and (row['prior_rule_on_current'] or {'state': 'match'})['state'] != 'match'
    )
