"""Job-scoped public previews. They never update learning state or model budgets."""
from contextlib import contextmanager
from contextvars import ContextVar
import json
import threading
import time

STAGES = {'working','scope','notes','plan','teaching','quiz','grade','diagnosis','review','checking'}
_reporter = ContextVar('skilltree_live_reporter', default=None)
_preview = ContextVar('skilltree_tutor_preview', default=None)


class LiveProgress:
    def __init__(self, publish):
        self.publish = publish
        self.lock = threading.RLock()
        self.stage, self.text, self.generation = 'working', '', 0
        self.ui, self.assembling = None, False
        self.last, self.dirty = 0.0, False

    def flush(self, force=False):
        with self.lock:
            if not force and (not self.dirty or time.monotonic()-self.last < .2):
                return
            self.last = time.monotonic(); self.dirty = False
            # A broken progress channel must not spend a model retry or fail a
            # valid learning operation. The canonical job remains authoritative.
            try:
                frame={'stage':self.stage,'text':self.text,'generation':self.generation}
                if self.ui is not None:
                    from app.v3.teaching_ui import learner_cards
                    frame['teaching_ui']=learner_cards(self.ui)
                if self.assembling:frame['assembling_cards']=True
                self.publish(frame)
            except Exception:
                pass

    def phase(self, stage):
        if stage not in STAGES:
            return
        with self.lock:
            if stage != self.stage:
                self.stage, self.text, self.ui, self.assembling, self.dirty = stage, '', None, False, True
                self.flush(True)

    def begin_text(self):
        with self.lock:
            self.stage, self.text, self.ui, self.assembling = 'teaching', '', None, False
            self.generation += 1; self.dirty = True; self.flush(True)

    def update(self, text, force=False, *, ui=None, assembling=False):
        if not isinstance(text,str) or len(text)>8000 or any(0xD800<=ord(c)<=0xDFFF for c in text):
            return
        with self.lock:
            ui_changed = (ui,assembling) != (self.ui,self.assembling)
            if self.dirty or text != self.text or ui_changed:
                self.text, self.ui, self.assembling, self.dirty = text, ui, assembling, True
                self.flush(force or ui_changed)

    def discard(self):
        with self.lock:
            if self.text or self.ui or self.stage=='teaching':
                self.text, self.ui, self.assembling, self.stage, self.dirty = '', None, False, 'checking', True
                self.flush(True)


@contextmanager
def reporting(reporter):
    token=_reporter.set(reporter)
    try:yield
    finally:_reporter.reset(token)


@contextmanager
def tutor_preview(allowed, reject, *, compile_cards=None):
    token=_preview.set((reject,compile_cards) if allowed else None)
    try:yield
    finally:_preview.reset(token)


def phase_for_task(key):
    stage={'scope':'scope','notes':'notes','route':'plan','guided_plan':'plan','plan':'plan','tutor':'teaching',
           'quiz':'quiz','grade':'grade','diagnosis':'diagnosis','quality_review':'review'}.get(key.split(':')[0])
    reporter=_reporter.get()
    if reporter and stage:reporter.phase(stage)


def phase_for_schema(name):
    key={'LearningPreparation':'scope','LearningPreparationContent':'scope','ScopeContent':'scope',
         'StudyNotes':'notes','StudyNotesContent':'notes','LearningPlan':'plan','JointRoute':'plan','PlanContent':'plan',
         'TutorReply':'tutor','TutorContent':'tutor','AssessmentQuiz':'quiz','QuizContent':'quiz','QuizContentWire':'quiz',
         'TextBatchScore':'grade','TextGradeContent':'grade','DiagnosisDecision':'diagnosis','DiagnosisContent':'diagnosis',
         'QualityReview':'quality_review','QualityReviewContent':'quality_review'}.get(name)
    if key:phase_for_task(key)


def discard_preview():
    reporter=_reporter.get()
    if reporter:reporter.discard()


def validated_tutor(text, *, ui=None):
    reporter=_reporter.get()
    if reporter and _preview.get() is not None:reporter.update(text,True,ui=ui)


def _object_pairs(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError('Duplicate keys cannot be previewed')
    return value


_DECODER = json.JSONDecoder(object_pairs_hook=_object_pairs)
_PUBLIC_KEYS = {'text','citation_refs','citations','exploration','teaching_aids'}


def _skip_space(s, i):
    while i < len(s) and s[i].isspace(): i += 1
    return i


def _root_value(document, field):
    """Return the span start of a known root field, never a nested match."""
    s=document.lstrip()
    fence=chr(96)*3
    if s.startswith(fence+'json\n'):s=s[8:]
    elif s.startswith(fence+'\n'):s=s[4:]
    if not s.startswith('{'):return None
    i=1; seen=set()
    while True:
        i=_skip_space(s,i)
        try:key,i=_DECODER.raw_decode(s,i)
        except (ValueError, RecursionError):return None
        if not isinstance(key,str) or key not in _PUBLIC_KEYS or key in seen:return None
        seen.add(key); i=_skip_space(s,i)
        if s[i:i+1]!=':':return None
        i=_skip_space(s,i+1)
        if key==field:return s,i
        try:_,i=_DECODER.raw_decode(s,i)
        except (ValueError, RecursionError):return None
        i=_skip_space(s,i)
        if s[i:i+1]!=',':return None
        i+=1


def _complete_cards(document):
    """Only fully decoded root-array entries can reach the UI compiler."""
    root=_root_value(document,'teaching_aids')
    if root is None:return [],False
    s,i=root
    if s[i:i+1]!='[':return [],False
    cards=[];i+=1
    while True:
        i=_skip_space(s,i)
        if s[i:i+1]==']':return cards,False
        if len(cards)==3 and i<len(s):break
        try:card,i=_DECODER.raw_decode(s,i)
        except (ValueError,RecursionError):return cards,True
        i=_skip_space(s,i)
        if i==len(s) or s[i] in ',]':
            cards.append(card)
        else:
            break
        if i==len(s):return cards,True
        if s[i]==']':return cards,False
        i+=1
    return [],False


def text_prefix(document):
    """Decode only the root public text string, including an unfinished suffix."""
    root=_root_value(document,'text')
    if root is None:return None
    s,i=root
    if s[i:i+1]!='"':return None
    i+=1;out=[];escapes={'"':'"','\\':'\\','/':'/','b':'\b','f':'\f','n':'\n','r':'\r','t':'\t'}
    while i<len(s):
        c=s[i]
        if c=='"':return ''.join(out)
        if ord(c)<32 or 0xD800<=ord(c)<=0xDFFF:return None
        if c!='\\':out.append(c);i+=1;continue
        if i+1>=len(s):break
        kind=s[i+1]
        if kind in escapes:out.append(escapes[kind]);i+=2;continue
        if kind!='u':return None
        if i+6>len(s):break
        try:value=int(s[i+2:i+6],16)
        except ValueError:return None
        size=6
        if 0xD800<=value<=0xDBFF:
            if i+12>len(s):break
            try:low=int(s[i+8:i+12],16)
            except ValueError:return None
            if s[i+6:i+8]!='\\u' or not 0xDC00<=low<=0xDFFF:return None
            value=0x10000+((value-0xD800)<<10)+(low-0xDC00);size=12
        elif 0xDC00<=value<=0xDFFF:return None
        out.append(chr(value));i+=size
    return ''.join(out)


def tutor_callback():
    reporter,preview=_reporter.get(),_preview.get()
    if reporter is None or preview is None:return None
    reject,compile_cards=preview
    from langchain_core.callbacks import BaseCallbackHandler
    reporter.begin_text()
    class PublicTextCallback(BaseCallbackHandler):
        run_inline=True
        def __init__(self):
            self.document='';self.disabled=False;self.last_parse=0.0
            self.cards=[];self.ui=None
        def on_llm_new_token(self, token, **kwargs):
            if self.disabled or not isinstance(token,str):return
            self.document+=token
            if len(self.document)>131072:
                self.disabled=True;reporter.discard();return
            now=time.monotonic()
            if now-self.last_parse<.05:return
            self.last_parse=now
            text=text_prefix(self.document)
            if text is None:return
            text=text.lstrip()
            if len(text)>8000 or reject(text):
                self.disabled=True;reporter.discard();return
            # Keep a small suffix until validation so a forbidden completion
            # claim spanning chunks is detected before its full phrase appears.
            assembling=False
            if compile_cards is not None:
                cards,assembling=_complete_cards(self.document)
                if cards != self.cards:
                    self.cards=cards
                    self.ui=compile_cards(cards)
            reporter.update(text[:-64].rstrip() if len(text)>64 else '',ui=self.ui,assembling=assembling)
    return PublicTextCallback()
