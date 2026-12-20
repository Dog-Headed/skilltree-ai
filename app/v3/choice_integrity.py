"""Admission checks for newly generated option questions only.

A model's per-option verdicts are an internal consistency check, not proof
of correctness. Recompute explicit, unambiguous scalar comparisons locally.
Never rewrite frozen keys or infer a repair from a learner's response.
"""
import operator
import re
from fractions import Fraction
from unicodedata import normalize

_NUMBER = r'[+-]?(?:[0-9]{1,18}(?:\.[0-9]{1,12})?|\.[0-9]{1,12})'
_UNITS = {'': ('scalar', 1), 'Hz': ('Hz', 1), '赫兹': ('Hz', 1),
          'kHz': ('Hz', 1000), '千赫兹': ('Hz', 1000), 'MHz': ('Hz', 1000000),
          '兆赫兹': ('Hz', 1000000), 'ms': ('s', Fraction(1, 1000)),
          's': ('s', 1), '秒': ('s', 1), '毫秒': ('s', Fraction(1, 1000)),
          '米': ('m', 1), 'm': ('m', 1), 'cm': ('m', Fraction(1, 100)),
          '厘米': ('m', Fraction(1, 100)), '%': ('%', 1)}
_UNIT = '(?:' + '|'.join(sorted(filter(bool, _UNITS), key=len, reverse=True)) + ')?'
_VALUE = re.compile(rf'({_NUMBER})\s*({_UNIT})')
_OPERATORS = {
    '不小于': operator.ge, '大于等于': operator.ge, '大于或等于': operator.ge,
    '至少为': operator.ge, '不低于': operator.ge, '>=': operator.ge, '≥': operator.ge,
    '不大于': operator.le, '小于等于': operator.le, '小于或等于': operator.le,
    '不高于': operator.le, '至多为': operator.le, '<=': operator.le, '≤': operator.le,
    '严格大于': operator.gt, '大于': operator.gt, '超过': operator.gt, '>': operator.gt,
    '严格小于': operator.lt, '小于': operator.lt, '低于': operator.lt, '<': operator.lt,
}
_COMPARE = re.compile('|'.join(map(re.escape, sorted(_OPERATORS, key=len, reverse=True))))
_REQUEST = re.compile(
    r'(?:请|并|再|然后|同时|还需|需要|要求|并且|后|[。；;，,])\s*'
    r'(?:(?:请|简要|简短|用自己的话|说明理由后)?(?:依据|根据)[^。；;，,]{1,64})?'
    r'(?:请|简要|简短|用自己的话)?(?:解释(?!了)|说明(?!了)|给出理由|写出|写下|阐述|论述|简述|证明|列出步骤)'
    r'|(?:并|再|请)\s*(?:用|以)[^。；;]{1,20}(?:解释|说明|作答|写出)'
    r'|\b(?:explain why|justify your (?:answer|choice)|show your work)\b', re.I)
_PLURAL = re.compile(r'多选题?|哪些|哪几(?:个|项|句|种)|选出(?:所有|全部|两(?:项|个|句)|[2-6]项)|可选多项|select all that apply', re.I)
_SINGULAR = re.compile(r'单选题?|只选一|哪一(?:个|项|句|种)|仅选一|choose (?:one|a single)\b', re.I)
_BOTH = re.compile(r'(?:同时|既要|分别|一组|一对|各一).{0,30}(?:肯定句?.{0,12}否定句?|否定句?.{0,12}肯定句?)')


def _value(match):
    number, unit = match.groups()
    dimension, scale = _UNITS[unit]
    return dimension, Fraction(number) * scale


def _threshold(prompt):
    """Only a single explicit bound, optionally scaled by one bound symbol."""
    matches = list(_COMPARE.finditer(prompt))
    if len(matches) != 1 or re.search(
            r'不满足|不符合|不能|不可以|不应|错误|至少有|最多|最小|最大|最低|最高的|最接近|除外|之外|以下哪项不', prompt):
        return None
    match = matches[0]
    if prompt[:match.start()].endswith(('不', '未', '非')):
        return None
    expr = prompt[match.end():].strip()
    expr = re.split(r'[。?？,，;；!！\n]|(?<!\d)\.|\.(?!\d)', expr, maxsplit=1)[0].strip()
    expr = re.sub(r'(?:的(?:选项|数值|数|值|有|是)|即可|才符合要求)$', '', expr).strip()
    literal = _VALUE.fullmatch(expr)
    if literal:
        return _OPERATORS[match.group()], _value(literal)
    product = re.fullmatch(rf'({_NUMBER})\s*(?:[×*·x]\s*)?([A-Za-z])', expr)
    if product:
        factor, symbol = product.groups()
        definitions = list(re.finditer(
            rf'(?<![A-Za-z]){symbol}\s*=\s*{_VALUE.pattern}(?=\s*(?:[。?？,，;；!！\n)]|$))', prompt))
        if len(definitions) == 1:
            dim, value = _value(definitions[0])
            return _OPERATORS[match.group()], (dim, Fraction(factor) * value)
    factors = re.fullmatch(rf'({_NUMBER})\s*[×*·x]\s*({_VALUE.pattern})', expr)
    if factors:
        dim, value = _value(_VALUE.fullmatch(factors[2]))
        return _OPERATORS[match.group()], (dim, Fraction(factors[1]) * value)
    return None


def validate_choice_task(prompt, options, indices, *, multiple=False):
    original = prompt
    prompt = normalize('NFKC', prompt).replace('−', '-').strip()
    if _REQUEST.search(prompt):
        raise ValueError('作答控件仅能选择，不能另要求解释、写作或证明。把理由放入备选项。')
    blanks = re.findall(r'_{3,}|(?<![A-Za-z0-9_])\(\s*\)', prompt)
    if blanks and (multiple or blanks != ['___'] or not re.search(r'(?<!_)___(?!_)', original)):
        raise ValueError('一个单选空位只用一个 ___，多选不得留空')
    if not blanks and re.search(r'填空|填入空白|补全空格',prompt):
        raise ValueError('填空题须明确标出一个 ___')
    if not options or not indices or not all(1 <= i <= len(options) for i in indices):
        raise ValueError('缺少有效选项或答案')
    parsed = [_VALUE.fullmatch(normalize('NFKC', s).replace('−', '-').strip()) for s in options]
    if all(parsed):
        quantities = [_value(m) for m in parsed]
        if len(set(quantities)) != len(options):
            raise ValueError('存在数值和单位换算后等价的备选项')
        bound = _threshold(prompt)
        if bound:
            compare, (dim, cutoff) = bound
            if all(d == dim for d, _ in quantities):
                expected = {i for i, (_, n) in enumerate(quantities, 1) if compare(n, cutoff)}
                if expected != set(indices):
                    raise ValueError('按题干不等式逐项计算的可选集合与答案不符。保持题型，重新生成选项和答案。')
    if (multiple and _SINGULAR.search(prompt)) or (not multiple and _PLURAL.search(prompt)):
        raise ValueError('题干要求的选择数量与单选或多选控件不符')
    if not multiple and _BOTH.search(prompt):
        # Separate sentences or explicitly labelled parts can represent a pair.
        # Otherwise ask for a clearer item instead of guessing a missing half.
        answer = options[indices[0]-1]
        if not (re.search(r'肯定.{0,8}[:：]',answer) and re.search(r'否定.{0,8}[:：]',answer)):
            raise ValueError('要求肯定、否定两种形式时，单选答案必须同时明确标注两句，或改考一种形式。')
