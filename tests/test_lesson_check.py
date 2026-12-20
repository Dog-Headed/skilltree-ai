"""Explicit, ungraded Tutor exercises, including existing text-only turns."""
from uuid import uuid4

import pytest
from tests.test_selection_flow import setup_flow
from tests.test_goal_first import act
from app.v3.lesson_check import extract_check, public_check

STEM='以下哪个流派最可能用“条件反射”解释恐惧？'
CHECK='理解检查：'+STEM+'\nA. 精神分析\nB. 行为主义\nC. 人本主义\n请选择一个选项。'
OPTIONS=['精神分析','行为主义','人本主义']


@pytest.mark.parametrize('raw',[CHECK, CHECK.replace('. ', ' ').replace('\nB',' / B').replace('\nC',' / C'),
                                '**理解检查：**'+STEM+'\n- A、精神分析\n- B、行为主义\n- C、人本主义'])
def test_only_explicit_exercises(raw):
    check=extract_check('主要心理学流派\n\n'+raw)
    assert check==dict(body='主要心理学流派',title='理解检查',question=STEM,options=OPTIONS)
    assert public_check({'text':raw,'teaching_ui':{'spec':{'elements':{'aid-1':{
        'type':'LessonPractice','props':{'options':OPTIONS,'question':STEM}}}}}})['structured']


@pytest.mark.parametrize('raw',[
    CHECK.replace('理解检查：',''),CHECK.replace('哪个','哪些'),CHECK.replace('C.', 'D.'),
    CHECK.replace('人本主义','行为主义'),CHECK+'\n答案是 B',CHECK+'\nD. 其他',
    '示例：A 精神分析 / B 行为主义 / C 人本主义',
    '~~~\n'+CHECK,'理解检查：这三种理论\nA. 甲\nB. 乙\nC. 丙'])
def test_no_arbitrary_conversion(raw):
    assert not extract_check(raw)


def test_saved_turn_replay_and_no_grade(tmp_path,monkeypatch):
    fresh,model,url,initial=setup_flow(tmp_path)
    old=model._invoke
    def fixture(schema,messages):
        raw=old(schema,messages)
        if schema=='TutorReply':
            raw['text']=CHECK
            raw['teaching_aids']=[{'kind':'unapproved'}]
        return raw
    model._invoke=fixture
    view=act(fresh(),initial,'ask',question='再给我一道题。')
    turn=view['conversation'][-1]
    assert turn['lesson_check']['options']==OPTIONS and 'teaching_ui' not in turn
    assert 'correct' not in turn['lesson_check']
    assert fresh().get(url).json()['conversation'][-1]==turn
    def post(p,key):
        return fresh().post(url+'/resume',json=dict(action='ask',request_id=key,
            pending_input_id=p['pending_input_id'],draft_revision=p['draft_revision'],
            question='我的选择：B．行为主义',practice_answer=dict(turn_id=turn['turn_id'],kind='check',picks=[1])))
    key=str(uuid4())
    result=post(view,key)
    assert result.status_code==200 and post(view,key).json()==result.json()
    current=fresh().get(url).json()
    assert current['conversation'][-2]['practice_answers']=={'check':[1]}
    assert not current['completed_node_ids'] and not current['assessment_id']
    assert post(current,str(uuid4())).status_code==409
    assert model.call_counts['TutorReply']==3
    monkeypatch.setenv('SKILLTREE_INTERACTIVE_TUTOR','0')
    disabled=fresh().get(url).json()['conversation']
    assert disabled[-1]['text']==CHECK and all('lesson_check' not in t and 'recall_available' not in t for t in disabled)


def test_cache_only_return_checks_assessment_and_does_not_regenerate(tmp_path):
    fresh,model,url,p=setup_flow(tmp_path)
    quiz=act(fresh(),p,'start_quiz')
    calls=model.call_counts.copy()
    payload=dict(action='return_to_teaching',request_id=str(uuid4()),
                 draft_revision=quiz['draft_revision'],pending_input_id=quiz['pending_input_id'])
    assert fresh().post(url+'/resume',json=dict(payload,assessment_id='wrong')).status_code==409
    assert fresh().get(url).json()['page_state']=='quiz'
    event=dict(payload,assessment_id=quiz['assessment_id'])
    result=fresh().post(url+'/resume',json=event).json()
    assert result['page_state']=='learning' and result['conversation']==p['conversation']
    assert fresh().post(url+'/resume',json=event).json()==result
    assert model.call_counts==calls
