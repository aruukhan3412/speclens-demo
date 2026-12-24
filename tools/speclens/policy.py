"""Approved values. policies.json says what is right; speclens.json says where to look.

The program only compares. It cannot tell whether an approved value matches the
live product, and it does not prove that anybody approved a change."""

import json
import re
from decimal import Decimal

from audit import FACTORS, WORDS

FILE = 'policies.json'
FIELDS = {'id', 'name', 'value', 'unit', 'owner', 'reason'}


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError(f'{FILE}: 存在重复字段')
    return dict(pairs)


def text(item, key, required=False):
    value = item.get(key, '')
    if not isinstance(value, str) or len(value) > 500 or required and not value.strip():
        raise ValueError(f'{FILE}: {item.get("id")!r} 的 {key} 须为文字' + ('，且不能为空' if required else ''))
    return ' '.join(value.split())


def load(source):
    data = json.loads(source, object_pairs_hook=unique, parse_float=Decimal)
    if (
        not isinstance(data, dict)
        or set(data) != {'schema', 'policies'}
        or type(data['schema']) is not int
        or data['schema'] != 1
        or not isinstance(data['policies'], list)
    ):
        raise ValueError(f'{FILE}: 只接受 schema（值为 1）和 policies 两个字段')
    out = {}
    for item in data['policies']:
        if not isinstance(item, dict) or set(item) - FIELDS:
            raise ValueError(f'{FILE}: 每项只能包含 ' + '、'.join(sorted(FIELDS)))
        key = item.get('id')
        if not isinstance(key, str) or not re.fullmatch('[a-z][a-z0-9_-]{0,63}', key) or key in out:
            raise ValueError(f'{FILE}: 编号无效或重复：{key!r}')
        value = item.get('value')
        if type(value) is int:
            value = Decimal(value)
        if (
            not isinstance(value, Decimal)
            or not value.is_finite()
            or value < 0
            or len(str(value)) > 20
            or abs(value.as_tuple().exponent) > 20
        ):
            raise ValueError(f'{FILE}: {key} 的 value 须为非负数字，不加引号')
        unit = text(item, 'unit', True)
        base, scale = FACTORS.get(WORDS.get(unit, unit), (WORDS.get(unit, unit), 1))
        out[key] = dict(
            id=key,
            name=text(item, 'name', True),
            raw=f'{format(value, "f")} {unit}',
            value=value * scale,
            unit=base,
            owner=text(item, 'owner'),
            reason=text(item, 'reason'),
        )
    return out


def same(a, b):
    return (a['value'], a['unit']) == (b['value'], b['unit'])


def judge(ref, table, old_ref, old_table, current):
    """Compare one rule with its approved value. None when the rule was never linked to one."""
    before = old_table.get(old_ref) if old_ref else None
    if ref and ref not in table:
        raise ValueError(f'speclens.json 引用的标准值不存在：{ref}')
    if not ref:
        if not before or not current:
            return None
        return dict(
            rebound=False,
            confirmable=True,
            id=before['id'],
            name=before['name'],
            raw=before['raw'],
            before=before['raw'],
            changed=True,
            reason='',
            owner=before['owner'],
            pending=[],
            updated=[],
            blocking=True,
            problem=f'规则不再对照标准值（原为 {before["raw"]}），请负责人确认',
        )
    now = table[ref]
    hits = [h for h in (current or {}).get('evidence', []) if 'value' in h]
    for h in hits:
        if h['unit'] != now['unit']:
            raise ValueError(f'标准值 {ref} 的单位与规则“{current["scope"]}”不可比')
    wrong = [h for h in hits if Decimal(h['value']) != now['value']]
    place = lambda h: dict(file=h['file'], line=h['line'], raw=h['raw'])
    rebound = bool(before) and ref != old_ref
    changed = rebound or bool(before) and not same(before, now)
    problem = ''
    if changed and not (rebound and same(before, now)) and (not now['reason'] or now['reason'] == before['reason']):
        problem = f'标准值由 {before["raw"]} 改为 {now["raw"]}，但未在 reason 中写明本次变更原因'
    elif wrong and changed:
        problem = f'标准值已由 {before["raw"]} 改为 {now["raw"]}，{len(wrong)} 份文档尚未更新'
    elif wrong:
        problem = f'{len(wrong)} 份文档与标准值 {now["raw"]} 不符'
    confirmable = rebound and not problem
    if confirmable:
        problem = f'规则改为对照另一项标准值（{old_ref} → {ref}），请负责人确认'
    return dict(
        rebound=rebound,
        confirmable=confirmable,
        id=now['id'],
        name=now['name'],
        raw=now['raw'],
        before=before['raw'] if before else None,
        changed=changed,
        reason=now['reason'],
        owner=now['owner'],
        pending=[place(h) for h in wrong],
        updated=[place(h) for h in hits if h not in wrong],
        blocking=bool(problem),
        problem=problem,
    )
