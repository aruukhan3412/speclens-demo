"""Local evidence around registered facts. This module never chooses a value."""

import re
from bisect import bisect_left

HEADING = re.compile(r'^(#{1,6})\s+(.+?)\s*#*$')
EXPIRED = re.compile(
    r'已撤销|不再生效|不再执行|已终止|不再有效|不再适用|废止|失效|作废|已过时|已取消|已停用|已停售|仅供存档|'
    r'\b(?:obsolete|deprecated|expired|withdrawn|discontinued)\b',
    re.I,
)
LIMIT = re.compile(
    r'仅面向|仅限|只限|只适用|仅适用|不适用|限于|旧版|旧价格|历史(?!账单)|生效|截止|截至|'
    r'之前|年[起前]|每[名个位]?(?:日|天|月|年|项目|实例|账户|用户|团队|组织|成员|工作区|设备)|'
    r'按.{0,16}(?:计算|计费|共享|计[。.]?$)|'
    r'\b(?:legacy|archive[d]?|historical|only|except|excluding|before|until|effective|per|shared)\b',
    re.I,
)
PLAN = re.compile(r'[\u3400-\u9fff]{1,6}版|\b(?:free|pro|enterprise|team|paid|starter|business)\b', re.I)
CORRECTION = re.compile(
    r'现为|目前为|新上限|更新为|上调为|下调为|更正|修正|该上限|此上限|本套餐|增至|改为|升至|调至|调整为|降至|实际|'
    r'\b(?:correction|corrected|raised|increased|reduced|lowered|updated|now|this limit|(?:changed|extended|cut|set) to)\b',
    re.I,
)
APPLIES = re.compile(
    r'以下|以上|下列|上述|上表|表中|本表|适用|该条|本条|此处|说明|限于|'
    r'\b(?:following|below|above|applies|applicable|these|this)\b',
    re.I,
)
TOPICS = (
    r'流量|带宽|\b(?:traffic|bandwidth|transfer)\b',
    r'磁盘|存储|空间|\b(?:storage|disk)\b',
    r'备份|保留|\b(?:backup|retention)\b',
    r'价格|费用|月费|\b(?:pricing|price|fees?)\b',
)


def explicit_match(scope, text):
    if not topics(scope) & topics(text):
        return False
    return any(
        re.search(p, scope, re.I) and re.search(p, text, re.I)
        for p in (r'专业版|\bpro\b', r'免费版|\bfree\b', r'企业版|\benterprise\b', r'团队版|\bteam\b')
    )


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
    for clause in re.split(r'[，,。；;！？：:]', text):
        if re.search(r'密码|链接|验证码|\b(?:password|link|token)\b', clause, re.I):
            continue
        claim = re.sub(
            r'(?:尚未|并未|没有|未|不会|并非|不是)\s*(?:已|被)?(?:失效|废止|过时|取消|停用|终止|作废)'
            r'|\b(?:not|never)\s+(?:yet\s+)?(?:been\s+)?(?:deprecated|obsolete|expired|withdrawn|discontinued)\b',
            '',
            clause,
            flags=re.I,
        )
        if EXPIRED.search(claim):
            return True
    return False


SENTENCE = re.compile(r'(?<=[。！？])|(?<=[.!?])\s+')
EXAMPLE = re.compile(r'^(?:本套餐实际)?(?:示例|举例|例如|example\b|for example\b)', re.I)


# A number belongs to a particular measure, not just to a physical unit.
NON_POLICY = re.compile(
    r'示例|例如|举例|假设|若|如果|请勿|未改为|未更新为|并非|已使用|已用|用量|使用了|余额|还剩|剩余|可用空间|附赠|赠送|'
    r'可存储|个文件|单个文件|未提升|未调整|未增加|'
    r'\b(?:example|hypothetical|used|usage|remaining|suppose|if|not|bonus)\b',
    re.I,
)
SUBJECT = re.compile(
    r'条款|规则|本条|该条|此条|上限|额度|限制|套餐|本表|上表|此处|'
    r'\b(?:policy|limit|rule|quota|plan)\b',
    re.I,
)
ASSERTION = re.compile(
    r'当前上限|实际上限|最大磁盘|(?:磁盘|存储|流量)(?:上限|限额|额度)|每月流量|'
    r'\b(?:storage|disk|traffic|retention)\b.{0,30}\b(?:limit|capped|quota|is)\b',
    re.I,
)


def topics(text):
    return {p for p in TOPICS if re.search(p, text, re.I)}


# "自 2031 年 1 月 1 日起，上限调整为 …" dates everything that follows in the sentence.
DATED = re.compile(
    r'(?:20\d\d\s*年|20\d\d-\d\d-\d\d)[^，,]{0,12}(?:起|开始|后)$|'
    r'^(?:effective|starting|from|as of|beginning)\b[^，]{0,20}\b20\d\d(?:-\d\d-\d\d)?$',
    re.I,
)


def statements(raw, scope):
    """Only inherit the topic, plan and starting date inside one coordinated sentence."""
    for sentence in SENTENCE.split(raw.lstrip('> ')):
        if EXAMPLE.match(sentence.strip()) or '示例' in sentence.replace('并非示例', ''):
            continue
        subject = plan = dated = ''
        for part in re.split(r'[；;]|[，,](?!\d|\s*(?:20\d\d\b|每|按|per\b|仅限|只限|仅适用))', sentence):
            part = part.strip()
            if not part or part.startswith('~~'):
                continue
            if DATED.search(part):
                dated = part + '，'
                continue
            if topics(part):
                subject = part
            if PLAN.search(part):
                plan = part
            if NON_POLICY.search(part.replace('并非示例', '')) and not expired(part):
                continue
            if re.search(r'仅适用|不适用|only applies', part, re.I):
                yield dated + part
                continue
            if subject and topics(scope) and not topics(subject) & topics(scope):
                continue
            if not relevant(scope, part):
                continue
            if plan and not PLAN.search(part):
                names = ' '.join(PLAN.findall(plan))
                if not relevant(scope, names):
                    continue
            yield dated + part


def policy_expiry(text):
    return expired(text) and (SUBJECT.search(text) or topics(text) or re.search(r'免费版|专业版|企业版|团队版', text))


def assertion(text):
    return bool((CORRECTION.search(text) or ASSERTION.search(text)) and re.search(r'\d|[一二三四五六七八九十百]', text))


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
            underline = (
                i + 1 < len(self.lines)
                and self.numbers[i + 1] == n + 1
                and re.fullmatch(r'=+|-+', self.lines[i + 1][1])
            )
            if match or underline:
                level = len(match[1]) if match else (1 if underline[0].startswith('=') else 2)
                stack = {k: v for k, v in stack.items() if k < level}
                stack[level] = (n, match[2] if match else text)
            self.headings[i] = tuple(stack.values())
        start = 0
        while start < len(self.lines):
            end = start
            if self.lines[start][1].startswith('|'):
                while (
                    end + 1 < len(self.lines)
                    and self.lines[end + 1][1].startswith('|')
                    and self.numbers[end + 1] == self.numbers[end] + 1
                ):
                    end += 1
            for i in range(start, end + 1):
                self.edges[i] = (start, end)
            start = end + 1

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
                if assertion(part) or expired(part):
                    candidates.append(('后文', line, part))
        if start:
            candidates.append(('前文', *self.lines[start - 1]))
        for j in range(end + 1, min(end + 4, len(self.lines))):
            n, raw = self.lines[j]
            if raw.startswith(('|', '#')) or self.headings[j] != self.headings[i]:
                break
            if j > end + 1 and n > self.numbers[j - 1] + 2:
                break
            if (
                j > end + 1
                and n == self.numbers[j - 1] + 1
                and re.search(r'(?:至|为|[:：]|\d|\*|to)\s*$', candidates[-1][2])
            ):
                label, first, prefix = candidates.pop()
                raw = prefix + ' ' + raw
                n = first
            candidates.append(('后文', n, raw))
        for label, n, raw in candidates:
            if raw.startswith(('|', '#', '~~')):
                continue
            for text in statements(raw, scope):
                if not text or text.startswith('~~'):
                    continue
                intro = APPLIES.search(text) or text.startswith(('注', 'Note', '仅限', '[^'))
                if label == '前文' and (not intro or re.search(r'该上限|此上限|本套餐|此处|this limit', text, re.I)):
                    continue
                claim = assertion(text)
                if label == '前文' and not re.search(r'以下|下列|below|following|适用', text, re.I):
                    continue
                if (
                    raw.startswith(('注', 'Note'))
                    and not topics(raw)
                    and not SUBJECT.search(raw)
                    and not LIMIT.search(text)
                    and not (assertion(text) and not self.lines[i][1].startswith('|'))
                ):
                    continue
                if claim or policy_expiry(text) or LIMIT.search(text) and intro:
                    result.setdefault((label, text), n)
        return result


def changes(before, after, old, new, scope):
    previous = before.around(old['line'], scope) if old else {}
    current = after.around(new['line'], scope)
    for (kind, text), line in current.items():
        seen = (kind, text) in previous
        if seen and not (assertion(text) or policy_expiry(text) or kind == '标题' and expired(text)):
            continue
        yield dict(
            file=new['file'],
            line=line,
            kind=kind,
            text=text,
            reference=new['line'],
            raw=new['raw'],
            removed=False,
            lifecycle='persistent' if seen else 'introduced' if old else 'observed',
        )
    for kind, text in previous:
        if (kind, text) not in current and not any(k == kind and (k, t) not in previous for k, t in current):
            yield dict(
                file=new['file'],
                line=new['line'],
                kind=kind,
                text=text,
                reference=new['line'],
                raw=new['raw'],
                removed=True,
                lifecycle='removed',
            )
