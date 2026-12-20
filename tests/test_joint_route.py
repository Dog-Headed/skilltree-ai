"""Fixed outputs exercise the real route transaction; no network."""
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from openai import APITimeoutError

from app.v3.learning_api import create_learning_app
from app.v3.materials import MaterialService
from app.v3.repository import V3Repository
from app.v3.runtime_storage import initialize_learning_storage
from app.v3.storage import V3Paths, initialize_storage
from tests.day11_support import _payload
from tests.test_goal_first import act, create, upload
from tests.test_selection_flow import ChoiceFixture


class Routes(ChoiceFixture):
    joint_routes = True
    fault = None

    def _plan(self, data):
        plan=super()._plan(data)
        for node in plan['nodes']:
            for objective in node['objectives']:
                objective['observable_outcome']='辨认一般过去时的肯定句'
        return plan

    def _invoke(self, schema, messages):
        if schema != 'JointRoute':
            return super()._invoke(schema, messages)
        self.calls.append({'schema':schema})
        supplied = _payload(messages)['user_material_catalog']
        if self.fault == 'timeout' and len(self.calls)==1:
            raise APITimeoutError(request=httpx.Request('POST','https://example.invalid/fake'))
        scope = dict(subject_label='英语', topic='过去时', bounded_goal='辨析两种句式',
            scope_in=['肯定句','否定句'], evaluation_capabilities=['choice_exact'],
            basis='provided_material' if supplied else 'general_knowledge', explanation='先分别学习，再对照。')
        if self.fault == 'unsupported':
            scope['basis']='unsupported'
            return dict(scope=scope, sections=[], nodes=[])
        sections=['一般过去时的肯定句要用过去式。例如 I walked home 是过去的事，不能写 walk。请选出描述昨天回家的正确句式。',
                  '否定句中 did not 后接原形，例如 I did not walk home。不能写 walked。请选出否定句中正确的动词形式。']
        def node(title, needs, refs):
            return dict(title=title, description='辨析句式的构成', needs=needs, goals=[dict(
                target='区分'+title+'的动词形式', refs=refs, submission='正确的句式选项',
                requirements=['根据时间和肯否定选出动词形式'], criteria=['过去时与助动词的使用正确'])])
        nodes=[node('肯定句',[],[1]),node('否定句',[],[1 if supplied else 2]),
               node('对照两种句式',[1,2],[1] if supplied else [1,2])]
        if self.fault=='cycle': nodes[0]['needs']=[3]
        if self.fault=='source': nodes[0]['goals'][0]['refs']=[9]
        if self.fault=='missing': sections.pop()
        if self.fault=='shift': sections[0]+='\n# 新章节\n错位'
        if self.fault=='criteria': nodes[0]['goals'][0]['criteria']=['待定']
        if self.fault=='extra': nodes[0]['goals'][0]['answer_key']='A'
        if self.fault=='repair' and len(self.calls)==1:nodes.pop(0)
        return dict(scope=scope,sections=[] if supplied else sections,nodes=nodes)


@pytest.fixture
def setup(tmp_path):
    paths=initialize_learning_storage(initialize_storage(V3Paths(tmp_path/'runtime')))
    model=Routes()
    client=TestClient(create_learning_app(paths,llm=model,preparation_generation_mode='notes-outline-v1'))
    return client, model, paths


@pytest.mark.parametrize('supplied',[True, False])
def test_joint_route_bound_and_frozen_once(setup,supplied):
    client,model,paths=setup
    p,_=create(client)
    if supplied:p=upload(client,p,'过去时的肯定句使用 walked，否定句使用 did not walk。')
    rid=str(uuid4())
    review=act(client,p,'confirm_profile',request_id=rid)
    assert review['page_state']=='plan_review'
    assert act(client,p,'confirm_profile',request_id=rid)['plan']==review['plan']
    assert model.call_counts=={'JointRoute':1}
    with V3Repository(paths) as repo:
        nodes=repo.get_project(p['project_id'])['candidate_plan']['nodes']
        catalog=MaterialService(repo).catalog(p['project_id'])
        assert nodes[-1]['prerequisite_ids']==['n1','n2']
        assert nodes[-1]['objectives'][0]['source_chunk_ids']==[c['chunk_id'] for c in catalog]
    frozen=act(client,review,'confirm_plan',private_references=[])
    assert frozen['frozen']
    assert model.call_counts=={'JointRoute':1}
    if not supplied:
        start=client.post('/projects/'+p['project_id']+'/begin',json={'request_id':str(uuid4())}).json()
        assert start['page_state']=='learning'
        assert act(client,start,'start_quiz')['page_state']=='quiz'


@pytest.mark.parametrize('fault',['cycle','source','missing','shift','criteria','extra'])
def test_invalid_drafts_never_saved(setup,fault):
    client,model,paths=setup
    model.fault=fault
    p=act(client,create(client)[0],'confirm_profile')
    assert p['page_state']=='profile_review' and not p['plan']
    assert model.call_counts=={'JointRoute':2}
    with V3Repository(paths) as repo:
        assert not repo.list_sources(p['project_id'])


@pytest.mark.parametrize('fault',['repair','timeout'])
def test_budget_and_retry(setup,fault):
    client,model,paths=setup
    model.fault=fault
    p=act(client,create(client)[0],'confirm_profile')
    assert p['page_state']=='plan_review'
    assert model.call_counts=={'JointRoute':2}
    with V3Repository(paths) as repo:
        row=repo.conn.execute("SELECT requests,network_retries,output_repairs FROM model_tasks").fetchone()
        assert tuple(row)==(2,int(fault=='timeout'),int(fault=='repair'))


@pytest.mark.parametrize('cls,method',[(MaterialService,'import_text'),(V3Repository,'save_candidate_plan')])
def test_crash_after_write_recovers_durable_route(setup,monkeypatch,cls,method):
    client,model,paths=setup
    old=getattr(cls,method)
    def crash(*a,**kw):
        old(*a,**kw)
        raise RuntimeError('after commit')
    with monkeypatch.context() as m:
        m.setattr(cls,method,crash)
        p=act(client,create(client)[0],'confirm_profile')
    assert p['page_state']=='error'
    p=client.post('/projects/'+p['project_id']+'/retry',
        json={'request_id':str(uuid4()),'retry_token':p['retry_token']}).json()
    assert p['page_state']=='plan_review'
    assert model.call_counts=={'JointRoute':1}
    with V3Repository(paths) as repo:
        assert len(repo.list_sources(p['project_id']))==1


def test_no_material_and_scope_gate(setup):
    client,model,_=setup
    assert act(client,create(client,'本公司报销规定')[0],'confirm_profile')['page_state']=='materials_required'
    assert not model.calls
    model.fault='unsupported'
    p=act(client,create(client)[0],'confirm_profile')
    assert p['page_state']=='materials_required' and not p['plan']


def test_same_inputs_reuse_only_notes_then_upload_invalidates(setup):
    client,model,_=setup
    p=act(client,create(client)[0],'confirm_profile')
    p=act(client,p,'replan')
    assert p['page_state']=='plan_review'
    assert model.call_counts=={'JointRoute':1,'LearningPlan':1}
    p=upload(client,p)
    assert 'confirm_plan' not in p['allowed_actions']
    p=act(client,p,'replan')
    assert p['learning_basis']=='provided_material' and model.call_counts['JointRoute']==2
