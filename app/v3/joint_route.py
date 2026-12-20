"""One structured draft for a new guided route. Never a persisted LearningPlan.

Positions are local to this request. Bind twice: once inside the repair budget,
then against the actual catalog and revision before saving the candidate.
"""
from hashlib import sha256
from typing import Annotated

from pydantic import BeforeValidator, Field, ValidationError

from . import planner
from .contracts import ContractModel, LearningPlan, SourceDocument
from .materials import chunk_document
from .notes_outline import validate_outline, outline_request
from .onboarding import LearningPreparation, StudyNotes
from .planning_contract import EVIDENCE_BY_CAPABILITY
from .route_diagnostics import RouteViolation

VERSION = 'guided-route-1'


def _decimal_slot(value):
    # Tolerate a quoted positive ordinal only. No floats, signs, IDs or
    # inferred positions. Actual catalog membership and DAG checks follow.
    if (isinstance(value, str) and 1 <= len(value) <= 5 and value.isascii()
            and value.isdecimal() and not value.startswith('0')):
        return int(value)
    return value


Slot = Annotated[int, Field(ge=1), BeforeValidator(_decimal_slot)]


class RouteGoal(ContractModel):
    target: str = Field(min_length=2, max_length=160)
    refs: list[Slot] = Field(min_length=1, max_length=20)
    submission: str = Field(min_length=1, max_length=100)
    requirements: list[str] = Field(min_length=1, max_length=4)
    criteria: list[str] = Field(min_length=1, max_length=4)
    required: bool = True


class RouteNode(ContractModel):
    title: str = Field(min_length=1, max_length=256)
    description: str = Field(min_length=1)
    needs: list[Slot] = Field(max_length=19)
    goals: list[RouteGoal] = Field(min_length=1, max_length=5)


class JointRoute(ContractModel):
    scope: LearningPreparation
    sections: list[str] = Field(max_length=12)
    nodes: list[RouteNode] = Field(max_length=20)

    def notes(self, profile):
        _, headings = outline_request({'profile': profile.model_dump()})
        if len(self.sections) != len(headings):
            raise RouteViolation('notes','section_count',('sections',),'sections 须逐项覆盖 scope_in，不合并或遗漏分支')
        notes = StudyNotes(content='\n\n'.join(
            f'## {heading}\n{body}' for heading, body in zip(headings, self.sections)))
        try:
            validate_outline(notes, headings)
        except ValueError as exc:
            raise RouteViolation('notes','outline_invalid',('sections',),str(exc)) from exc
        return notes

    def check(self, pid, profile, catalog):
        if self.scope.basis in ('requires_material', 'unsupported'):
            if self.sections or self.nodes:
                raise RouteViolation('scope','unsupported_content',('scope','basis'),'缺资料或不支持时 sections 和 nodes 必须为空')
            return
        if catalog:
            if self.sections:
                raise RouteViolation('notes','unexpected_sections',('sections',),'使用上传的教学资料，不允许生成其他来源')
        else:
            content = self.notes(profile).content
            # Run the real chunker before spending any write. Placeholder IDs
            # never leave this check. Import assigns the actual source version.
            doc = SourceDocument(project_id=pid, source_id='preview', source_version=1,
                title=profile.topic, source_description='AI整理', content=content,
                content_hash=sha256(content.encode()).hexdigest())
            catalog = [dict(project_id=pid, source_id=doc.source_id, source_version=1,
                chunk_id=c.chunk_id, content=c.content, content_hash=c.content_hash,
                title=doc.title, heading=c.heading, visibility='teaching') for c in chunk_document(doc)]
        self.bind(pid, 0, profile, catalog)

    def bind(self, pid, revision, profile, catalog):
        from .preparation import policy_template, instantiate_policy
        if profile.requested_capabilities != ['choice_exact']:
            raise RouteViolation('scope','capability',('scope','evaluation_capabilities'),'该路线只能使用选项测评')
        if self.scope.basis == 'general_knowledge':
            # One real chunk per supplied section. Reject splits and extra
            # headings, never shift a source position onto a different text.
            parts = self.notes(profile).content.split('\n\n## ')
            expected = [parts[0], *['## '+part for part in parts[1:]]]
            if len(catalog) != len(self.sections) or [c['content'].rstrip() for c in catalog] != [s.rstrip() for s in expected]:
                raise RouteViolation('notes','chunk_alignment',('sections',),'提纲每节须对应一个完整资料片段，正文不得额外分章或超过2000字符')
        elif self.scope.basis != 'provided_material':
            raise RouteViolation('scope','missing_sources',('scope','basis'),'需要可用资料')
        nodes = []
        used = set()
        for ni, node in enumerate(self.nodes, 1):
            objectives = []
            for oi, goal in enumerate(node.goals, 1):
                if max(goal.refs) > len(catalog):
                    raise RouteViolation('reference','out_of_range',('nodes',ni-1,'goals',oi-1,'refs'),f'第{ni}节点的refs超出资料范围1到{len(catalog)}')
                used.update(goal.refs)
                objectives.append(dict(objective_id=f'o{ni}_{oi}', observable_outcome=goal.target,
                    required=goal.required, required_capability_ids=['choice_exact'],
                    evidence_requirement=[EVIDENCE_BY_CAPABILITY['choice_exact']],
                    source_chunk_ids=[catalog[i-1]['chunk_id'] for i in goal.refs],
                    assessment_tasks=[dict(task_form='choice', submission=goal.submission,
                        requirements=goal.requirements, criteria=goal.criteria)]))
            nodes.append(dict(node_id=f'n{ni}', title=node.title, description=node.description,
                              prerequisite_ids=[f'n{i}' for i in node.needs], objectives=objectives))
        if self.sections and len(used) != len(self.sections):
            raise RouteViolation('reference','uncovered_section',('nodes','goals','refs'),'各提纲分支都须落实在节点目标中，引用相应资料')
        plan = LearningPlan(project_id=pid, draft_revision=revision, nodes=nodes)
        policy = instantiate_policy(policy_template(profile), plan)
        from .planning_contract import PlanningTaskError
        try:
            return planner.validate_learnability(plan, profile, catalog, policy)
        except (PlanningTaskError, ValidationError):
            raise
        except ValueError as exc:
            raise RouteViolation('goal','learnability',('nodes',),str(exc)) from exc


INSTRUCTION = (
    '本次一次完成范围、教学依据和整棵路线。先填scope。若需要资料或不支持，sections和nodes均填空数组。'
    '有上传时仅用提供的资料，sections为空数组，refs按user_material_catalog的顺序编号，从1起。'
    '先核对每一项用户要求是否有资料正文直接支持。若只支持部分目标，把缺失部分列入scope_out并解释，'
    '禁止把仅与主题相关的段落当作缺失知识的依据。若无实质支持，选择requires_material。'
    '无上传且为通用知识时，sections按scope_in每项写一段正文，不写标题，refs按sections顺序编号，从1起。'
    '每节给具体定义和规则、成立条件及例外、一个可核查的短例子、常见误解、一个具体选项练习方向。'
    '核对符号、单位、例子和结论。每节通常120至250字，至少40字，单节目标也要满100字。完整提纲含标题不超过6000字符。'
    '只整理通用知识，不编造外部引用、公司制度、官方背书或实验结果，不写答案卷。'
    '按bounded_goal和scope_in覆盖全部主要分支与综合应用，遵守scope_out。宽目标通常6至12节点，必要时可至20节点，'
    '小范围可1至5节点。分别安排基础规则、不同操作与综合应用，不要为了省字合并知识点。'
    '节点按数组从1编号，needs仅列直接必需的前置编号。不要按目录强行串联。'
    '独立分支并行，综合应用汇合所需分支，真正线性时可线性。不虚构依赖、不自指、不成环。'
    'title简短，description用一句话说明学习重点。每节点默认一个具体目标，需独立证据可至5个。'
    'target描述知识或能力，refs仅列直接支持的资料编号，通识每节都须有目标覆盖。'
    'submission写具体选项提交物，requirements列具体知识和作答要求，criteria列可检查的判断依据。'
    '仅用有选项的作答，不认证实际操作或要求书写。required默认true，至少一个必要目标。'
    '不得输出标识、策略、分数、时长。修复时返回完整结果，保留所有分支和依赖。'
)
