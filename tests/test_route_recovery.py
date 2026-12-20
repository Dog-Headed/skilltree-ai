"""Synthetic failures only. None of these fixtures asserts a historical provider field."""
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter, ValidationError

from app.v3 import route_diagnostics as diagnostics
from app.v3.joint_route import Slot
from app.v3.learning_api import create_learning_app
from app.v3.repository import V3Repository
from app.v3.runtime_storage import initialize_learning_storage
from app.v3.storage import V3Paths, initialize_storage
from tests.day11_support import _payload
from tests.test_goal_first import act, create, upload
from tests.test_joint_route import Routes


class SplitFixture(Routes):
    """Reject the joint draft twice. All split responses travel via real validators."""
    split_route_recovery = True
    invalid_split = False
    blocked = False
    supplied = False

    def _invoke(self, schema, messages):
        data = _payload(messages)
        if schema == 'JointRoute':
            self.supplied = bool(data['user_material_catalog'])
            if self.supplied:
                assert [c['slot'] for c in data['user_material_catalog']] == list(
                    range(1, len(data['user_material_catalog'])+1))
            result = super()._invoke(schema, messages)
            if self.supplied:
                result['sections'] = ['PRIVATE_SENTINEL']
            else:
                result['nodes'][0]['goals'][0]['refs'] = [99]
            return result
        if schema == 'LearningPlan':
            return super()._invoke(schema, messages)
        self.calls.append({'schema':schema})
        if schema == 'LearningPreparation':
            self.topics = (['脏读','不可重复读','幻读','隔离级别和具体实现','事务时间线']
                           if self.supplied else ['动作主体和内外关系','尊敬语','谦让语','礼貌语','访客接待','电话转接'])
            return dict(subject_label='测试学科',topic='合成恢复样例',
                        bounded_goal=data['intent']['goal'],scope_in=self.topics,
                        evaluation_capabilities=['choice_exact'],
                        basis='unsupported' if self.blocked else (
                            'provided_material' if self.supplied else 'general_knowledge'),
                        explanation='固定响应，仅验证恢复流程。')
        assert schema == 'StudyNotes'
        return dict(content='\n\n'.join('## '+t+'\n'+t+
            '固定流程样例。对照来访者与接待人员的关系，辨认说话人和动作主体，选择正确会话表达。检查把自己和对方的动作混淆的错误。'
            for t in self.topics))

    def _plan(self, data):
        nodes = []
        for i, title in enumerate(self.topics):
            refs = ([0] if i < 2 else [1] if i < 4 else [0,1]) if self.supplied else [i]
            if self.supplied:
                needs = [[],[],[],[1,2,3],[4]][i]
            else:
                needs = [[],[1],[1],[1],[2,3,4],[2,3,4]][i]
            if self.invalid_split == 'cycle' and i == 0:
                needs = [len(self.topics)]
            ids = [data['teaching_material_catalog'][j]['chunk_id'] for j in refs]
            if self.invalid_split == 'ref':
                ids = ['not_a_known_source']
            goal = dict(objective_id=f'g{i}', observable_outcome='辨认'+title+'的适用条件',
                required_capability_ids=['choice_exact'], evidence_requirement=['choice'],
                source_chunk_ids=ids, assessment_tasks=[dict(task_form='choice',
                submission=title+'对应的选项',requirements=['分析'+title+'的具体条件'],
                criteria=['正确辨识'+title+'的特征'])])
            nodes.append(dict(node_id=f'n{i+1}',title=title,description='合成流程样例',
                              objectives=[goal],prerequisite_ids=[f'n{x}' for x in needs]))
        return dict(project_id=data['project_id'],draft_revision=data['draft_revision'],
                    plan_version=data['plan_version'],nodes=nodes)


def setup_split(tmp_path, supplied):
    paths = initialize_learning_storage(initialize_storage(V3Paths(tmp_path/'split')))
    model = SplitFixture()
    client = TestClient(create_learning_app(paths,llm=model,preparation_generation_mode='notes-outline-v1'))
    p,_ = create(client,'学习数据库事务' if supplied else '学习商务日语敬语')
    if supplied:
        p = upload(client,p,'# 行读取\n脏读与不可重复读\n\n# 范围\n幻读与隔离级别和具体实现')
    return client,model,paths,p


@pytest.mark.parametrize('supplied',[True,False])
def test_split_recovery_binds_current_sources_and_never_replays(tmp_path,supplied,monkeypatch):
    client,model,paths,initial = setup_split(tmp_path,supplied)
    events = []
    monkeypatch.setattr(diagnostics,'log_event',lambda name,**kw:events.append(kw))
    rid = str(uuid4())
    p = act(client,initial,'confirm_profile',request_id=rid)
    assert p['page_state']=='plan_review'
    assert [e['attempt'] for e in events]==[1,2]
    assert all(e['field_path']==('sections' if supplied else 'nodes.0.goals.0.refs') for e in events)
    assert 'PRIVATE_SENTINEL' not in str(events)
    assert act(client,initial,'confirm_profile',request_id=rid)['plan']==p['plan']
    assert model.call_counts['JointRoute']==2 and len(model.calls)==(4 if supplied else 5)
    with V3Repository(paths) as repo:
        route = repo.conn.execute("SELECT * FROM model_tasks WHERE task_key LIKE 'route:%'").fetchone()
        assert route['status']=='invalid' and route['result_json'] is None
        assert 'PRIVATE_SENTINEL' not in route['repair_json']
        assert 'field_path' in route['repair_json']
        assert repo.conn.execute("SELECT sum(reserved_requests) FROM model_operations").fetchone()[0]==len(model.calls)
    assert act(client,p,'confirm_plan',private_references=[])['frozen']


@pytest.mark.parametrize('invalid',['cycle','ref'])
def test_no_bad_split_or_recursive_retry(tmp_path,invalid):
    client,model,_,initial = setup_split(tmp_path,False)
    model.invalid_split = invalid
    p = act(client,initial,'confirm_profile')
    assert p['page_state']=='profile_review' and not p['plan']
    assert model.call_counts=={'JointRoute':2,'LearningPreparation':1,'StudyNotes':1,'LearningPlan':2}


def test_scope_gate_survives_recovery(tmp_path):
    client,model,_,initial = setup_split(tmp_path,False)
    model.blocked = True
    p = act(client,initial,'confirm_profile')
    assert p['page_state']=='materials_required' and not p['plan']
    assert model.call_counts=={'JointRoute':2,'LearningPreparation':1}


def test_recover_after_save_without_replaying_invalid_route(tmp_path,monkeypatch):
    client,model,paths,initial = setup_split(tmp_path,False)
    old = V3Repository.save_candidate_plan
    def crash(*args,**kwargs):
        old(*args,**kwargs)
        raise RuntimeError('interrupted')
    with monkeypatch.context() as m:
        m.setattr(V3Repository,'save_candidate_plan',crash)
        p = act(client,initial,'confirm_profile')
    assert p['page_state']=='error'
    p = client.post('/projects/'+p['project_id']+'/retry',json={
        'request_id':str(uuid4()),'retry_token':p['retry_token']}).json()
    assert p['page_state']=='plan_review' and len(model.calls)==5
    assert act(client,p,'replan')['page_state']=='plan_review'
    assert len(model.calls)==6 and model.call_counts['LearningPlan']==2


@pytest.mark.parametrize('fault,stage',[('cycle','dag'),('source','reference'),('criteria','goal'),
                                         ('missing','notes'),('extra','goal')])
def test_safe_diagnostics(tmp_path,monkeypatch,fault,stage):
    paths=initialize_learning_storage(initialize_storage(V3Paths(tmp_path/'fail')))
    model=Routes()
    model.fault=fault
    events=[]
    monkeypatch.setattr(diagnostics,'log_event',lambda name,**kw:events.append(kw))
    client=TestClient(create_learning_app(paths,llm=model,preparation_generation_mode='notes-outline-v1'))
    p=act(client,create(client)[0],'confirm_profile')
    assert not p['plan'] and [e['validation_stage'] for e in events]==[stage,stage]
    assert all(set(e)=={'attempt','error_type','field_path','validation_stage'} for e in events)
    assert 'answer_key' not in str(events)


def test_safe_parse_schema_and_ordinal():
    import json
    from app.v3.joint_route import JointRoute
    err=json.JSONDecodeError('PRIVATE_SENTINEL','PRIVATE_SENTINEL',0)
    assert diagnostics.classify(err,'parse')==('parse','json_invalid',())
    with pytest.raises(ValidationError) as error:
        JointRoute.model_validate({'PRIVATE_SENTINEL':1})
    assert diagnostics.classify(error.value,'parse')==('schema','missing',('scope',))
    assert diagnostics._path(('nodes',0,'PRIVATE_SENTINEL'))=='nodes.0.?'
    a=TypeAdapter(Slot)
    assert a.validate_python('2',strict=True)==2
    for invalid in ['02','+2','-2',2.0,True,'0','n1','1.0',' 2']:
        with pytest.raises(ValidationError):
            a.validate_python(invalid,strict=True)


def test_no_split_on_persistent_timeout(tmp_path,monkeypatch):
    import httpx
    from openai import APITimeoutError
    client,model,_,initial = setup_split(tmp_path,True)
    def timeout(schema,messages):
        model.calls.append({'schema':schema})
        raise APITimeoutError(request=httpx.Request('POST','https://example.invalid/fake'))
    monkeypatch.setattr(model,'_invoke',timeout)
    p = act(client,initial,'confirm_profile')
    assert not p['plan'] and p['error_type']=='ModelRequestFailedError'
    assert model.call_counts=={'JointRoute':2}


def test_repair_does_not_echo_private_fields():
    from app.v3.joint_route import JointRoute
    with pytest.raises(ValidationError) as error:
        JointRoute.model_validate({'scope':{},'nodes':[],'sections':[], 'PRIVATE_SENTINEL':'secret'})
    rejection = diagnostics.rejection(error.value,'parse',1)
    assert 'PRIVATE_SENTINEL' not in str(rejection) and 'secret' not in str(rejection)
    assert 'scope.subject_label' in str(rejection)
