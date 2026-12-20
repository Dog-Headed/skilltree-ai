"""Only fixed transport responses, never contacts the provider."""
import json
from dataclasses import replace
import httpx
from deploy.model_settings import ProviderConfig
from deploy.verify_flash import EXPECTED, check, probe


def test_preflight_short_circuits_unauthorized_or_mismatched_config():
    config=ProviderConfig('DeepSeek',EXPECTED,'https://api.deepseek.com/v1','')
    def no_request(*a,**kw):
        raise AssertionError('preflight must stop here')
    assert 'credential unavailable' in check(config,request=no_request)
    config=replace(config,api_key='synthetic')
    assert 'does not match' in check(replace(config,model='different'),request=no_request)
    assert 'endpoint' in check(replace(config,base_url='https://example.invalid'),request=no_request)


def test_question_check_reports_only_model_shape_and_duration():
    config=ProviderConfig('DeepSeek',EXPECTED,'https://api.deepseek.com/v1','synthetic')
    def catalogue(url,**kw):
        assert url.endswith('/models') and not kw['follow_redirects']
        return httpx.Response(200,json={'data':[{'id':EXPECTED}]})
    def question(url,**kw):
        assert url.endswith('/chat/completions') and not kw['follow_redirects']
        assert kw['json']['model']==EXPECTED
        item=dict(prompt='测试',source_refs=['b1'],max_score=10,options=['甲','乙','丙'],correct_option=1)
        return httpx.Response(200,json={'model':EXPECTED,'choices':[{'message':{'content':json.dumps(item)}}]})
    assert check(config,request=catalogue).startswith('catalogue confirmed')
    result=json.loads(probe(config,request=question))
    assert result['reported']==EXPECTED and result['option_count']==3
    assert result['question_type']=='single_choice' and result['elapsed_ms']>=0
    assert 'synthetic' not in str(result)
