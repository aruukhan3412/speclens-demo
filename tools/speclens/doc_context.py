"""Local evidence around registered facts. This module never chooses a value."""
import re
from bisect import bisect_left

HEADING = re.compile(r'^(#{1,6})\s+(.+?)\s*#*$')
EXPIRED = re.compile(r'已终止|不再有效|不再适用|废止|失效|作废|已过时|已取消|已停用|已停售|仅供存档|'
                     r'\b(?:obsolete|deprecated|expired|withdrawn|discontinued)\b', re.I)
LIMIT = re.compile(r'仅面向|仅限|只限|只适用|仅适用|不适用|限于|旧版|旧价格|历史(?!账单)|生效|截止|截至|'
                   r'之前|年[起前]|每[名个位]?(?:日|天|月|年|项目|实例|账户|用户|团队|组织|成员|工作区|设备)|'
                   r'按.{0,16}(?:计算|计费|共享|计[。.]?$)|'
                   r'\b(?:legacy|archive[d]?|historical|only|except|excluding|before|until|effective|per|shared)\b', re.I)
PLAN = re.compile(r'[\u3400-\u9fff]{1,6}版|\b(?:free|pro|enterprise|team|paid|starter|business)\b', re.I)
CORRECTION = re.compile(r'现为|更正|修正|该上限|此上限|本套餐|增至|改为|升至|调至|调整为|降至|实际|'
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
    aliases = {'免费版': 'free', '专业版': 'pro', '企业版': 'enterprise', '团队版': 'team'}

    def named(s):
        plans = re.findall(r'免费版|专业版|企业版|团队版|\b(?:free|pro|team|enterprise)\b', s.casefold())
        return {aliases.get(plan, plan) for plan in plans}

    own, other = named(scope), named(text)
    return not (own and other and own.isdisjoint(other))


def expired(text):
    for clause in re.split(r'[，,。；;！？]', text):
        if re.search(r'密码|链接|验证码|\b(?:password|link|token)\b', clause, re.I):
            continue
        claim = re.sub(r'(?:尚未|并未|没有|未|不会|并非|不是)\s*(?:已|被)?(?:失效|废止|过时|取消|停用|终止|作废)'
                       r'|\b(?:not|never)\s+(?:yet\s+)?(?:been\s+)?(?:deprecated|obsolete|expired|withdrawn|discontinued)\b',
                       '', clause, flags=re.I)
        if EXPIRED.search(claim):
            return True
    return False


SENTENCE = re.compile(r'(?<=[。！？])|(?<=[.!?])\s+')
EXAMPLE = re.compile(r'^(?:本套餐实际)?(?:示例|举例|例如|example\b|for example\b)', re.I)


def statements(raw):
    """Keep a second plan's independent correction out of the first plan's evidence."""
    for sentence in SENTENCE.split(raw.lstrip('> ')):
        if EXAMPLE.match(sentence.strip()):
            continue
        for part in re.split(r'[，,；;]\s*(?=(?:免费版|专业版|企业版|团队版|\b(?:free|pro|enterprise|team)\b)'
                             r'[^,，；;]*(?:不变|保持|改为|增至|现为|降至|unchanged|now|increased))',
                             sentence, flags=re.I):
            yield part.strip()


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
            if expired(text) or LIMIT.search(text) or PLAN.search(text):
                result['标题', text] = n
        start, end = self.edges[i]
        # A correction can follow the registered sentence on its own line or
        # after a full stop. Never use the registered sentence as its own note.
        candidates = []
        if not self.lines[i][1].startswith('|'):
            for part in SENTENCE.split(self.lines[i][1])[1:]:
                if re.search(r'更正|修正|该上限|此上限|本套餐|\b(?:correction|this limit)\b', part, re.I) or expired(part):
                    candidates.append(('后文', line, part))
        if start:
            candidates.append(('前文', *self.lines[start-1]))
        for j in range(end+1, min(end+4, len(self.lines))):
            n, raw = self.lines[j]
            if raw.startswith(('|', '#')) or self.headings[j] != self.headings[i]:
                break
            if j > end+1 and n > self.numbers[j-1]+2:
                break
            if j > end+1 and n == self.numbers[j-1]+1 and not re.search(r'[。！？.!?]$', candidates[-1][2]):
                label, first, prefix = candidates.pop()
                raw = prefix + ' ' + raw
                n = first
            candidates.append(('后文', n, raw))
            if not re.search(r'说明|如下|更正|注[:：]|上限|(?:至|为)\s*$|[0-9]$|\b(?:note|correction)\b', raw, re.I):
                break
        for label, n, raw in candidates:
            if raw.startswith(('|', '#', '~~')):
                continue
            for text in statements(raw):
                if not text or text.startswith('~~'):
                    continue
                intro = APPLIES.search(text) or text.startswith(('注', 'Note', '仅限', '[^'))
                if label == '前文' and (not intro or re.search(r'该上限|此上限|本套餐|此处|this limit', text, re.I)):
                    continue
                if not relevant(scope, text) and not re.search(r'不适用|仅适用|only applies', text, re.I):
                    continue
                if (CORRECTION.search(text) and re.search(r'\d', text)
                        or expired(text) or LIMIT.search(text) and intro):
                    result.setdefault((label, text), n)
        return result


def changes(before, after, old, new, scope):
    previous = before.around(old['line'], scope)
    current = after.around(new['line'], scope)
    for (kind, text), line in current.items():
        if (kind, text) not in previous:
            yield dict(file=new['file'], line=line, kind=kind, text=text,
                       reference=new['line'], raw=new['raw'], removed=False)
    for kind, text in previous:
        if (kind, text) not in current and not any(k == kind and (k, t) not in previous for k, t in current):
            yield dict(file=new['file'], line=new['line'], kind=kind, text=text,
                       reference=new['line'], raw=new['raw'], removed=True)
