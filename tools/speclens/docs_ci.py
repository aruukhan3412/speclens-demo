"""SpecLens CI: check declared documentation contracts with no model or network."""

import argparse
import json
import os
import re
import sys
import traceback
from datetime import datetime
from pathlib import Path

import doc_context  # noqa: F401
import mentions
from contracts import TYPES, contracts, known, policies, settings, templates, trial, unit_of, validate  # noqa: F401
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
    needs_attention,
    places,
    progress,
    report,
    shown,
    summary,
    verdict,
)
from review import (  # noqa: F401
    NEW_LINE,
    SETTINGS,
    added,
    compare,
    context_changes,
    context_label,
    doc_files,
    excuse,
    failing,
    follow,
    footnotes,
    fresh_approvals,
    guarded_changes,
    hints,
    loosened,
    newcomers,
    outside,
    rewritten,
    stale_ignores,
    unconfirmed,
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

VERSION = '1.7.1'


def coverage_notes(root, base, rows, rules, skipped, quiet):
    """Say what was and was not checked, so that a pass is not read as more than it is."""
    files = {s['file'] for r in rules.values() for s in r['sources']}
    linked = sum(1 for r in rules.values() if r.get('policy'))
    info = [
        f'已登记规则 {len(rules)} 条，涉及 {len(files)} 份文档；共扫描 {len(doc_files(root, rules, settings(root)["scan"]))} 个文件',
        '已与变更前版本对比：检查了新增内容和规则变更'
        if base
        else '未提供变更前版本：已检查当前全部内容，未检查规则变更，也无法区分新增与原有内容',
        '严格模式：检查范围减少或识别到相关上下文变化时需复核'
        if any(r.get('strict') for r in rules.values())
        else '标准模式：至少两处仍一致时，个别缺失只提示',
        f'已对照标准值的规则 {linked} 条，未对照 {len(rules) - linked} 条',
    ]
    if tried := [r['id'] for r in rows if r.get('trial')]:
        info.append(f'试用中、不阻止合并的规则：{"、".join(tried)}')
    info += [f'未检查 {name}：{why}' for name, why in skipped]
    if beyond := outside(root, rules, settings(root)['scan']):
        more = f' 等 {len(beyond)} 份' if len(beyond) > 5 else ''
        info.append(f'扫描范围以外的文档：{"、".join(beyond[:5])}{more}。如需纳入，请在 speclens.json 的 scan 中登记')
    if images := pictures(root, doc_files(root, rules, settings(root)['scan'])):
        info.append(f'文档中有 {images} 张图片。图片中的文字不在检查范围内，请人工核对')
    for r in rows:
        for h in r['history']:
            outcome = '本次未再检出' if h['lifecycle'] == 'cleared' else '缺少可比证据'
            info.append(f'{r["id"]} · {outcome} · 基线 {h["file"]} 第 {h["line"]} 行 · {h["fingerprint"]}')
    words = mentions.Vocabulary(rules, settings(root)['plans'])
    if vague := [r['scope'] for r in rules.values() if not words.subject(r)]:
        info.append(
            f'仅按相似程度扫描的规则：{"、".join(vague[:10])}。如需识别更多说法，请为规则填写 terms，并在 plans 中登记套餐名'
        )
    table = policies(root)
    if loose := sorted(set(table) - {r.get('policy') for r in rules.values()}):
        info.append('未关联任何规则的标准值：' + '、'.join(table[k]['name'] for k in loose))
    info += [f'ignore 中已失效的语句：{x["file"]}：{x["text"]}' for x in stale_ignores(root)]
    if base:
        used = {r['id'] for r in rows if r.get('approved')}
        if excuse(root, base):
            used.add(SETTINGS)
        info += [
            f'approvals 未生效：{k}（无需确认，或数值仍有冲突）' for k in fresh_approvals(root, base) if k not in used
        ]
    if not quiet and json.loads(read(root, 'speclens.json')).get('mode') == 'trial':
        info.append('试运行模式自本次变更合并后生效，本次仍按原模式检查')
    return info


def pictures(root, files):
    """Images are not read. Saying how many there are keeps that from being forgotten."""
    count = 0
    for p in files:
        if p.suffix.lower() in DOCS and not p.is_symlink() and p.stat().st_size < 2000000:
            count += len(re.findall(r'!\[[^\]]*\]\(|<(?:img|Image)\b', p.read_text(encoding='utf8', errors='replace')))
    return count


def write_reports(out, rows, maybe, info, quiet, message, details, notices, held, reason, unclear=()):
    out.mkdir(parents=True)
    dump = lambda x: json.dumps(x, ensure_ascii=False, indent=2)
    (out / 'report.md').write_text(message, encoding='utf8')
    (out / 'report.html').write_text(report(rows, maybe, info, quiet, notices, held, reason, unclear), encoding='utf8')
    (out / 'report.json').write_text(dump(rows), encoding='utf8')
    (out / 'coverage.json').write_text(dump(details), encoding='utf8')


def main():
    cli = argparse.ArgumentParser(description='Check product facts across documentation.')
    cli.add_argument('--root', type=Path, default=Path.cwd(), help='project to check; default: current directory')
    cli.add_argument('--base', type=Path, help='the same project before the change')
    cli.add_argument('--out', type=Path, help='new folder for the reports; default reports/<date and time>')
    cli.add_argument('--summary', type=Path, help='append the Markdown report to this file')
    cli.add_argument('--version', action='version', version=f'SpecLens {VERSION}')
    args = cli.parse_args()
    root, base = args.root.resolve(), args.base.resolve() if args.base else None
    out = args.out or Path('reports') / datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    try:
        if out.exists():
            raise ValueError(f'输出目录已存在，请换一个新目录，或省略 --out：{out}')
        rules, skipped, unclear = contracts(root), [], []
        rows = compare(root, base)
        maybe = hints(root, base, rows, rules, skipped, unclear)
        quiet = trial(root, base)
        for r in rows:
            r['hints'] = [h for h in maybe if h['id'] == r['id']]
            r['blocking'] = failing(r)
        info = coverage_notes(root, base, rows, rules, skipped, quiet)
        guarded = guarded_changes(root, base) if base else []
        weaker = loosened(root, base) if base else []
        held = unconfirmed(root, base, weaker, guarded) if base else []
        reason = excuse(root, base) if base else ''
        weaker += [f'未能检查 {name}：{why}' for name, why in skipped if why not in ('更新日志', '不支持的格式')]
        message = summary(rows, maybe, info, quiet, guarded, weaker, unclear, held, reason)
        details = dict(
            version=VERSION,
            compared=bool(base),
            result=verdict(rows, maybe, [*guarded, *weaker], held)[0],
            blocking_rules=[r['id'] for r in rows if failing(r)],
            warning_rules=[r['id'] for r in rows if not failing(r) and needs_attention(r)],
            guarded_changes=guarded,
            loosened=weaker,
            unconfirmed=held,
            awaiting_review=[r['id'] for r in rows if r.get('approved')] + ([SETTINGS] if reason else []),
            unread=unclear,
            enforced=not quiet,
            trial_rules=[r['id'] for r in rows if r.get('trial')],
            rules=len(rules),
            files=sorted({s['file'] for r in rules.values() for s in r['sources']}),
            outside=outside(root, rules, settings(root)['scan']),
            skipped=[dict(file=a, reason=b) for a, b in skipped],
            reduced=[dict(h, rule=r['id']) for r in rows for h in r['lost']],
        )
        write_reports(out, rows, maybe, info, quiet, message, details, [*weaker, *guarded], held, reason, unclear)
        if args.summary:
            with args.summary.open('a', encoding='utf8') as f:
                f.write(message)
        sys.stdout.reconfigure(encoding='utf8')
        print(message)
        if os.environ.get('GITHUB_ACTIONS') == 'true':
            print('\n'.join(annotations(rows, maybe, quiet, held, reason)))
        return int((any(map(failing, rows)) or bool(held)) and not quiet)
    except (ValueError, KeyError, TypeError, OSError, AttributeError, RecursionError) as exc:
        print('SpecLens configuration/input error:', type(exc).__name__, exc, file=sys.stderr)
        return 2
    except Exception:  # exit code 1 means "documents disagree"; a crash must never look like that
        traceback.print_exc()
        return 2


if __name__ == '__main__':
    sys.exit(main())
