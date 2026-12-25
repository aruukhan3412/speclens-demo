"""Read Markdown pages and split them into the lines a reader can see."""

import html
import json
import re
from functools import lru_cache
from pathlib import Path

from units import FACTORS, WORDS

PATH = re.compile(r'[^\x00-\x1f\x7f`|<>\\:*?"\u202a-\u202e\u2066-\u2069]+')


DOCS = ('.md', '.mdx', '.markdown', '.txt')
# Read line by line, and only where a rule names the file. They are never searched for other statements.
CODE = {
    **dict.fromkeys(
        ('.ts', '.tsx', '.js', '.jsx', '.mjs', '.cjs', '.vue', '.svelte', '.astro'), ('//', '/*', '{/*', '<!--')
    ),
    **dict.fromkeys(('.html', '.htm'), ('<!--',)),
    **dict.fromkeys(('.yml', '.yaml', '.toml'), ('#',)),
    **dict.fromkeys(('.json', '.rst', '.adoc', '.svg'), ()),
}
CLOSING = {'/*': '*/', '{/*': '*/}', '<!--': '-->'}


NUMBER = r'(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?'


UNIT_WORD = re.compile(r'\s*(' + '|'.join(sorted({*FACTORS, *WORDS}, key=len, reverse=True)) + r')(?![a-zA-Z])')


class Unreadable(ValueError):
    """A registered page exists but cannot be read, so nothing may be said about it."""


VARIABLE = re.compile(r'\{\{?\s*([A-Za-z_]\w*)((?:\.\w+|\[["\']?\w+["\']?\])+)\s*\}?\}')


def variables(root):
    """JSON files that documents quote from, as named under `variables` in speclens.json."""
    path = root / 'speclens.json'
    if not path.is_file() or path.is_symlink() or path.stat().st_size > 2000000:
        return {}
    text = path.read_text(encoding='utf-8-sig')
    names = json.loads(text).get('variables', {}) if '"variables"' in text else {}
    if not isinstance(names, dict) or any(not isinstance(v, str) or not v.endswith('.json') for v in names.values()):
        raise ValueError('variables must map a name to a relative JSON file')
    out = {}
    for name, file in names.items():
        try:
            out[name] = json.loads(read(root, file))
        except json.JSONDecodeError as err:
            raise ValueError(f'variables.{name}: {file}: {err}') from None
    return out


def expand(text, values):
    """Write the value of {limits.pro.disk} where the page quotes it. An unknown name stays as it is."""

    def value(m):
        at = values.get(m[1])
        for part in re.findall(r'\w+', m[2]):
            if isinstance(at, dict) and part in at:
                at = at[part]
            elif isinstance(at, list) and part.isdigit() and int(part) < len(at):
                at = at[int(part)]
            else:
                return m[0]
        plain = isinstance(at, (str, int, float)) and not isinstance(at, bool) and len(str(at)) <= 200
        return ' '.join(str(at).split()) if plain else m[0]

    return VARIABLE.sub(value, text)


def relative_path(relative):
    if not isinstance(relative, str) or not PATH.fullmatch(relative):
        raise ValueError('Invalid relative path: ' + repr(relative))
    path = Path(relative)
    if path.as_posix() != relative:
        raise ValueError('Write the path in its plain form: ' + path.as_posix())
    if path.is_absolute() or '..' in path.parts or path.suffix.lower() not in {*DOCS, *CODE}:
        raise ValueError('Unsupported file type or path: ' + relative + '. Supported: ' + ' '.join((*DOCS, *CODE)))
    return path


def read(root, relative):
    path = relative_path(relative)
    p = root
    for part in path.parts:
        p = p / part
        if p.is_symlink():
            raise ValueError('Linked paths are not allowed')
    if not p.is_file():
        raise ValueError('Missing input: ' + str(relative))
    if p.stat().st_size > 2000000:
        raise Unreadable(f'{relative} 超过 2 MB，无法检查')
    try:
        text = p.read_text(encoding='utf-8-sig')
    except UnicodeDecodeError:
        raise Unreadable(f'{relative} 不是 UTF-8 编码，无法读取') from None
    if path.suffix.lower() in DOCS and '{' in text and (values := variables(root)):
        text = expand(text, values)
    return text


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError('Duplicate JSON property')
    return dict(pairs)


WIDE = {
    **{c: c - 0xFEE0 for r in ((0xFF10, 0xFF1A), (0xFF21, 0xFF3B), (0xFF41, 0xFF5B)) for c in range(*r)},
    0xFF0E: '.',
    0x3000: ' ',
}


STRUCK = re.compile(r'<(del|s|strike)>[^<]{0,2000}(?:<(?!/?\1>)[^<]{0,2000}){0,20}</\1>', re.I)
INVISIBLE = dict.fromkeys(map(ord, '\u00ad\u200b\u200c\u200d\u2060\ufeff\u200e\u200f\u202a\u202b\u202c\u202d\u202e'))
ENTITY = re.compile(r'&(?:#\d{1,7}|#[xX][0-9a-fA-F]{1,6}|[A-Za-z][A-Za-z0-9]{1,30});')


def entity(m):
    """&nbsp; and &#54; as the reader sees them. Characters with a meaning in Markdown stay encoded."""
    out = html.unescape(m[0])
    return m[0] if set(out) & set('<>|`*~#[]{}\\&\n\r') else out


@lru_cache(maxsize=200000)
def clean(s):
    if '&' in s:
        s = ENTITY.sub(entity, s)
    s = s.translate(INVISIBLE)
    return ' '.join(s.translate(WIDE).split())


def visible(text):
    """Yield (line number, text), leaving out code blocks and HTML or MDX comments."""
    fence = closing = ''
    blank, in_list, code, room = True, False, False, 0
    head = re.match(r'---\s*\n.*?\n---\s*(?:\n|$)', text, re.S)
    skip = head[0].count('\n') if head else 0
    for n, line in enumerate(text.splitlines(), 1):
        if n <= skip:
            continue  # page settings, not text
        t = clean(line)
        if not fence and not closing:
            wide = line.expandtabs(4)
            indent = len(wide) - len(wide.lstrip())
            mark = re.match(r'\s*(?:[-*+]|\d+[.)])\s+', wide)
            if in_list and t and not mark and (blank or code) and indent >= room + 4:
                code = True
                blank = False
                continue
            if mark:
                room = len(mark[0])
            deep = len(wide) - len(wide.lstrip()) >= 4
            code = bool(t) and deep and (blank or code) and not in_list or code and not t
            if t and not deep:
                in_list = bool(re.match(r'(?:[-*+]|\d+[.)])\s', t))
            blank = not t
            if code or blank:
                if blank:
                    yield n, ''
                continue
        if fence:
            if t.startswith(fence) and not t.strip(fence[0]):
                fence = ''
            continue
        kept = ''
        while t:
            if closing:
                _, found, t = t.partition(closing)
                if found:
                    closing = ''
                continue
            start = re.search(r'<!--|\{/\*|<pre\b[^>]*>', t, re.I)
            if not start:
                kept += t
                break
            kept += t[: start.start()]
            closing = '-->' if start[0] == '<!--' else '*/}' if start[0] == '{/*' else '</pre>'
            t = t[start.end() :]
        if '</' in kept:
            kept = STRUCK.sub(' ', kept)
        kept = clean(re.sub(r'~~.+?~~', ' ', kept))
        m = re.match(r'^`{3,}|^~{3,}', kept)
        if m:
            fence = m[0]
        elif kept:
            yield n, kept


def code_lines(text, comments):
    """Lines of a source file without its comments. A comment inside a line stays part of that line."""
    closing = ''
    for n, line in enumerate(text.splitlines(), 1):
        t = clean(line)
        if closing:
            _, found, t = t.partition(closing)
            if not found:
                continue
            closing, t = '', t.strip()
        start = next((c for c in sorted(comments, key=len, reverse=True) if t.startswith(c)), None)
        if start in CLOSING:
            rest = t[len(start) :]
            if CLOSING[start] in rest:
                t = rest.partition(CLOSING[start])[2].strip()
            else:
                closing = CLOSING[start]
                continue
        elif start:
            continue
        if t:
            yield n, t


def page_lines(root, name):
    """(line number, text) of everything a registered page states."""
    suffix = Path(name).suffix.lower()
    return list(code_lines(read(root, name), CODE[suffix]) if suffix in CODE else visible(read(root, name)))


def paragraphs(lines):
    """Join soft-wrapped lines, so a sentence split over two lines still matches.

    A page without empty lines is cut between sentences, to keep the time in proportion to its length."""
    out = []
    joined = False
    for n, t in lines:
        starts = re.match(r'(?:[-*+>]|#{1,6}|\d+[.)])\s|\|', t)
        size = len(out[-1][1]) if out else 0
        if size > 3000 or size > 1000 and out[-1][1].endswith(('。', '.', '！', '？', '!', '?')):
            joined = False
        if t and joined and not starts:
            first, text = out[-1]
            gap = '' if ord(text[-1]) > 0x2E7F and ord(t[0]) > 0x2E7F else ' '
            out[-1] = (first, text + gap + t)
        elif t:
            out.append((n, t))
        joined = bool(t) and not t.startswith(('#', '|'))
    return out


def pin(root, name, n, raw):
    """The line that really holds the number, when a sentence is wrapped over several lines."""
    number = re.search(NUMBER, raw)
    lines = [t.translate(WIDE) for t in read(root, name).splitlines()[n - 1 : n + 9]]
    if not number or not lines or number[0] in lines[0]:
        return n
    for i, t in enumerate(lines):
        if i and not t.strip():
            break
        if number[0] in t:
            return n + i
    return n


@lru_cache(maxsize=200000)
def core(t):
    """Drop list, quote, heading and bold markers and the closing full stop. Struck-out text stays marked."""
    t = re.sub(r'\*+(?=\S)|(?<=\S)\*+|__|`', '', t)
    return re.sub(r'[.。]$', '', re.sub(r'^(?:(?:[-*+>]|#{1,6}|\d+[.)])\s+)+', '', clean(t))).strip()


def pieces(t):
    return [core(x) for x in re.split(r'(?<=[.!?])\s+|(?<=[。！？])', t) if x.strip()]


def headings(raw):
    """Line number of every table row -> the heading cells of its table."""
    out, head, block = {}, None, []
    for n, t in raw + [(0, '')]:
        if t.startswith('|'):
            block.append((n, t))
            continue
        if len(block) > 2 and re.fullmatch(r'[|\s:-]+', block[1][1]):
            head = [clean(core(c)).casefold() for c in cells_of(block[0][1])]
            out.update({k: head for k, _ in block[2:]})
        block = []
    return out


def cells_of(t):
    return re.split(r'(?<!\\)\|', t) if t.startswith('|') else None
