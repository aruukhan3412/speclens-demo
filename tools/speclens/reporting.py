"""Write the findings as Markdown, HTML and GitHub annotations."""

import html
import re

import policy
from documents import PATH
from facts import value_key
from review import broken, context_label, failing

LABELS = dict(
    policy='与已批准的标准值不符或标准值变更待确认',
    context_review='上下文变化，需人工确认',
    match='一致',
    unmapped='存在未登记的同类表述',
    review='需人工确认',
    conflict='不一致',
    introduced='本次变更引入不一致',
    persists='原有不一致，尚未修复',
    aligned='已修正为一致',
    readable='恢复一致',
    changed_together='各文档已同步更新',
    reduced='部分文档不再包含该规则，其余一致',
    removed='规则已删除',
    contract_changed='规则已变更',
)

# The result of reading one version of the documents, without comparing it to another version.
STATES = dict(match='一致', unmapped='发现规则未覆盖的同类说法', review='有内容无法确定', conflict='不一致')


def shown(hit):
    """The compared words as the document writes them, for people to read."""
    return hit.get('raw') or hit.get('error') or '?'


def explain(row):
    """One plain sentence per document: what it says now, and which pages this change missed."""
    now = row['current'] or {}
    if row.get('strict') and row.get('lost') and now.get('state') == 'match':
        return [(h, '') for h in now['evidence'] if 'value' in h] + [
            (dict(h, error='不再检查此处，原数值为 ' + str(h['raw'])), '需人工确认') for h in row['lost']
        ]
    guard = row['prior_rule_on_current']
    if guard and guard['state'] != 'match' and now.get('state') == 'match':
        now = guard  # the old rule is what failed
    before = {h['file']: value_key(h) for h in (row['before'] or {}).get('evidence', [])}
    out = []
    moved = {
        h['file']
        for h in now.get('evidence', [])
        if 'value' in h and h['file'] in before and before[h['file']] != value_key(h)
    }
    for h in now.get('evidence', []):
        note = ''
        if 'note' in h and 'error' in h:
            note = h['note']
        elif 'error' in h:
            note = '需人工确认'
        elif any(
            (x['file'], x['line']) == (h['file'], h['line']) for x in (row.get('policy') or {}).get('pending', ())
        ):
            note = '**与标准值不符**'
        elif row.get('policy') and not row['policy']['changed'] and row['policy']['pending']:
            note = '与标准值一致'
        elif moved:
            note = (
                '本次已更新'
                if h['file'] in moved
                else ('本次未更新' if now['state'] != 'conflict' else '**疑似遗漏更新**')
            )
        out.append((h, note))
    return out


TRIAL = '**试运行模式**：仅提示问题，不阻止合并。'


def cell(text, limit=200):
    # No links or images from document text either.
    return html.escape(re.sub(r'[`|\r\n]', ' ', str(text))[:limit]).replace('[', '&#91;')


def progress(x):
    return f'{len(x["updated"])} / {len(x["updated"]) + len(x["pending"])} 已更新'


def places(x):
    return '<br>'.join(cell(h['file']) + ' 第 ' + str(h['line']) + ' 行' for h in x['pending']) or '无'


def title_of(row):
    return (row['current'] or row['before'])['scope']


def advice(row):
    """What the author can do next about a rule that stops the merge."""
    confirm = '在 speclens.json 的 approvals 中添加 {"rule": "' + row['id'] + '", "reason": "原因"}，由负责人审核'
    if not row['current']:
        return f'如确需停用该规则，请{confirm}。'
    guard, ruling = row['prior_rule_on_current'], row.get('policy') or {}
    if row['status'] == 'context_review':
        return '请更正附近的说明，或同步更新登记语句、标准值与其他文档。'
    if ruling.get('blocking') and ruling.get('confirmable'):
        return f'如确需取消或更换关联的标准值，请{confirm}。'
    if ruling.get('pending'):
        return f'请将标明“与标准值不符”的数值改为 {row["policy"]["raw"]}；如标准值本身有变，请同时修改 policies.json 并写明原因。'
    if ruling.get('blocking'):
        return '请在 policies.json 的 reason 中写明本次变更原因。'
    if row['current']['state'] == 'conflict':
        return '请统一各文档中的数值。'
    if guard and guard['state'] == 'conflict':
        return '按原规则读取的数值互相矛盾，请先统一数值，再修改规则。'
    if guard and guard['state'] != 'match' and row['current']['state'] == 'match':
        return f'如新表述的含义与原规则一致，请{confirm}。'
    return f'请恢复原表述；如新表述含义不变，请更新 speclens.json 中对应的 line，并{confirm}。'


STYLE = """
body{font:16px/1.6 system-ui;background:#f3f6fa;color:#132d45;max-width:950px;margin:auto;padding:30px}
section{border-radius:14px;padding:20px;background:white;margin:20px 0;border-left:6px solid #178171}
section.bad{border-color:#c45b31}
section.note{border-color:#d99a00}
article{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,290px),1fr));gap:15px}
div{background:#eff4f6;padding:14px;overflow-wrap:anywhere}
h2{margin:0 0 8px;font-size:20px}
.miss{background:#fbe6df}
.miss b{color:#a63f17}
summary{cursor:pointer}
small{color:#47657a}
table{width:100%;border-collapse:collapse;text-align:left;overflow-wrap:anywhere}
th,td{padding:6px 8px 6px 0;vertical-align:top;border-bottom:1px solid #dde5ea}
tbody th{font-weight:400}
.todo{border-left:4px solid #c45b31;padding-left:10px}
@media(max-width:600px){
body{padding:16px}
section{padding:16px}
thead{position:absolute;clip-path:inset(50%);height:1px;overflow:hidden}
tr,tbody,tbody th,td{display:block}
tr{padding:10px 0;border-bottom:1px solid #dde5ea}
tbody th,td{padding:2px 0;border:0}
tbody th{font-weight:700}
td[data-name]::before{content:attr(data-name) "："}
}
"""


LIFECYCLE = dict(introduced='本次新增', persistent='此前已存在', observed='当前存在')


def needs_attention(row):
    return bool(
        broken(row)
        or row.get('hints')
        or row.get('context')
        or row.get('lost')
        or row.get('rewritten')
        or row.get('approved')
        or (row.get('policy') or {}).get('changed')
        or any(h.get('shift') for h in (row.get('current') or {}).get('evidence', []))
    )


ON_TRIAL = '这条规则正在试用，只提示，不阻止合并。确认没有误报后，可在 speclens.json 中删除该规则的 trial。'
EXCUSED = '已写明原因，尚未审核'
NOT_APPROVED = '原因由提交者填写，程序不核实是否有人批准，请负责人审核。'
CONFIRM = '请撤回这些改动；如确有需要，请在 speclens.json 的 approvals 中添加 {"rule": "检查设置", "reason": "原因"}，由负责人审核。'


def verdict(rows, maybe=(), extra=(), held=()):
    failed = sum(map(failing, rows))
    if failed or held:
        parts = [f'{failed} 条未通过'] if failed else []
        return 'blocked', '，'.join(parts + (['检查设置的改动需要写明原因'] if held else []))
    if maybe or extra or any(map(needs_attention, rows)):
        return 'warning', '未发现阻断项，仍有提示需要确认'
    return 'pass', '已登记规则检查通过'


def summary(rows, maybe=(), info=None, trial=False, guarded=(), weaker=(), unclear=(), held=(), reason=''):
    bad = [r for r in rows if broken(r)]
    level, title = verdict(rows, maybe, [*guarded, *weaker], held)
    lines = [
        '## SpecLens 文档检查',
        '',
        f'共 {len(rows)} 条规则，{dict(blocked="❌", warning="⚠️", **{"pass": "✅"})[level]} **{title}**',
        '',
    ]
    if trial:
        lines += [TRIAL + (' ⚠️' if bad else ''), '']
    for row in bad:
        guard = row['prior_rule_on_current']
        old = guard and guard['state'] != 'match' and row['current']['state'] == 'match'
        lines += [
            f'### {"⚠️ 试用规则 · " if row.get("trial") else "❌ "}{cell((row["current"] or row["before"])["scope"])}：{"规则已变更，但按原规则检查未通过" if old else LABELS[row["status"]]}',
            '',
        ]
        if (row.get('policy') or {}).get('problem'):
            lines += [f'标准值 **{cell(row["policy"]["raw"])}**：{cell(row["policy"]["problem"])}', '']
        if row['current']:
            lines += ['| 文档 | 当前内容 | 状态 |', '|---|---|---|']
            for h, note in explain(row):
                place = cell(h['file']) + (f' 第 {h["line"]} 行' if 'line' in h else '')
                lines.append(f'| {place} | {cell(shown(h))} | {note} |')
        else:
            lines.append('本次变更删除了该规则，请确认是否符合预期。')
        lines += ['', '**处理方法**：' + cell(advice(row), 400), '']
        if row.get('trial'):
            lines += [ON_TRIAL, '']
    if held:
        lines += ['### ❌ 检查设置的改动需要写明原因', ''] + [f'- {cell(x)}' for x in held]
        lines += ['', '**处理方法**：' + cell(CONFIRM, 400), '']
        weaker, guarded = [x for x in weaker if x not in held], [x for x in guarded if not any(x in h for h in held)]
    if weaker:
        lines += ['### ⚠️ 检查范围或力度降低（请负责人审核）', ''] + [f'- {cell(x)}' for x in weaker] + ['']
    if guarded:
        lines += ['### ⚠️ 检查程序或流程有改动（请负责人审核）', ''] + [f'- {cell(x)}' for x in guarded] + ['']
    accepted = [r for r in rows if r.get('approved')]
    if accepted or reason:
        lines += [f'### ⚠️ {EXCUSED}', '', NOT_APPROVED, '', '| 规则 | 变更 | 原因 |', '|---|---|---|']
        lines += [f'| {cell(title_of(r))} | {LABELS[r["status"]]} | {cell(r["approved"])} |' for r in accepted]
        lines += [f'| 检查设置 | 检查设置或程序有改动 | {cell(reason)} |'] if reason else []
        lines.append('')
    ruled = [r['policy'] for r in rows if (r.get('policy') or {}).get('changed')]
    if ruled:
        lines += [
            '### ⚠️ 标准值变更（请负责人确认）',
            '',
            '| 标准值 | 原值 | 新值 | 变更原因 | 负责人 | 文档进度 | 待更新的文档 |',
            '|---|---|---|---|---|---|---|',
        ]
        lines += [
            f'| {cell(x["name"])} | {cell(x["before"])} | {cell(x["raw"])} | {cell(x["reason"] or "未填写")} | {cell(x["owner"] or "未填写")} | {progress(x)} | {places(x)} |'
            for x in ruled
        ] + ['']
    context = [(r, h) for r in rows for h in r.get('context', ())]
    if context:
        lines += ['### ⚠️ 上下文变化', '', '| 规则 | 位置 | 处理 | 证据 |', '|---|---|---|---|']
        for r, h in context:
            level = '需复核' if h['blocking'] else '提示'
            lines.append(
                f'| {cell(r["current"]["scope"])} | {cell(h["file"])} 第 {h["line"]} 行 | {level} | {cell(context_label(h))} |'
            )
        lines.append('')
    if maybe:
        lines += [
            '### ⚠️ 待确认项（不影响检查结果）',
            '',
            '| 位置 | 出现时间 | 此处数值 | 应为 | 疑似相关规则 |',
            '|---|---|---|---|---|',
        ]
        lines += [
            f'| {cell(h["file"])} 第 {h["line"]} 行 | {LIFECYCLE[h["lifecycle"]]} | {cell(h["raw"])} | {cell(h["expected"])} | {cell(h["rule"])} |'
            for h in maybe
        ] + ['', '确认无关的语句可登记到 speclens.json 的 ignore 中，否则每次检查都会列出。', '']
    less = [(r, h) for r in rows if r not in bad for h in r.get('lost', ())]
    if less:
        lines += ['### ⚠️ 检查范围减少（请确认是否符合预期）', '', '| 规则 | 不再检查的位置 | 原数值 |', '|---|---|---|']
        lines += [
            f'| {cell(r["current"]["scope"])} | {cell(h["file"])} 第 {h["line"]} 行 | {cell(h["raw"])} |'
            for r, h in less
        ] + ['']
    again = [(r, h) for r in rows if r not in bad for h in r.get('rewritten', ())]
    if again:
        lines += [
            '### ⚠️ 表述已调整（数值未变，请确认含义是否一致）',
            '',
            '| 规则 | 位置 | 原句 | 现句 |',
            '|---|---|---|---|',
        ]
        lines += [
            f'| {cell(r["current"]["scope"])} | {cell(h["file"])} 第 {h["line"]} 行 | {cell(h["old"])} | {cell(h["new"])} |'
            for r, h in again
        ] + ['']
    shifted = [
        (r, h)
        for r in rows
        if r not in bad and r['current']
        for h in [h for h in r['current']['evidence'] if h.get('shift')][:1]
    ]
    if shifted:
        lines += (
            ['### ⚠️ 各文档的含义同步发生变化（请确认并更新规则）', '']
            + [f'- {cell(r["current"]["scope"])}：{cell(h["shift"])}' for r, h in shifted]
            + ['']
        )
    moved = [(r, h) for r in rows if r['current'] for h in r['current']['evidence'] if h.get('note')]
    if moved:
        lines += ['<details><summary>表述调整或未找到的语句（不影响检查结果）</summary>', '']
        lines += [
            f'- {cell(r["current"]["scope"])}：{cell(h["file"])}，{h["note"]}'
            + (f'，数值为 {cell(h["raw"])}' if h.get('raw') else '')
            for r, h in moved
        ] + ['', '</details>', '']
    good = [r for r in rows if r not in bad]
    if good:
        lines += (
            ['<details><summary>已通过的规则</summary>', '']
            + [f'- {cell(title_of(r))}：{LABELS[r["status"]]}' for r in good]
            + ['', '</details>', '']
        )
    if unclear:
        lines += [f'<details><summary>本次新增、程序未能判断的语句（{len(unclear)} 条，建议人工查看）</summary>', '']
        lines += [f'- {cell(x["file"])} 第 {x["line"]} 行：{cell(x["excerpt"])}' for x in unclear[:30]]
        lines += ['', '</details>', '']
    if info:
        lines += (
            ['<details><summary>本次检查范围</summary>', ''] + [f'- {cell(x)}' for x in info] + ['', '</details>', '']
        )
    lines.append('检查范围仅限已登记的规则；未登记标准值的规则不判断哪一处正确。不核对线上产品的实际配置。')
    return '\n'.join(lines) + '\n'


def annotations(rows, maybe=(), trial=False, held=(), reason=''):
    out = marks(rows, maybe, held, reason)
    return (re.sub('^::error', '::warning', x) for x in out) if trial else out


def marks(rows, maybe=(), held=(), reason=''):
    """GitHub shows these next to the changed lines. Document text is escaped so it cannot issue commands."""
    esc = lambda t: str(t).replace('%', '%25').replace('\r', '%0D').replace('\n', '%0A')
    prop = lambda t: esc(t).replace(':', '%3A').replace(',', '%2C')
    for x in held:
        yield f'::error file=speclens.json,line=1,title={prop("SpecLens：检查设置的改动需要写明原因")}::{esc(x)}'
    if reason:
        yield f'::warning file=speclens.json,line=1,title={prop("SpecLens：" + EXCUSED)}::{esc("检查设置：" + reason)}'
    for x in (dict(r['policy'], trial=r.get('trial')) for r in rows if (r.get('policy') or {}).get('changed')):
        yield f'::{"error" if x["blocking"] and not x.get("trial") else "warning"} file={policy.FILE},line=1,title={prop("SpecLens：标准值变更，请负责人确认")}::{esc(x["problem"] or x["name"] + "由 " + x["before"] + " 改为 " + x["raw"] + "。原因：" + x["reason"])}'
    for row in rows:
        for h in row.get('context', ()):
            level = 'error' if h['blocking'] and not row.get('trial') else 'warning'
            yield f'::{level} file={prop(h["file"])},line={h["line"]},title={prop("SpecLens：" + row["current"]["scope"])}::{esc(context_label(h))}'
        if not broken(row) or row['status'] == 'context_review':
            continue
        name = (row['current'] or row['before'])['scope']
        worst = 'warning' if row.get('trial') else 'error'
        hits = explain(row)
        same = len({h.get('value') for h, _ in hits if 'value' in h}) < 2
        for h, note in hits:
            if same and 'value' in h and any('error' in x and 'note' not in x for x, _ in hits):
                continue  # only point at the page in doubt
            if not PATH.fullmatch(h['file']):
                continue
            if row['status'] == 'policy':
                if note == '**与标准值不符**':
                    yield f'::{worst} file={prop(h["file"])},line={h["line"]},title={prop("SpecLens：" + name + " 与标准值不符")}::{esc("此处为 " + h["raw"] + "，标准值为 " + row["policy"]["raw"])}'
                continue
            rest = '；'.join(f'{x["file"]} 中为 {shown(x)}' for x, _ in hits if x is not h)
            text = f'此处为 {shown(h)}，{rest}' if 'error' not in h else shown(h)
            if note == '**与标准值不符**':  # the other pages may be wrong too, so name the value to use
                text = f'此处为 {shown(h)}，标准值为 {row["policy"]["raw"]}'
            # A page that agrees with the approved value is shown for comparison, not as a mistake.
            fine = (
                h.get('note') == '未找到对应语句'
                or note == '与标准值一致'
                and any(n == '**与标准值不符**' for _, n in hits)
            )
            yield f'::{"notice" if fine else worst} file={prop(h["file"])},line={h.get("line", 1)},title={prop("SpecLens：" + name + " " + note.strip("*"))}::{esc(text)}'
    for row in rows:
        for h in () if broken(row) else row.get('rewritten', ()):
            if PATH.fullmatch(h['file']):
                yield f'::warning file={prop(h["file"])},line={h["line"]},title={prop("SpecLens：表述已调整，请确认含义")}::{esc("原句：" + h["old"] + "；现句：" + h["new"])}'
    for row in rows:
        if row.get('approved'):
            yield f'::warning file=speclens.json,line=1,title={prop("SpecLens：" + EXCUSED)}::{esc(title_of(row) + "：" + row["approved"])}'
    for h in maybe:
        if PATH.fullmatch(h['file']):
            yield f'::{"notice" if h["lifecycle"] == "persistent" else "warning"} file={prop(h["file"])},line={h["line"]},title={prop("SpecLens：疑似与“" + h["rule"] + "”相关")}::{esc("此处为 " + h["raw"] + "，其他文档中为 " + h["expected"] + "。如指同一项规则，请统一数值")}'


def coverage_table(rows):
    e = lambda v: html.escape(str(v))
    # Narrow screens stack the cells. The roles keep it a table for screen readers.
    out = [
        '<section><h2>产品规则覆盖情况</h2><p>每行列出登记来源。提示和未登记内容仍需单独查看。</p>'
        '<table role="table"><thead><tr role="row">'
        + ''.join(
            f'<th scope="col" role="columnheader">{x}</th>' for x in ('产品规则', '标准值', '来源与原值', '检查结果')
        )
        + '</tr></thead><tbody role="rowgroup">'
    ]
    for row in rows:
        facts = [f'{e(h["file"])} · {e(h.get("raw", "未核实"))}' for h in (row['current'] or {}).get('evidence', [])]
        result = (
            '试用中，发现问题'
            if broken(row) and row.get('trial')
            else '未通过'
            if broken(row)
            else '有提示'
            if needs_attention(row)
            else LABELS[row['status']]
        )
        out.append(
            f'<tr role="row"><th scope="row" role="rowheader">{e(title_of(row))}</th>'
            f'<td role="cell" data-name="标准值">{e((row.get("policy") or {}).get("raw") or "未登记")}</td>'
            f'<td role="cell">{"<br>".join(facts) or "规则已删除"}</td><td role="cell" data-name="结果">{e(result)}</td></tr>'
        )
    return ''.join(out) + '</tbody></table></section>'


def rule_section(row):
    """One rule: what is wrong, what to do next, and the sentences it was read from."""
    e = lambda v: html.escape(str(v))
    bad, guard = broken(row), row['prior_rule_on_current']
    old = guard and guard['state'] != 'match' and row['current']['state'] == 'match'
    label = '规则已变更，但按原规则检查未通过' if bad and old else LABELS[row['status']]
    parts = [
        f"""<section{(' class="note"' if row.get('trial') else ' class="bad"') if bad else ''}><h2>{'试用规则 · ' if row.get('trial') else ''}{e(title_of(row))}：{label}</h2>"""
    ]
    if (row.get('policy') or {}).get('problem'):
        parts.append(f'<p><b>标准值 {e(row["policy"]["raw"])}</b> {e(row["policy"]["problem"])}</p>')
    for h in row.get('context', ()):
        level = '需复核' if h['blocking'] else '提示'
        parts.append(f'<p><b>{level}</b> {e(h["file"])} 第 {h["line"]} 行 · {e(context_label(h))}</p>')
    if bad:
        parts.append(f'<p class="todo"><b>处理方法</b>：{e(advice(row))}</p>')
        parts += [f'<p>{e(ON_TRIAL)}</p>'] if row.get('trial') else []
    for name, key in [
        ('当前文档', 'current'),
        ('此前版本', 'before'),
        ('按原规则检查当前文档', 'prior_rule_on_current'),
    ]:
        result = row[key]
        if not result:
            continue
        opened = bad and (key == 'current' or key == 'prior_rule_on_current' and old)
        parts.append(
            f'<details{" open" if opened else ""}><summary>{name}：{STATES[result["state"]]}</summary><article>'
        )
        notes = (
            {(h['file'], h.get('line')): note.strip('*') for h, note in explain(row)}
            if key == 'current' and bad
            else {}
        )
        for h in result['evidence']:
            note = notes.get((h['file'], h.get('line')), '')
            place = e(h['file']) + (f' 第 {e(h["line"])} 行' if 'line' in h else '')
            parts.append(
                f"""<div{' class="miss"' if '漏' in note or '不符' in note else ''}><small>{place}{' · <b>' + e(note) + '</b>' if note else ''}</small><br>{e(' — '.join(x for x in (h.get('excerpt'), h.get('error')) if x))}</div>"""
            )
        parts.append('</article></details>')
    return ''.join(parts) + '</section>'


def report(rows, maybe=(), info=(), trial=False, notices=(), held=(), reason='', unclear=()):
    """The same findings as the Markdown summary, in the same order: what blocks, what to confirm, then the rest."""
    e = lambda v: html.escape(str(v))
    bad, good = [r for r in rows if broken(r)], [r for r in rows if not broken(r)]
    parts = [
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>SpecLens 文档检查</title><style>'
        + STYLE
        + '</style><main><h1>SpecLens 文档检查</h1>'
    ]
    parts.append(
        f'<p>共 {len(rows)} 条规则，<strong>{verdict(rows, maybe, notices, held)[1]}</strong>。检查范围仅限已登记的规则，不核对线上产品的实际配置。</p>'
        + ('<p><b>试运行模式</b>：仅提示问题，不阻止合并。</p>' if trial else '')
    )
    parts += [rule_section(r) for r in bad]
    if notices:
        parts.append(f'<section class="{"bad" if held else "note"}"><h2>检查配置有改动（请负责人审核）</h2><ul>')
        parts += [f'<li>{e(x)}</li>' for x in notices] + ['</ul>']
        parts += [f'<p class="todo"><b>未通过</b>：{e(CONFIRM)}</p>'] if held else []
        parts.append('</section>')
    accepted = [r for r in rows if r.get('approved')]
    if accepted or reason:
        parts.append(f'<section class="note"><h2>{EXCUSED}</h2><p>{NOT_APPROVED}</p><ul>')
        parts += [f'<li>检查设置或程序有改动。原因：{e(reason)}</li>'] if reason else []
        parts += [f'<li>{e(title_of(r))}：{LABELS[r["status"]]}。原因：{e(r["approved"])}</li>' for r in accepted]
        parts.append('</ul></section>')
    ruled = [r['policy'] for r in rows if (r.get('policy') or {}).get('changed')]
    if ruled:
        parts.append('<section class="note"><h2>标准值变更（请负责人确认）</h2>')
        for x in ruled:
            parts.append(
                f'<p><b>{e(x["name"])}</b>：{e(x["before"])} → {e(x["raw"])}<br>变更原因：{e(x["reason"] or "未填写")} · 负责人：{e(x["owner"] or "未填写")}<br>文档进度：{progress(x)}</p><article>'
            )
            parts += [
                f"<div class='miss'><small>{e(h['file'])} 第 {h['line']} 行 · <b>待更新</b></small><br>当前为 {e(h['raw'])}</div>"
                for h in x['pending']
            ]
            parts.append('</article>')
        parts.append('</section>')
    again = [(r, h) for r in rows if not broken(r) for h in r.get('rewritten', ())]
    if again:
        parts.append('<section class="note"><h2>表述已调整（数值未变，请确认含义是否一致）</h2><article>')
        parts += [
            f'<div><small>{e(h["file"])} 第 {e(h["line"])} 行 · <b>{e(r["current"]["scope"])}</b></small><br>原句：{e(h["old"])}<br>现句：{e(h["new"])}</div>'
            for r, h in again
        ]
        parts.append('</article></section>')
    if maybe:
        parts.append('<section class="note"><h2>待确认项（不影响检查结果）</h2><article>')
        parts += [
            f'<div><small>{e(h["file"])} 第 {e(h["line"])} 行 · <b>疑似相关：{e(h["rule"])} · {LIFECYCLE[h["lifecycle"]]}</b></small><br>{e(h["excerpt"])}<br>当前数值 {e(h["raw"])}，其他文档中为 {e(h["expected"])}</div>'
            for h in maybe
        ]
        parts.append('</article></section>')
    lists = [
        (
            '检查范围减少（请确认是否符合预期）',
            [
                f'{title_of(r)}：不再检查 {h["file"]} 第 {h["line"]} 行，原数值为 {h["raw"]}'
                for r in good
                for h in r.get('lost', ())
            ],
        ),
        (
            '各文档的含义同步发生变化（请确认并更新规则）',
            [
                f'{title_of(r)}：{h["shift"]}'
                for r in good
                if r['current']
                for h in [h for h in r['current']['evidence'] if h.get('shift')][:1]
            ],
        ),
        (
            f'本次新增、程序未能判断的语句（{len(unclear)} 条，建议人工查看）',
            [f'{x["file"]} 第 {x["line"]} 行：{x["excerpt"]}' for x in unclear],
        ),
    ]
    for title, items in lists:
        if items:
            parts.append(f'<section class="note"><h2>{title}</h2><ul>' + ''.join(f'<li>{e(x)}</li>' for x in items))
            parts.append('</ul></section>')
    parts.append(coverage_table(rows))
    parts += [rule_section(r) for r in good]
    if info:
        parts.append(
            '<section><h2>本次检查范围</h2><ul>' + ''.join(f'<li>{e(x)}</li>' for x in info) + '</ul></section>'
        )
    return ''.join(parts) + '</main></html>'
