"""Load and validate speclens.json and policies.json."""

import json
import re

import policy
from documents import UNIT_WORD, clean, core, page_lines, read, relative_path, unique, variables
from units import WORDS, measure, multiplier

TYPES = dict(
    top={'schema', 'rules', 'scan', 'mode', 'note', 'approvals', 'ignore', 'plans', 'variables'},
    rule={'id', 'scope', 'sources', 'watch', 'ignore', 'replaces', 'note', 'policy', 'terms', 'trial'},
    source={'file', 'line', 'unit', 'values', 'column', 'note', 'after'},
)


def entries(data, key, fields):
    """approvals and ignore are lists of small records in which every field is required text."""
    items = data.get(key, [])
    if not isinstance(items, list):
        raise ValueError(f'{key} must be a list')
    for x in items:
        if (
            not isinstance(x, dict)
            or set(x) != fields
            or any(not isinstance(v, str) or not v.strip() for v in x.values())
        ):
            raise ValueError(f'{key}: each entry needs exactly {", ".join(sorted(fields))}, all non-empty text')
    return items


def word_list(value, where):
    if not isinstance(value, list) or not value or any(not isinstance(w, str) or len(w.strip()) < 2 for w in value):
        raise ValueError(f'{where} must be a list of words with two or more characters')
    return value


def plan_names(value):
    if not isinstance(value, dict):
        raise ValueError('plans must map each plan to a list of its names')
    return {k: word_list(v, f'plans.{k}') for k, v in value.items()}


def settings(root):
    """Project settings that are not rules: extra folders to scan, confirmed exceptions, ignored lines."""
    data = json.loads(read(root, 'speclens.json'), object_pairs_hook=unique)
    return dict(
        scan=data.get('scan', []),
        mode=data.get('mode', 'standard'),
        variables=data.get('variables', {}),
        plans=plan_names(data.get('plans', {})),
        approvals=entries(data, 'approvals', {'rule', 'reason'}),
        ignore=entries(data, 'ignore', {'file', 'text', 'reason'}),
    )


def known(item, kind):
    extra = set(item) - TYPES[kind]
    if extra:
        raise ValueError(
            f'Unknown field {", ".join(sorted(map(repr, extra)))}; allowed: {", ".join(sorted(TYPES[kind]))}'
        )


def policies(root):
    return (
        policy.load(read(root, policy.FILE))
        if (root / policy.FILE).exists() or (root / policy.FILE).is_symlink()
        else {}
    )


def trial(root, base=None):
    """Report without blocking. A change cannot switch this on for itself: the earlier version must allow it too."""
    mode = lambda r: json.loads(read(r, 'speclens.json')).get('mode') == 'trial'
    return mode(root) and (not base or not (base / 'speclens.json').is_file() or mode(base))


def contracts(root):
    data = json.loads(read(root, 'speclens.json'), object_pairs_hook=unique)
    known(data, 'top')
    if data.get('mode', 'standard') not in ('standard', 'strict', 'trial'):
        raise ValueError('mode must be standard, strict or trial')
    if (
        type(data['schema']) is not int
        or data['schema'] != 1
        or not isinstance(data['rules'], list)
        or not data['rules']
    ):
        raise ValueError('Expected schema 1 and rules')
    scan = data.get('scan', [])
    if not isinstance(scan, list) or any(not isinstance(g, str) or g.startswith('/') or '..' in g for g in scan):
        raise ValueError('scan must be a list of relative patterns such as docs/**/*.md')
    settings(root)
    variables(root)
    result = {}
    for rule in data['rules']:
        k = rule.get('id')
        if not isinstance(k, str) or not re.fullmatch('[a-z][a-z0-9_-]{0,63}', k) or k in result:
            raise ValueError('Bad or duplicate rule id: ' + repr(k))
        try:
            validate(rule)
        except KeyError as err:
            raise ValueError(f'Rule {k}: missing field {err}') from None
        except ValueError as err:
            raise ValueError(f'Rule {k}: {err}') from None
        if rule.get('watch') and not scan:
            raise ValueError(f'Rule {k}: watch needs a top-level scan list')
        result[k] = dict(rule, scan=scan) if rule.get('watch') else rule
    if data.get('mode') == 'strict':
        result = {k: dict(r, strict=True) for k, r in result.items()}
    return result


def validate(rule):
    known({k: v for k, v in rule.items() if k not in ('scan', 'strict')}, 'rule')
    if not isinstance(rule['scope'], str) or not rule['scope'].strip():
        raise ValueError('Specify the scope')
    if not isinstance(rule['sources'], list) or len(set(s['file'] for s in rule['sources'])) < (
        1 if rule.get('policy') else 2
    ):
        raise ValueError('Specify two or more files, or link one file to a policy')
    if not isinstance(rule.get('trial', False), bool):
        raise ValueError('trial must be true or false')
    if 'policy' in rule and (not isinstance(rule['policy'], str) or not rule['policy']):
        raise ValueError('policy must be the id of an entry in policies.json')
    kinds = {}
    for s in rule['sources']:
        known(s, 'source')
        relative_path(s['file'])
        if not isinstance(s.get('column', ''), str):
            raise ValueError(s['file'] + ': column must be the text of a table heading')
        anchors(s)
        for line in templates(s):
            if line.count('{value}') != 1 or len(line) > 1000 or not line.replace('{value}', '').strip():
                raise ValueError(s['file'] + ': each line needs one {value} and fixed context')
            if s.get('values') is None:
                # The words next to the number must agree with the declared unit.
                seen = UNIT_WORD.match(line.split('{value}')[1])
                if seen and WORDS.get(seen[1], seen[1]) != unit_of(s):
                    raise ValueError(f'{s["file"]}: text says {seen[1]!r} but unit is {s["unit"]!r}')
        if s.get('values') is None and len({multiplier(core(x).split('{value}')[1])[0] for x in templates(s)}) > 1:
            raise ValueError(s['file'] + ': the lines of one source must use the same multiplier')
        base = 'enum' if s.get('values') is not None else measure(unit_of(s))[0]
        kinds[s['file']] = base
    if len(set(kinds.values())) > 1:
        raise ValueError('Units cannot be compared: ' + ', '.join(f'{f}={u}' for f, u in kinds.items()))
    if 'terms' in rule:
        word_list(rule['terms'], 'terms')
    for group in rule.get('watch', []):
        if not isinstance(group, list) or not group or any(not isinstance(w, str) or not w.strip() for w in group):
            raise ValueError('watch must be a list of keyword lists')


def templates(s):
    line = s['line']
    lines = line if isinstance(line, list) else [line]
    if not lines or any(not isinstance(x, str) for x in lines):
        raise ValueError('line must be text or a list of texts')
    return lines


def anchors(s):
    after = s.get('after', [])
    after = [after] if isinstance(after, str) else after
    if not isinstance(after, list) or any(not isinstance(x, str) or not x.strip() for x in after):
        raise ValueError(s['file'] + ': after must be text or a list of texts')
    return after


def source_lines(root, s):
    """The part of a page that a source may read: all of it, or what follows its `after` lines.

    The first anchor must be unique. Each further one is looked for below the one before it."""
    lines = page_lines(root, s['file'])
    for i, text in enumerate(anchors(s)):
        at = [k for k, (_, t) in enumerate(lines) if clean(text) in t]
        if not at:
            raise ValueError(f'No line matches the rule: 未找到定位文字“{text}”')
        if len(at) > 1 and not i:
            raise ValueError(f'定位文字“{text}”出现多次，请改用唯一的文字')
        lines = lines[at[0] + 1 :]
    return lines


def unit_of(s):
    unit = s['unit']
    if not isinstance(unit, str) or not unit.strip():
        raise ValueError('Missing explicit unit')
    return WORDS.get(unit, unit)
