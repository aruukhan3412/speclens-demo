"""SpecLens CI: check declared documentation contracts with no model or network."""

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

import doc_context  # noqa: F401
from contracts import TYPES, contracts, known, policies, templates, trial, unit_of, validate  # noqa: F401
from documents import (  # noqa: F401
    DOCS,
    NUMBER,
    PATH,
    UNIT_WORD,
    WIDE,
    Unreadable,
    cells_of,
    clean,
    core,
    headings,
    paragraphs,
    pieces,
    pin,
    read,
    relative_path,
    unique,
    visible,
)
from facts import (  # noqa: F401
    NEAR,
    bound_cell,
    check,
    field,
    in_order,
    repeats,
    reworded,
    settle,
    strays,
    value_key,
    with_columns,
)
from reporting import (  # noqa: F401
    LABELS,
    TRIAL,
    annotations,
    cell,
    explain,
    marks,
    places,
    progress,
    report,
    shown,
    summary,
)
from review import (  # noqa: F401
    NEW_LINE,
    added,
    compare,
    context_changes,
    context_label,
    failing,
    follow,
    footnotes,
    hints,
    newcomers,
    rewritten,
)
from wording import (  # noqa: F401
    BASIS,
    CHANGE,
    CN,
    CN_NUMBER,
    DENY,
    FILLER,
    LIMITS,
    LOWER,
    NOW,
    PAST,
    PERIODS,
    PLAN_WORD,
    RANGE,
    SOON,
    TERMS,
    UNITS,
    UPPER,
    alike,
    around,
    digits,
    find_all,
    marks_of,
    plan_of,
    row_key,
    row_likeness,
    same_basis,
    same_kind,
    sense,
    shift,
    tense,
    words_of,
)


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument('--root', type=Path, default=Path.cwd())
    cli.add_argument('--base', type=Path)
    cli.add_argument('--out', type=Path, help='new folder for the reports; default reports/<date and time>')
    cli.add_argument('--summary', type=Path)
    args = cli.parse_args()
    try:
        rows = compare(args.root.resolve(), args.base.resolve() if args.base else None)
        args.out = args.out or Path('reports') / datetime.now().strftime('%Y%m%d-%H%M%S-%f')
        if args.out.exists():
            raise ValueError(f'输出目录已存在，请换一个新目录，或省略 --out：{args.out}')
        args.out.mkdir(parents=True)
        rules = contracts(args.root.resolve())
        skipped = []
        maybe = hints(args.root.resolve(), args.base.resolve(), rows, rules, skipped) if args.base else []
        files = {s['file'] for r in rules.values() for s in r['sources']}
        info = [
            f'已登记规则 {len(rules)} 条，涉及 {len(files)} 份文档',
            '已与变更前版本对比：检查了新增内容和规则变更'
            if args.base
            else '未提供变更前版本：只检查已登记规则，未检查新增内容和规则变更',
            '严格模式：检查范围减少或识别到相关上下文变化时需复核'
            if any(r.get('strict') for r in rules.values())
            else '标准模式：至少两处仍一致时，个别缺失只提示',
        ]
        info += [f'未检查 {name}：{why}' for name, why in skipped]
        for r in rows:
            r['hints'] = [h for h in maybe if h['id'] == r['id']]
        for r in rows:
            r['blocking'] = failing(r)
        for r in rows:
            for h in r['history']:
                outcome = '本次未再检出' if h['lifecycle'] == 'cleared' else '缺少可比证据'
                info.append(f'{r["id"]} · {outcome} · 基线 {h["file"]} 第 {h["line"]} 行 · {h["fingerprint"]}')
        quiet = trial(args.root.resolve(), args.base.resolve() if args.base else None)
        table = policies(args.root.resolve())
        loose = sorted(set(table) - {r.get('policy') for r in rules.values()})
        info.append(
            f'已对照标准值的规则 {sum(1 for r in rules.values() if r.get("policy"))} 条，未对照 {sum(1 for r in rules.values() if not r.get("policy"))} 条'
        )
        if loose:
            info.append('未关联任何规则的标准值：' + '、'.join(table[k]['name'] for k in loose))
        if not quiet and json.loads(read(args.root.resolve(), 'speclens.json')).get('mode') == 'trial':
            info.append('试运行模式自本次变更合并后生效，本次仍按原模式检查')
        msg = summary(rows, maybe, info, quiet)
        (args.out / 'report.md').write_text(msg, encoding='utf8')
        (args.out / 'report.html').write_text(report(rows, maybe, info, quiet), encoding='utf8')
        (args.out / 'report.json').write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding='utf8')
        (args.out / 'coverage.json').write_text(
            json.dumps(
                dict(
                    compared=bool(args.base),
                    enforced=not quiet,
                    rules=len(rules),
                    files=sorted(files),
                    skipped=[dict(file=a, reason=b) for a, b in skipped],
                    reduced=[dict(h, rule=r['id']) for r in rows for h in r['lost']],
                ),
                ensure_ascii=False,
                indent=2,
            ),
            encoding='utf8',
        )
        if args.summary:
            with args.summary.open('a', encoding='utf8') as f:
                f.write(msg)
        sys.stdout.reconfigure(encoding='utf8')
        print(msg)
        if os.environ.get('GITHUB_ACTIONS') == 'true':
            print('\n'.join(annotations(rows, maybe, quiet)))
        return int(any(map(failing, rows)) and not quiet)
    except (ValueError, KeyError, TypeError, OSError, AttributeError) as exc:
        print('SpecLens configuration/input error:', type(exc).__name__, exc, file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
