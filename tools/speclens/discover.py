"""Look through existing documentation before any rule exists.

python tools/speclens/discover.py [--root PROJECT] [--scan 'docs/**/*.mdx' ...]

It groups every amount that names a measure and a plan. Pages that agree become proposed rules.
Pages that disagree are listed for a person to judge: the program does not know which one is right,
or whether both describe the same thing. It never changes speclens.json."""

import argparse
import json
import os
import re
import sys
from decimal import Decimal
from pathlib import Path

import docs_ci as ci
import mentions
from documents import CODE, DOCS, NUMBER, UNIT_WORD, cells_of, core, page_lines
from review import LONG_LINE, SKIP_DIRS
from units import FACTORS, WORDS, fingerprint

TOPIC_NAMES = dict(storage='存储', traffic='流量', backup='备份保留', price='价格')
PLAN_NAMES = dict(
    free='免费版 / Free',
    pro='专业版 / Pro',
    team='团队版 / Team',
    enterprise='企业版 / Enterprise',
    basic='基础版 / Basic',
    standard='标准版 / Standard',
    premium='高级版 / Premium',
    business='商业版 / Business',
    personal='个人版 / Personal',
)


def files(root, patterns):
    if patterns:
        return sorted({p for x in patterns for p in root.glob(x) if p.is_file() and p.suffix.lower() in DOCS})
    out = []
    for folder, folders, names in os.walk(root):
        folders[:] = sorted(d for d in folders if not d.startswith('.') and d not in SKIP_DIRS)
        out += [Path(folder, n) for n in sorted(names) if Path(n).suffix.lower() in DOCS]
    return [p for p in out if not re.search(r'changelog|release-?notes|更新日志', p.as_posix(), re.I)]


def settings(root):
    """Existing plans and rules, when the project already has some."""
    if not (root / 'speclens.json').is_file():
        return {}, {}
    return ci.contracts(root), ci.settings(root)['plans']


def collect(root, paths, words):
    out, skipped = [], []
    for p in paths:
        name = p.relative_to(root).as_posix()
        try:
            lines = [(n, t) for n, t in page_lines(root, name) if len(t) <= LONG_LINE]
        except ValueError as err:
            skipped.append((name, str(err)))
            continue
        page = dict(lines)
        for c in words.claims(lines):
            if not c['when'] and c['value'].is_finite() and not in_brackets(c):
                out.append(dict(c, file=name, source=page.get(c['line'], '')))
    return out, skipped


def in_brackets(claim):
    """ "10 GB (5 GB cached + 5 GB uncached)": the parts of an amount are not further limits."""
    spots = (
        [m.start() for m in re.finditer(re.escape(re.search(NUMBER, claim['raw'])[0]), claim['excerpt'])]
        if re.search(NUMBER, claim['raw'])
        else []
    )
    inside = [
        any(m.start() < s < m.end() for m in re.finditer(r'[（(][^（()）]*[)）]', claim['excerpt'])) for s in spots
    ]
    return bool(spots) and not claim['cell'] and all(inside)


def label(topic, plan):
    measure = topic.split(':', 1)[1].split('|')[0] if topic.startswith('terms:') else TOPIC_NAMES[topic]
    return f'{measure} · {PLAN_NAMES.get(plan, plan.split(":", 1)[-1])}'


def number_in(text, claim):
    """The one place in `text` that writes this amount, or None."""
    want = re.search(NUMBER, claim['raw'])
    spots = [m for m in re.finditer(r'(?<![\d.,])' + NUMBER + r'(?![\d])', text) if want and m[0] == want[0]]
    return spots[0] if len(spots) == 1 else None


def blank(text, spot=None):
    """Replace the number at `spot` by {value} and every other number by {_}."""
    return re.sub(
        r'(?<![\d.,])' + NUMBER + r'(?!\d)', lambda m: '{value}' if spot and m.start() == spot.start() else '{_}', text
    )


def unit_after(text, spot, kind):
    if kind not in {b for b, _ in FACTORS.values()}:
        return kind if kind != 'count' else '个'
    m = UNIT_WORD.match(text[spot.end() :])
    return m and WORDS.get(m[1], m[1])


def source(claim):
    """A registered line for this claim, or None when it cannot be pinned down safely."""
    if claim['cell']:
        row = core(claim['source'])
        if not row.startswith('|'):
            return None
        cells, (head, cell) = cells_of(row), claim['cell']
        at = [i for i, c in enumerate(cells) if core(c) == cell]
        spot = number_in(cell, claim)
        if len(at) != 1 or not spot:
            return None
        unit = unit_after(cell, spot, claim['kind'])
        line = '|'.join(
            f' {blank(core(c), spot if i == at[0] else None)} ' if core(c) else c for i, c in enumerate(cells)
        )
        return unit and dict(file=claim['file'], line=line.strip(), unit=unit, column=head)
    text = core(claim['excerpt'])
    spot = number_in(text, claim)
    if not spot or '{' in text or '<' in text or len(text) > 400:
        return None
    unit = unit_after(text, spot, claim['kind'])
    return unit and dict(file=claim['file'], line=blank(text, spot), unit=unit)


def propose(root, key, claims):
    """A rule that the checker itself reads as consistent, or None."""
    (topic, plan, _), sources = key, {}
    for c in claims:
        made = source(c)
        if not made or c['file'] in sources:
            continue
        try:
            got = ci.field(root, made)
        except (ValueError, KeyError, OSError):
            continue
        value = Decimal(got['value'])
        if value == c['value'] or topic == 'backup' and value * mentions.MONTH == c['value']:
            sources[c['file']] = made
    if len(sources) < 2:
        return None
    rule = dict(id='found-' + fingerprint(key)[:10], scope=label(topic, plan), sources=list(sources.values()))
    if topic.startswith('terms:'):
        rule['terms'] = topic.split(':', 1)[1].split('|')
    try:
        ci.validate(rule)
        return rule if ci.check(root, rule)['state'] == 'match' else None
    except ValueError:
        return None


def code_places(root, groups):
    """Lines of code that write one of the found amounts near a word for the same measure. Leads, not findings."""
    out = []
    for folder, folders, names in os.walk(root):
        folders[:] = sorted(d for d in folders if not d.startswith('.') and d not in SKIP_DIRS)
        for name in sorted(names):
            path = Path(folder, name)
            if path.suffix.lower() not in CODE or path.suffix.lower() == '.json' or path.stat().st_size > 300000:
                continue
            relative = path.relative_to(root).as_posix()
            try:
                lines = page_lines(root, relative)
            except ValueError:
                continue
            for n, t in lines:
                if len(t) > 300 or not re.search(r'\d', t):
                    continue
                named = mentions.words_before(f'{path.stem} {t}')
                for x in mentions.amounts(mentions.simplify(t)):
                    for (topic, plan, kind), values in groups.items():
                        rx = mentions.TOPICS.get(topic, (None, None))[1]
                        if (
                            rx
                            and x[2] == kind
                            and re.search(rx, named, re.I)
                            and re.search(mentions.PLANS.get(plan, '(?!)'), named, re.I)
                        ):
                            out.append(
                                dict(
                                    file=relative,
                                    line=n,
                                    raw=x[3],
                                    text=t,
                                    about=label(topic, plan),
                                    known=x[1] in values,
                                )
                            )
    return out


def discover(root, patterns=(), plans=None, code=False):
    rules, own_plans = settings(root)
    words = mentions.Vocabulary(rules, {**own_plans, **(plans or {})})
    claims, skipped = collect(root, files(root, patterns), words)
    registered = {words.subject(r) for r in rules.values()}
    groups = {}
    for c in claims:
        groups.setdefault((c['topic'], c['plan'], c['kind']), []).append(c)
    agreed, disputed, proposed = [], [], []
    for key, found in sorted(groups.items(), key=lambda x: str(x[0])):
        values = {}
        for c in found:
            values.setdefault(c['value'], []).append(c)
        names = {c['file'] for c in found}
        if len(values) > 1 and len(names) > 1:
            disputed.append(dict(about=label(*key[:2]), registered=key in registered, values=values))
        # Even where some page disagrees, the pages that share a value can be registered.
        value, same = max(values.items(), key=lambda x: len({c['file'] for c in x[1]}))
        rule = None if key in registered else propose(root, key, same)
        if rule:
            proposed.append(rule)
            agreed.append(dict(about=label(*key[:2]), raw=same[0]['raw'], files=len(rule['sources'])))
    leads = code_places(root, {k: {c['value'] for c in v} for k, v in groups.items()}) if code else []
    return dict(
        registered=len(registered & set(groups)),
        files=len(files(root, patterns)),
        claims=len(claims),
        skipped=skipped,
        agreed=agreed,
        disputed=disputed,
        rules=proposed,
        code=leads,
    )


def report(result):
    clip = lambda t: ci.cell(t, 160)
    lines = [
        '# SpecLens 文档梳理',
        '',
        f'扫描 {result["files"]} 份文档，读出 {result["claims"]} 处写明指标与套餐的数值。',
        '',
    ]
    lines += [f'## 需要人工判断：同一指标出现不同数值（{len(result["disputed"])} 组）', '']
    if result['disputed']:
        lines += ['程序不知道哪一处正确，也可能是两处说的并非同一件事。', '']
    for x in result['disputed']:
        lines += [f'### {clip(x["about"])}' + ('（已登记规则）' if x['registered'] else ''), '']
        for claims in sorted(x['values'].values(), key=len, reverse=True):
            lines.append(f'- **{clip(claims[0]["raw"])}**（{len(claims)} 处）')
            lines += [f'  - {clip(c["file"])} 第 {c["line"]} 行：{clip(c["excerpt"])}' for c in claims[:5]]
            if len(claims) > 5:
                lines.append(f'  - 另有 {len(claims) - 5} 处')
        lines.append('')
    if result['registered']:
        lines += [f'其中 {result["registered"]} 组已有规则，不再重复提议。', '']
    lines += [f'## 可直接登记的规则（{len(result["agreed"])} 条）', '']
    lines += [f'- {clip(x["about"])}：{clip(x["raw"])}，{x["files"]} 份文档一致' for x in result['agreed']] or [
        '没有找到。'
    ]
    if result['code']:
        lines += ['', f'## 代码中的相关数值（{len(result["code"])} 处，仅供查找）', '']
        for x in result['code'][:40]:
            lines.append(
                f'- {clip(x["file"])} 第 {x["line"]} 行：{clip(x["raw"])}（{clip(x["about"])}，{"与文档相同" if x["known"] else "文档中没有此数值"}）'
            )
    if result['skipped']:
        lines += ['', '## 未能读取', ''] + [f'- {clip(a)}：{clip(b)}' for a, b in result['skipped']]
    return '\n'.join(lines) + '\n'


def main():
    cli = argparse.ArgumentParser(
        description='Find contradictions and propose rules in documentation that has none yet.'
    )
    cli.add_argument('--root', type=Path, default=Path.cwd())
    cli.add_argument('--scan', nargs='+', default=[], help='patterns such as "docs/**/*.mdx"; default: every document')
    cli.add_argument('--plan', nargs='+', default=[], help='further plan names, such as launch=Launch,启动版')
    cli.add_argument('--code', action='store_true', help='also list amounts in source files as leads')
    cli.add_argument('--out', type=Path, default=Path('speclens.found.json'), help='new file for the proposed rules')
    args = cli.parse_args()
    try:
        if args.out.name == 'speclens.json':
            raise ValueError('Write a proposal, not the active rules')
        plans = {k: v.split(',') for k, v in (x.split('=', 1) for x in args.plan)}
        result = discover(args.root.resolve(), args.scan, plans, args.code)
        sys.stdout.reconfigure(encoding='utf8')
        print(report(result))
        if result['rules']:
            with args.out.open('x', encoding='utf8') as f:
                json.dump(
                    dict(schema=1, **({'plans': plans} if plans else {}), rules=result['rules']),
                    f,
                    ensure_ascii=False,
                    indent=2,
                )
            print(f'规则草稿已保存到 {args.out}，审阅后再合入 speclens.json。')
    except (ValueError, KeyError, OSError) as err:
        cli.error(str(err))


if __name__ == '__main__':
    main()
