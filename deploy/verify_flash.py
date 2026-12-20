"""Verify the SkillTree platform model catalogue without logging credentials."""
from urllib.parse import urlsplit
import httpx
from .model_settings import platform_configs

EXPECTED = 'deepseek-flash'


def check(config, *, request=httpx.get):
    url=urlsplit(config.base_url)
    if (url.scheme!='https' or url.netloc!='api.deepseek.com' or url.path.rstrip('/') not in ('','/v1')
            or url.query or url.fragment):
        return 'blocked: verify the configured DeepSeek endpoint independently'
    if not config.api_key.strip():
        return 'blocked: SkillTree platform credential unavailable'
    if config.model != EXPECTED:
        return 'blocked: configured model does not match deepseek-flash'
    try:
        response=request(config.base_url.rstrip('/')+'/models',timeout=15,follow_redirects=False,
                         headers={'Authorization':'Bearer '+config.api_key})
        if response.status_code!=200:
            return 'blocked: model catalogue returned HTTP '+str(response.status_code)
        if EXPECTED not in {item['id'] for item in response.json()['data']}:
            return 'blocked: deepseek-flash missing from model catalogue'
    except (httpx.HTTPError,ValueError,KeyError,TypeError):
        return 'blocked: model catalogue could not be verified'
    return 'catalogue confirmed: deepseek-flash'



def probe(config, *, request=httpx.post):
    """One explicit, non-streaming smoke question. No app or account writes."""
    import json
    import re
    from time import perf_counter
    from app.v3.quiz_content import SingleChoiceContent
    started=perf_counter()
    try:
        response=request(config.base_url.rstrip('/')+'/chat/completions',timeout=60,follow_redirects=False,
            headers={'Authorization':'Bearer '+config.api_key},json={
                'model':EXPECTED, 'thinking':{'type':'disabled'},'temperature':0,'max_tokens':400,
                'response_format':{'type':'json_object'},'messages':[{'role':'user','content':
                 '根据材料 b1「在同一段时间里，采样率越高，采到的样本越多」，出一道中文单选题。'
                 '只返回 JSON 对象，字段为 prompt、options（三个不同字符串）、correct_option（从1计的正确位置）、'
                 'max_score（10）、source_refs（["b1"]）。'}]})
        if response.status_code!=200:
            return 'blocked: smoke question returned HTTP '+str(response.status_code)
        data=response.json()
        model=data['model']
        if not isinstance(model,str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,80}',model):
            return 'blocked: response model unavailable'
        if model not in (EXPECTED,'deepseek-v4.1-flash-1214'):
            return 'blocked: response model mismatch'
        item=SingleChoiceContent.model_validate_json(data['choices'][0]['message']['content'])
        if len(item.options)!=3 or len(set(item.options))!=3 or item.source_refs!=['b1']:
            return 'blocked: unexpected options or reference'
        return json.dumps(dict(requested=EXPECTED,reported=model,question_type='single_choice',
            option_count=len(item.options),elapsed_ms=round((perf_counter()-started)*1000)))
    except (httpx.HTTPError,ValueError,IndexError,KeyError,TypeError):
        return 'blocked: smoke question failed or malformed'


if __name__=='__main__':
    from argparse import ArgumentParser
    parser=ArgumentParser()
    parser.add_argument('--question',action='store_true',help='After verification, request one single-choice example')
    args=parser.parse_args()
    config=platform_configs()['deepseek']
    result=check(config)
    print(result)
    if not result.startswith('catalogue confirmed'):
        raise SystemExit(1)
    if args.question:
        result=probe(config)
        print(result)
        raise SystemExit(int(result.startswith('blocked:')))
