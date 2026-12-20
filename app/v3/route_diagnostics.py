"""Only code-owned tags reach route telemetry. Never serialize error text or inputs."""
import json
from pydantic import ValidationError
from app.services.observability import log_event
from .planning_contract import PlanningTaskError

_FIELDS = frozenset("""
scope subject_label topic bounded_goal scope_in scope_out evaluation_capabilities basis explanation
sections nodes title description needs goals target refs submission requirements criteria required
objectives prerequisite_ids source_chunk_ids assessment_tasks observable_outcome required_capability_ids
criterion_ids evidence_requirement content
""".split())
_TYPES = frozenset("""
missing extra_forbidden int_type list_type string_type bool_type literal_error model_type
too_short too_long string_too_short string_too_long greater_than_equal value_error json_invalid
duplicate_field assessment_task_incomplete unsupported_assessment_claim assessment_task_capability_mismatch
missing_required_plan_capability
""".split())


class RouteViolation(ValueError):
    def __init__(self, stage, code, path, message):
        super().__init__(message)
        self.issue = (stage, code, path)


def _path(loc):
    return '.'.join(str(x) if type(x) is int and 0 <= x <= 99 or
                    isinstance(x, str) and x in _FIELDS else '?' for x in loc[:10]) or '$'


def classify(error, stage):
    cause = error
    for _ in range(10):
        if isinstance(cause, RouteViolation):
            return cause.issue
        if isinstance(cause, json.JSONDecodeError):
            return 'parse', 'json_invalid', ()
        if isinstance(cause, (ValidationError, PlanningTaskError)):
            issues = cause.errors(include_input=False, include_context=False, include_url=False)
            if issues:
                first = issues[0]
                loc = first['loc']
                code = first['type'] if first['type'] in _TYPES else 'validation_error'
                if isinstance(cause, PlanningTaskError):
                    return 'goal', code, loc
                if cause.title == 'StudyNotes':
                    return 'notes', code, ('sections',)
                if stage == 'parse' or cause.title == 'JointRoute':
                    stage = 'schema'
                if 'needs' in loc or 'prerequisite_ids' in loc or (
                        cause.title == 'LearningPlan' and (not loc or
                        (len(loc) == 2 and loc[0] == 'nodes' and code == 'value_error'))):
                    return 'dag', code, loc or ('nodes', 'needs')
                if 'refs' in loc or 'source_chunk_ids' in loc:
                    stage = 'reference'
                elif 'objectives' in loc or 'goals' in loc:
                    stage = 'goal'
                return stage, code, loc
        if type(cause).__name__ == '_DuplicateContentField':
            return 'parse', 'duplicate_field', ()
        if cause is None:
            break
        cause = cause.__cause__
    return stage, 'invalid_output', ()


def record_issue(error, stage, attempt):
    phase, code, loc = classify(error, stage)
    result = dict(validation_stage=phase, error_type=code, field_path=_path(loc))
    log_event('route_rejected', attempt=attempt, **result)
    return result


def rejection(error, stage, attempt):
    """Point the one repair at the failing field. Never echo the rejected draft."""
    from app.services.llm import ModelOutputValidationError
    issue = record_issue(error, stage, attempt)
    advice = {
        'reference': 'refs只用当前资料的真实位置整数，通识提纲每节必须有对应目标，勿凭空补引用。',
        'notes': '有上传必须令sections=[]。通识无上传则每项与scope_in一一对应，正文不重复标题。',
        'goal': '逐项目标核对具体选项任务、要求与可检查标准，不输出隐藏答案。',
        'dag': 'needs只用直接前置的节点位置整数，从1计，不自指、不成环、不越界。',
        'parse': '只返回一个完整合法的JSON对象，正确转义并闭合数组，不重复字段。',
        'scope': '核对学习范围、可用评价能力和资料来源，不扩展权限。'
    }
    hint = advice.get(issue['validation_stage'], '严格遵守输出结构及字段类型。')
    result = ModelOutputValidationError(json.dumps(issue, ensure_ascii=False) + ' ' + hint)
    result.route_issue = issue
    return result
