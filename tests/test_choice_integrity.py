"""Regression prompts from public-knowledge lessons, no accounts or learner state."""
import pytest

from app.v3.choice_integrity import validate_choice_task
from tests.test_selection_flow import setup_flow
from tests.test_goal_first import act


SIGNAL = '某理想低通信号的最高频率为 B=120 Hz。按课程要求，采样率必须严格大于 2B。下列采样率中，哪些可以选？'
OPTIONS = ['200 Hz', '240 Hz', '250 Hz', '300 Hz']
PAIR = '下列哪一句同时符合一般过去时肯定句和否定句的结构要求？'
SENTENCES = ['Yesterday I walked home.', 'Yesterday I did not walked home.',
             'Yesterday I did not walk home.', 'Yesterday I walk home.',
             'Yesterday I did not walk home and I walked home.']
EXPLAIN = '下列句子中，哪一句不符合一般过去时肯定句的结构？请选出该句，并依据“主语后应使用动词过去式”说明其错误所在。'
FORMS = ['Yesterday I walked home.', 'Yesterday I walk home.',
         'Yesterday I played football.', 'Yesterday I played games.']


@pytest.mark.parametrize('prompt,options,key,reason', [
    (SIGNAL, OPTIONS, 3, '不等式'),
    (SIGNAL.replace('哪些','哪一项'), OPTIONS, 3, '不等式'),
    ('选出严格大于 2×120 Hz 的数值。', OPTIONS, 4, '不等式'),
    ('选出小于0.25秒的选项。', ['300 ms','250 ms','200 ms'],1,'不等式'),
    ('哪个数值大于100？', ['99','101','100.0'],1,'不等式'),
    ('哪些说法正确？', ['甲','乙'],1,'数量'),
    ('选择频率。', ['1 kHz','1000 Hz'],1,'等价'),
    (PAIR, SENTENCES, 3, '两种形式'),
    (EXPLAIN, FORMS, 2, '控件'),
    ('选出合理答案，并解释为什么。', ['甲','乙'],1,'控件'),
    ('将两个词填入 ___ 和 ___ 中。', ['甲','乙'],1,'空位'),
])
def test_reject_inconsistent_task(prompt, options, key, reason):
    with pytest.raises(ValueError, match=reason):
        validate_choice_task(prompt, options, [key])


def test_valid_bounds_and_compatible_controls():
    validate_choice_task(SIGNAL, OPTIONS, [4,3], multiple=True)
    validate_choice_task('请选择大于等于 240 Hz 的值。', OPTIONS, [2,3,4], multiple=True)
    validate_choice_task('选择严格大于 0.24 kHz 的值。', OPTIONS[:3], [3])
    validate_choice_task('下列哪一项正确说明了原因？', ['甲','乙'], [1])
    validate_choice_task('选词填空：Yesterday I ___ home.', ['walked','walk'], [1])
    validate_choice_task('哪一组分别给出肯定句和否定句？',
                         ['肯定句：I ran. 否定句：I did not run.', '另一组'], [1])
    with pytest.raises(ValueError, match='数量'):
        validate_choice_task('下列哪一项正确？', ['甲','乙','丙'], [1,2], multiple=True)


@pytest.mark.parametrize('defect', ['threshold','pair','explain','verdict','count','persistent'])
def test_bad_question_never_reaches_learner(tmp_path, defect):
    fresh, model, _, initial = setup_flow(tmp_path)
    old = model._invoke
    def inject(schema,messages):
        out = old(schema,messages)
        if schema=='QuizContent' and (model.call_counts[schema]==1 or defect=='persistent'):
            first=out['q1']
            if defect=='verdict':
                first['option_matches']=[True,False,True]
            elif defect=='count':
                first['option_matches']=[True,False]
            else:
                p,opts,key={'pair':(PAIR,SENTENCES,3),'explain':(EXPLAIN,FORMS,2)}.get(
                    defect,(SIGNAL,OPTIONS,3))
                first.update(prompt=p,options=opts,correct_option=key,
                             option_matches=[i==key for i in range(1,len(opts)+1)])
        return out
    model._invoke=inject
    result=act(fresh(),initial,'start_quiz')
    assert model.call_counts['QuizContent']==2
    assert not any(x in str(result) for x in [SIGNAL,PAIR,EXPLAIN,'option_matches','answer_key'])
    if defect=='persistent':
        assert not result.get('quiz') and result['page_state']!='quiz'
    else:
        assert result['page_state']=='quiz' and len(result['quiz']['questions'])==3


def test_wire_contract_requires_boolean_verdicts_without_leaking_them():
    from pydantic import ValidationError
    from app.v3.model_content import _content_quiz
    from app.v3.quiz_content import build_content_contract, content_payload
    from tests.test_v3_evaluators import setup
    from tests.test_v3_quiz_content import content_example
    quiz, _, node, policy, bound = setup(('single_choice',))
    contract = build_content_contract(node, policy, bound, selection=True)
    binding = _content_quiz(content_payload(contract, node, policy, bound, []), contract.schema)
    raw = content_example(contract)
    for invalid in (None, ['true','false'], [1,0]):
        if invalid is not None:
            raw['q1']['option_matches'] = invalid
        with pytest.raises(ValidationError):
            binding.schema.model_validate(raw)
    raw['q1']['option_matches'] = [True,False]
    checked = binding.assemble(binding.schema.model_validate(raw).model_dump())
    final = contract.assemble(checked, project_id=quiz.project_id, node_id=quiz.node_id,
                              assessment_id=quiz.assessment_id, snapshot=quiz.snapshot,
                              previous_assessment_id=None)
    assert 'option_matches' not in final.model_dump_json()


def test_code_in_prompt_is_not_a_blank():
    validate_choice_task('在 Python 中调用 print() 时，__init__ 是什么？', ['甲','乙'],[1])
