"""Read-only enrichment of already public Tutor text. Never infer an answer."""
import re
from unicodedata import normalize

# Require a labelled, terminal, single-choice exercise. A/B/C in notes, code,
# prose enumerations or illustrative examples do not constitute a question.
_LABEL = re.compile(
    r'(?m)^[ \t]*(?:#{1,5}\s*)?(?:\*\*)?(理解检查|随堂练习|随堂自测|理解自测|小练习|随堂小测)'
    r'(?:\*\*)?[ \t]*(?:[:：]|\n)(?:\*\*)?\s*')
_CHOICE = re.compile(r'(?:^|\n|[/／]|[ \t]+)[ \t]*(?:[-*•]\s*)?(?:\*\*)?'
                     r'([A-DＡ-Ｄ])(?:[.．、:：)）]\s*|[ \t]+)(?:\*\*)?')
_ASK = re.compile(r'(?:请|你会|你想|你)?(?:选|选择|选出|选一个|回复|回答)[^。？！?\n]{0,48}[。？！?!.]?$')


def _key(text):
    return re.sub(r'[\W_]+', '', normalize('NFKC', text)).casefold()


def extract_check(text):
    if not text or len(text)>8000:
        return None
    heads=list(_LABEL.finditer(text))
    if not heads:
        return None
    heading=heads[-1]
    if text[:heading.start()].count('```')%2 or text[:heading.start()].count('~~~')%2:
        return None
    tail=text[heading.end():].strip().replace('\r\n','\n')
    if len(tail)>720 or re.search(r'多选|哪些|哪几|选出所有|答案|解析|正确选项|选两|选出两|`|https?://|[<>]',tail):
        return None
    lines=tail.splitlines()
    if lines and _ASK.fullmatch(lines[-1].strip()):
        tail='\n'.join(lines[:-1]).strip()
    matches=list(_CHOICE.finditer(tail))
    if ''.join(normalize('NFKC',m[1]) for m in matches)!='ABC':
        return None
    question=tail[:matches[0].start()].strip().strip('*').strip()
    if not (4<=len(question)<=260 and question.endswith(('?','？')) and
            re.search(r'哪|谁|什么|何者|选一',question)):
        return None
    options=[tail[m.end():matches[i+1].start() if i<2 else None].strip().strip('*').strip()
             for i,m in enumerate(matches)]
    if (any(not _key(s) or len(s)>96 or re.search(r'[\n\r/／]|请选|[✅❌✓✗]',s) for s in options)
            or len({_key(s) for s in options})!=3):
        return None
    return dict(title=heading[1],question=question,options=options,body=text[:heading.start()].rstrip())


def public_check(reply):
    check=extract_check(reply.get('text'))
    if not check:
        return None
    elements=((reply.get('teaching_ui') or {}).get('spec') or {}).get('elements',{})
    for element in elements.values():
        if element.get('type') not in ('LessonPractice','LessonMultiple','LessonFill'):
            continue
        props=element['props']
        if (_key(props['question'])==_key(check['question']) or
                {_key(s) for s in props['options']}=={_key(s) for s in check['options']}):
            check['structured']=True
            break
    return check
