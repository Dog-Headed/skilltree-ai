"""Isolated three-node graph and fixed responses. No claims about provider quality."""
from copy import deepcopy
from uuid import uuid4

from fastapi.testclient import TestClient
from app.v3.learning_api import create_learning_app
from app.v3.runtime_storage import initialize_learning_storage
from app.v3.storage import V3Paths, initialize_storage
from tests.test_goal_first import GuidedFake, act, create
from tests.day11_support import _payload


class ChoiceFixture(GuidedFake):
    selection_quizzes = True

    def _plan(self, data):
        plan = super()._plan(data)
        seed = plan['nodes'][0]
        plan['nodes'] = []
        for i in range(3):
            node = deepcopy(seed)
            node.update(node_id='step'+str(i), title=['认识概念','对照条件','综合应用'][i],
                        prerequisite_ids=['step'+str(i-1)] if i else [])
            goal = node['objectives'][0]
            node['objectives'] = [dict(goal, objective_id=f'goal{i}_{j}',
                observable_outcome=f'辨认通用学习讲义中的教学材料第{i+1}步的条件{j+1}',
                required_capability_ids=['choice_exact'], evidence_requirement=['choice'],
                criterion_ids=[]) for j in range(3)]
            plan['nodes'].append(node)
        return plan

    def _invoke(self, schema, messages):
        if schema == 'QuizContent':
            data = _payload(messages)
            self.calls.append({'schema':schema})
            out = {}
            for k, slot in data['slots'].items():
                out[k] = dict(prompt=('复习后，请换个角度判断' if data['previous_question_prompts'] else '请根据讲义找出')
                              + k + ('对应的内容是 ___ 。' if k=='q3' else '的条件。'),
                              options=['甲','乙','丙'], source_refs=['b1'], max_score=10.0)
                out[k]['option_matches'] = [True, slot['question_type']=='multiple_choice', False]
                out[k].update({'correct_options':[1,2]} if slot['question_type']=='multiple_choice'
                              else {'correct_option':1})
            return out
        result = super()._invoke(schema,messages)
        if schema == 'LearningPreparation':
            result['evaluation_capabilities'] = ['choice_exact']
        if schema == 'TutorReply':
            result['text'] = '教学样例 '+str(self.call_counts['TutorReply'])+'。'+result['text']
            result['teaching_aids'] = [dict(kind=k, title='练习'+str(i),
                question='选择 ___ 。' if k=='fill' else '这里选择什么？', options=['甲','乙','丙'],
                correct=[0,1] if k=='multiple' else 0, explanation='对照样例检查。')
                for i,k in enumerate(['practice','multiple','fill'])]
        return result


def setup_flow(tmp_path):
    paths = initialize_learning_storage(initialize_storage(V3Paths(tmp_path/'runtime')))
    model = ChoiceFixture()
    def fresh():
        return TestClient(create_learning_app(paths,llm=model))
    client = fresh()
    p,_ = create(client)
    url = '/projects/'+p['project_id']
    p = act(client,act(client,p,'confirm_profile'),'confirm_plan')
    p = client.post(url+'/begin',json={'request_id':str(uuid4())}).json()
    assert p['page_state']=='learning',p
    return fresh, model, url, p


def test_selection_full_tree_refresh_context_and_no_model_navigation(tmp_path):
    fresh, model, url, p = setup_flow(tmp_path)
    p = act(fresh(),p,'ask',question='第一个例子的条件是什么？')
    p = act(fresh(),p,'ask',question='它为什么重要？')
    context = str([call for call in model.inputs if call['schema']=='TutorReply'][-1]['messages'])
    assert all(s in context for s in ['教学样例 1','第一个例子的条件是什么？','教学样例 2','它为什么重要？'])
    for i,bad in [(0,True),(0,False),(1,True),(1,False),(2,False)]:
        client = fresh()
        p = client.get(url).json()
        if 'open_lesson' in p['allowed_actions']:
            p = act(client,p,'open_lesson')
        assert p['current_node_id']=='step'+str(i)
        turns = p['conversation']
        p = act(client,p,'start_quiz')
        quiz = p['quiz']
        assert [q['question_type'] for q in quiz['questions']]==['single_choice','multiple_choice','fill_choice']
        calls = deepcopy(model.calls)
        p = act(client,p,'return_to_teaching')
        assert p['conversation']==turns
        p = act(client,p,'start_quiz')
        assert quiz==p['quiz'] and calls==model.calls
        answers = {q['question_id']:('option_3' if bad else 'option_1') if q['question_type']!='multiple_choice'
                   else ['option_1','option_2'] for q in quiz['questions']}
        p = act(client,p,'submit_answer',answers=answers,assessment_id=p['assessment_id'])
        assert len(p['completed_node_ids'])==i+int(not bad)
        assert [c['schema'] for c in model.calls[len(calls):]]==(['tool_selection','DiagnosisDecision'] if bad and i>0 else [])
    assert fresh().get(url).json()['page_state']=='completed'


def test_practice_never_sends_half_or_duplicate(tmp_path):
    fresh, model, url, p = setup_flow(tmp_path)
    client = fresh()
    turn = p['conversation'][0]['turn_id']
    for entry in (p['tutor'], p['conversation'][0]):
        for el in entry['teaching_ui']['spec']['elements'].values():
            assert not {'correct','explanation'}.intersection(el['props'])
    def send(p, request_id, picks):
        return client.post(url+'/resume',json={'request_id':request_id,'draft_revision':p['draft_revision'],
            'pending_input_id':p['pending_input_id'],'action':'ask','question':'我的选择：甲、乙',
            'practice_answer':{'turn_id':turn,'kind':'multiple','picks':picks}})
    assert send(p,str(uuid4()),[0]).status_code==422
    key=str(uuid4())
    first=send(p,key,[0,1])
    assert first.status_code==200,first.text
    assert send(p,key,[0,1]).json()==first.json()
    after=fresh().get(url).json()
    assert after['conversation'][0]['practice_answers']=={'multiple':[0,1]}
    for el in after['conversation'][0]['teaching_ui']['spec']['elements'].values():
        assert ('correct' in el['props']) == ('explanation' in el['props']) == (el['type']=='LessonMultiple')
    assert send(after,str(uuid4()),[1,0]).status_code==409
    assert model.call_counts['TutorReply']==2


def test_revisit_prerequisite_restores_current_lesson(tmp_path):
    fresh, model, url, p = setup_flow(tmp_path)
    client=fresh()
    def submit(p,wrong):
        p=act(client,p,'start_quiz')
        answers={q['question_id']:['option_1','option_2'] if q['question_type']=='multiple_choice'
                 else ('option_3' if wrong else 'option_1') for q in p['quiz']['questions']}
        return act(client,p,'submit_answer',answers=answers,assessment_id=p['assessment_id'])
    p=act(client,submit(p,False),'open_lesson')
    p=act(client,p,'ask',question='这一步如何对照？')
    before=p['conversation']
    def revisit(messages):
        data=_payload(messages)
        return dict(project_id=data['project_id'],node_id=data['node_id'],assessment_id=data['assessment_id'],
            snapshot=data['snapshot'],action='revisit_prerequisite',reason='对照前先确认概念。',
            evidence_ids=[e['evidence_id'] for e in data['current_evidence']],review_node_id='step0')
    model.faults['DiagnosisDecision'].append(revisit)
    p=submit(p,True)
    assert p['review_node_id']=='step0'
    p=act(client,p,'open_lesson')
    assert p['mode']=='review' and 'return_to_current' in p['allowed_actions']
    calls=deepcopy(model.calls)
    p=act(fresh(),fresh().get(url).json(),'return_to_current')
    assert p['conversation']==before and p['current_node_id']=='step1'
    assert model.calls==calls


def test_legacy_frozen_policy_keeps_old_answers_and_banks_new_attempts():
    import pytest
    from app.v3.contracts import PublicQuiz
    from app.v3.quiz_content import build_content_contract, resolve_selections
    from tests.test_v3_evaluators import setup
    quiz,answers,node,policy,contexts=setup(('numeric_scalar','text'))
    assert resolve_selections(quiz,answers)==answers
    assert [q.question_type for q in PublicQuiz.from_private(quiz).questions]==['numeric_scalar','text']
    contract=build_content_contract(node,policy,contexts,selection=True)
    raw={'q1':dict(prompt='长度是 ___ 米。',options=['2','3'],source_refs=['b1'],max_score=10.0,
                   numeric_rules={'expected':2.0,'unit':None}),
         'q2':dict(prompt='选择体现过去时的说法',options=['Yesterday I walked home.','I walk home.'],
                   source_refs=['b1'],reference_answer='Yesterday I walked home.',
                   rubric={k:dict(description='时态和含义正确',max_score=5.0) for k in ('r1','r2')})}
    def assemble():
        return contract.assemble(raw,project_id=quiz.project_id,node_id=quiz.node_id,
            assessment_id='new',snapshot=quiz.snapshot,previous_assessment_id=quiz.assessment_id)
    new=assemble()
    assert [q.question_type for q in PublicQuiz.from_private(new).questions]==['fill_choice','single_choice']
    assert list(resolve_selections(new,{q.question_id:'option_1' for q in new.questions}).values())==list(answers.values())
    with pytest.raises(ValueError):
        resolve_selections(new,{q.question_id:'typed response' for q in new.questions})
    raw['q1']['options']=['2','2.0']
    with pytest.raises(ValueError):
        assemble()
    del raw['q1']['options']
    with pytest.raises(ValueError):
        assemble()
