"""Turn optional Tutor suggestions into a read-only json-render spec.

The model never writes a spec, component names, events, state, or bindings
directly. Old turns and a rejected suggestion both remain ordinary lessons.
"""
import os
from typing import Annotated, Literal
from pydantic import Field, StringConstraints, TypeAdapter, ValidationError
from .contracts import ContractModel

VERSION = "lesson-ui-1"
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=56)]
Body = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=260)]
Option = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=96)]


def enabled():
    return os.getenv("SKILLTREE_INTERACTIVE_TUTOR", "1").strip().lower() not in {"0", "false", "off"}


class Panel(ContractModel):
    title: Title
    body: Body


class Steps(ContractModel):
    kind: Literal["steps"]
    title: Title
    items: list[Panel] = Field(min_length=2, max_length=4)


class Compare(ContractModel):
    kind: Literal["compare"]
    title: Title
    items: list[Panel] = Field(min_length=2, max_length=3)


class Practice(ContractModel):
    kind: Literal["practice"]
    title: Title
    question: Body
    options: list[Option] = Field(min_length=3, max_length=3)
    correct: int = Field(ge=0, le=2)
    explanation: Body


class Multiple(Practice):
    kind: Literal["multiple"]
    correct: list[int] = Field(min_length=2, max_length=2)


class Fill(Practice):
    kind: Literal["fill"]


class Ess(ContractModel):
    kind: Literal["ess"]
    title: Title
    instruction: Body


_CARD = TypeAdapter(Annotated[Steps | Compare | Practice | Multiple | Fill | Ess, Field(discriminator="kind")])
_ROOT = "lesson"
_COMPONENTS = {"steps": "LessonSteps", "compare": "LessonCompare",
               "practice": "LessonPractice", "multiple": "LessonMultiple", "fill": "LessonFill", "ess": "EssLab"}


def can_use_ess(node):
    subject = " ".join([node.title, node.description, *(obj.observable_outcome for obj in node.objectives)]).lower()
    return ("ess" in subject or "有效样本量" in subject) and ("权重" in subject or "粒子" in subject)


def teaching_rules(allow_ess, *, opening=False):
    if opening:
        guidance = (
            "这是当前节点的首次讲解。先输出完整的 text，再按本节的核心目标优先生成1张小卡，"
            "不需要等学员追问。只要材料有两种可观察结果、可操作步骤或适合检验的新例子，即使是入门节点也应出卡。"
            "状态或易混情况用 compare，操作过程用 steps，适合先猜再核对用 practice。"
            "卡里要有切换后能发现的差别、实际步骤或反馈，不要只是把正文拆成按钮。"
            "只有没有有用的互动或资料不足以支撑时，才返回[]。"
        )
    else:
        guidance = "简单定义或一句话能讲清的追问，返回[]；只有点击、对照或试做能让理解更容易才出卡。"
    rule = (
        "可选教学卡 teaching_aids：最多3张，每类最多1张。" + guidance +
        "若邀请学员选一项作答，用 practice 给出题目和三个选项，不在 text 里重复列选项。没有可靠答案时不猜。"
        "完整文字讲解和原引用必须仍可独立使用。"
        "卡片同正文一样，只依据本轮教学材料；假设要标明。没有依据宁可不生成。"
        "不能声称学员已通过，不能生成链接、代码、工具调用、组件树或成绩。"
        "卡片形状（只填所选种类的字段）：steps 为 {kind:'steps',title,items:[{title,body},...]}，2至4步；"
        "compare 同形状，2至3种可对照的情形；"
        "practice 为 {kind:'practice',title,question,options:[3条不同选项],correct:从0数的答案位置,explanation}，"
        "多选用 multiple，格式同 practice 但 correct 为两个不同的正确位置列表。选词填空用 fill，格式同 practice 且题干只含一个 ___。"
        "学员提交随堂作答时，针对其选择给出简短反馈和原因，不重复出同一道题。"
        "仅限教学自检，与正式小测无关，用资料支持的新例子，不复用正文答案。"
    )
    if allow_ess:
        rule += ("本节直接涉及粒子权重与有效样本量，允许添加 {kind:'ess',title,instruction}，"
                 "组件可拖动并比较旧例、平均和集中，ESS 由前端按归一化权重重算。建议优先使用。"
                 "在三个粒子的示例阈值中，(3/4,1/6,1/12) 的 ESS≈1.67，大于1.50，不触发严格小于的重采样条件；"
                 "低 ESS 只说明权重集中，不等于后验一定错。")
    return rule


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)


def learner_cards(ui, receipts=None):
    """A live preview has no receipts. Historical replies stay intact on disk."""
    if not ui:
        return ui
    from copy import deepcopy
    visible = deepcopy(ui)
    for element in visible.get("spec", {}).get("elements", {}).values():
        kind = {"LessonPractice": "practice", "LessonMultiple": "multiple", "LessonFill": "fill"}.get(element["type"])
        if kind and not (receipts or {}).get(kind):
            for field in ("correct", "explanation"):
                element["props"].pop(field, None)
    return visible


def compile_teaching_ui(raw, *, allow_ess=False, text_allowed=lambda _: True):
    """Fail open to text, not to arbitrary UI. Never ask the model to repair a card."""
    if not isinstance(raw, list) or not 1 <= len(raw) <= 3:
        return None
    children, elements, seen = [], {}, set()
    for value in raw:
        try:
            card = _CARD.validate_python(value)
        except (ValidationError, ValueError, TypeError):
            continue
        if card.kind in seen or card.kind == "ess" and not allow_ess:
            continue
        if isinstance(card, Multiple) and (len(set(card.correct)) != 2 or not set(card.correct) <= {0, 1, 2}):
            continue
        if isinstance(card, Fill) and card.question.count("___") != 1:
            continue
        if isinstance(card, Practice) and len(set(card.options)) != len(card.options):
            continue
        props = card.model_dump(exclude={"kind"})
        prose = list(_strings(props))
        if not all(text_allowed(item) for item in prose) or not text_allowed("。".join(prose)):
            continue
        seen.add(card.kind)
        key = f"aid-{len(children)+1}"
        children.append(key)
        elements[key] = {"type": _COMPONENTS[card.kind], "props": props, "children": []}
    if not children:
        return None
    return {"version": VERSION, "spec": {"root": _ROOT, "elements": {
        _ROOT: {"type": "LessonAids", "props": {}, "children": children}, **elements}}}
