"""Local evidence around registered facts. This module never chooses a value."""
import re
from bisect import bisect_left

HEADING = re.compile(r'^(#{1,6})\s+(.+?)\s*#*$')
EXPIRED = re.compile(r'废止|失效|作废|已过时|已取消|已停用|已停售|仅供存档|'
                     r'\b(?:obsolete|deprecated|expired|withdrawn|discontinued)\b', re.I)
LIMIT = re.compile(r'仅限|只限|只适用|仅适用|不适用|限于|旧版|旧价格|历史|生效|截止|截至|'
                   r'之前|年[起前]|每[名个位]?(?:日|天|月|年|项目|实例|账户|用户|团队|组织|成员|工作区|设备)|'
                   r'按.{0,16}(?:计算|计费|共享|计[。.]?$)|'
                   r'\b(?:legacy|archive[d]?|historical|only|except|excluding|before|until|effective|per|shared)\b', re.I)
PLAN = re.compile(r'[\u3400-\u9fff]{1,6}版|\b(?:free|pro|enterprise|team|paid|starter|business)\b', re.I)
CORRECTION = re.compile(r'更正|修正|该上限|此上限|本套餐|增至|改为|升至|调至|调整为|降至|实际|'
                        r'\b(?:correction|corrected|raised|increased|reduced|updated|now|this limit)\b', re.I)
APPLIES = re.compile(r'以下|以上|下列|上述|上表|表中|本表|适用|该条|本条|此处|说明|限于|'
                     r'\b(?:following|below|above|applies|applicable|these|this)\b', re.I)
TOPICS = (r'流量|带宽|\b(?:traffic|bandwidth|transfer)\b',
          r'磁盘|存储|空间|\b(?:storage|disk)\b',
          r'备份|保留|\b(?:backup|retention)\b',
          r'价格|费用|月费|\b(?:pricing|price|fees?)\b')


def relevant(scope, text):
    """Avoid attaching a traffic note to storage or another plan's table cell."""
    matches = lambda pat, s: re.search(pat, s, re.I)
    ours = {p for p in TOPICS if matches(p, scope)}
    theirs = {p for p in TOPICS if matches(p, text)}
    if ours and theirs and not ours & theirs:
        return False
    plans = r'免费版|专业版|企业版|团队版|\b(?:free|pro|team|enterprise)\b'
    named = lambda s: set(re.findall(plans, s.casefold()))
    return not (named(scope) and named(text) and named(scope).isdisjoint(named(text)))


class Page:
    """Index nonempty visible lines once. Table rows share their outer notes."""
    def __init__(self, visible_lines):
        self.lines = [(n, t) for n, t in visible_lines if t]
        self.numbers = [n for n, _ in self.lines]
        self.headings = {}
        self.edges = {}
        stack = {}
        for i, (n, text) in enumerate(self.lines):
            match = HEADING.match(text)
            underline = (i + 1 < len(self.lines) and self.numbers[i+1] == n+1
                         and re.fullmatch(r'=+|-+', self.lines[i+1][1]))
            if match or underline:
                level = len(match[1]) if match else (1 if underline[0].startswith('=') else 2)
                stack = {k: v for k, v in stack.items() if k < level}
                stack[level] = (n, match[2] if match else text)
            self.headings[i] = tuple(stack.values())
        start = 0
        while start < len(self.lines):
            end = start
            if self.lines[start][1].startswith('|'):
                while (end + 1 < len(self.lines) and self.lines[end+1][1].startswith('|')
                       and self.numbers[end+1] == self.numbers[end]+1):
                    end += 1
            for i in range(start, end+1):
                self.edges[i] = (start, end)
            start = end+1

    def around(self, line, scope):
        i = bisect_left(self.numbers, line)
        if i == len(self.lines) or self.numbers[i] != line:
            return {}
        result = {}
        for n, text in self.headings[i]:
            if EXPIRED.search(text) or LIMIT.search(text) or PLAN.search(text):
                result['标题', text] = n
        start, end = self.edges[i]
        for label, j in [('前文', start-1), ('后文', end+1)]:
            if not 0 <= j < len(self.lines):
                continue
            n, raw = self.lines[j]
            if raw.startswith(('|', '#', '~~')):
                continue
            for text in re.split(r'(?<=[。！？])|(?<=[.!?])\s+', raw.lstrip('> ')):
                text = text.strip()
                if not text or text.startswith('~~'):
                    continue
                intro = APPLIES.search(text) or text.startswith(('注', 'Note', '仅限', '[^'))
                if label == '前文' and (not intro or text.startswith(('此处','该上限','本套餐'))):
                    continue
                if not relevant(scope, text) and not re.search(r'不适用|仅适用|only applies', text, re.I):
                    continue
                if (CORRECTION.search(text) and re.search(r'\d', text)
                        or EXPIRED.search(text) or LIMIT.search(text) and intro):
                    result[label, text] = n
        return result


def changes(before, after, old, new, scope):
    previous = before.around(old['line'], scope)
    current = after.around(new['line'], scope)
    for (kind, text), line in current.items():
        if (kind, text) not in previous:
            yield dict(file=new['file'], line=line, kind=kind, text=text,
                       reference=new['line'], raw=new['raw'], removed=False)
    for kind, text in previous:
        if (kind, text) not in current and not any(k == kind for k, _ in current):
            yield dict(file=new['file'], line=new['line'], kind=kind, text=text,
                       reference=new['line'], raw=new['raw'], removed=True)
