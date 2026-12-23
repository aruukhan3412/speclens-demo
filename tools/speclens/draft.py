"""Compile reviewed, verbatim numeric Skill evidence to a CI contract draft."""
import argparse
from decimal import Decimal
import json
from pathlib import Path
import re

import audit
import docs_ci as ci


def source(root, page, item):
    path = page['file']
    block = page['blocks'][str(item['block'])]
    quote = item['quote']
    if not quote or quote not in block or '\n' in quote or '{' in quote or quote.strip().startswith('|'):
        raise ValueError('Expected a single prose quotation in the cited block')
    occurrences = [(n, line) for n, line in ci.visible(ci.read(root, path)) if quote in line]
    if len(occurrences) != 1 or occurrences[0][1].count(quote) != 1:
        raise ValueError(f'{path}: quotation missing or ambiguous')
    if item.get('exact') is not True or item.get('binding_checked') is not True or item.get('op','eq') != 'eq':
        raise ValueError('Only reviewed exact numeric statements are eligible')
    unit = item['unit']
    if unit not in audit.SCALES and unit not in audit.WORDS:
        raise ValueError('Unknown unit')
    matches = list(re.finditer(ci.NUMBER, quote))
    if len(matches) != 1:
        raise ValueError('Review multi-number evidence manually')
    m = matches[0]
    if m.start() and quote[m.start()-1] in '-−+':
        raise ValueError('Signed values require review')
    if Decimal(m[0].replace(',', '')) != Decimal(str(item['value'])):
        raise ValueError('Value not supported by quote')
    if not re.match(r'\s*' + re.escape(unit) + r'(?![a-zA-Z])', quote[m.end():]):
        raise ValueError('Unit not supported by quote')
    template = quote[:m.start()] + '{value}' + quote[m.end():]
    candidate = dict(file=path, line=template, unit=unit)
    if ci.field(root, candidate)['line'] != occurrences[0][0]:
        raise ValueError('Template matched a different line')
    return candidate


def compile_draft(root, packet):
    pages = {p['id']:p for p in packet['pages']}
    if len(pages) != len(packet['pages']) or not packet['items']:
        raise ValueError('Provide unique pages and at least one claim')
    groups = {}
    for item in packet['items']:
        page = pages[item['page']]
        scope = item['scope']
        if page['status'] != 'full' or not {'product','plan'} <= scope.keys():
            raise ValueError('Incomplete source or scope')
        if not all(isinstance(x,str) and audit.key(x) not in audit.UNKNOWN
                   for x in [item['metric'], *scope.values()]):
            raise ValueError('Unknown metric or scope')
        scope = dict(scope, plan=audit.plan(scope['plan']))
        key = (item['metric'], tuple(sorted(scope.items())), item.get('basis',''))
        groups.setdefault(key, []).append(source(root, page, item))
    rules = []
    for key, sources in groups.items():
        metric, scope, basis = key
        if len({s['file'] for s in sources}) != len(sources):
            raise ValueError('Only one quote per document per rule')
        title = ' · '.join([metric, *(f'{k}={v}' for k,v in scope), *([basis] if basis else [])])
        rule = dict(id='fact-'+audit.fingerprint(key), scope=title, sources=sources)
        ci.validate(rule)
        if ci.check(root, rule)['state'] != 'match':
            raise ValueError(f'Conflicting evidence: {title}')
        rows = {s['file']:ci.doc_context.Page(ci.visible(ci.read(root, s['file']))) for s in sources}
        if ci.context_changes(None, ci.check(root, rule), lambda _, name: rows[name], False):
            raise ValueError(f'Unresolved context: {title}')
        rules.append(rule)
    return dict(schema=1, rules=rules)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('packet', type=Path)
    parser.add_argument('--root', type=Path, default=Path.cwd())
    parser.add_argument('--out', type=Path, default=Path('speclens.draft.json'))
    args = parser.parse_args()
    try:
        packet = json.loads(args.packet.read_text(encoding='utf8'), object_pairs_hook=ci.unique)
        result = compile_draft(args.root.resolve(), packet)
        if args.out.name.casefold() == 'speclens.json':
            raise ValueError('Write a draft, not the active contract')
        with args.out.open('x', encoding='utf8') as out:
            json.dump(result, out, indent=2, ensure_ascii=False)
    except (ArithmeticError, ValueError, KeyError, AttributeError, OSError, TypeError) as exc:
        parser.error(str(exc))
