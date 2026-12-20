"""Run from either checkout with its own Python path, one local gateway per run."""
import sys, runpy, subprocess, time, json
from threading import Thread
from pathlib import Path
from uuid import uuid4
import uvicorn
from deploy import training_demo
from tests.day11_support import _payload

here = Path(__file__).resolve().parent
ChoiceFixture = runpy.run_path(str(here.parent/'test_selection_flow.py'))['ChoiceFixture']


class Fixed(ChoiceFixture):
    def _invoke(self, schema, messages):
        if schema == 'StudyNotes':
            headings = _payload(messages)['section_headings']
            return {'content':'\n\n'.join(h+'\n'+('测试讲义，辨认通用学习讲义中的教学材料，区分基础概念、对照条件和综合应用，仅验证流程。'*4) for h in headings)}
        if schema == 'QuizContent' and sys.argv[1]=='before':
            data = _payload(messages)
            self.calls.append({'schema':schema})
            return {k:dict(prompt='请根据讲义找出'+k+'的条件。',options=['甲','乙','丙'],
                           source_refs=['b1'],max_score=10.0,correct_option=1) for k in data['slots']}
        return super()._invoke(schema,messages)


if __name__=='__main__':
    if sys.argv[1:]==['--serve']:
        print('Fixed synthetic content only. Local guest sandbox at http://127.0.0.1:18782/')
        app=training_demo.create_app(root=training_demo.TRAINING_WORK/('flow-'+uuid4().hex),llm=Fixed(),port=18782)
        uvicorn.run(app,host='127.0.0.1',port=18782,log_level='warning')
        raise SystemExit
    mode, repeats, dest = sys.argv[1:]
    assert mode in ('before','after')
    out = Path(dest).resolve()/mode
    out.mkdir(parents=True,exist_ok=True)
    model = Fixed()
    port = 18782
    app = training_demo.create_app(root=training_demo.TRAINING_WORK/('flow-'+uuid4().hex),llm=model,port=port)
    server = uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=port,log_level='error'))
    thread = Thread(target=server.run,daemon=True)
    thread.start()
    try:
        deadline=time.monotonic()+10
        while not server.started and time.monotonic()<deadline:time.sleep(.05)
        assert server.started
        subprocess.run(['node',str(here/'selection_bench.cjs'),f'http://127.0.0.1:{port}',mode,repeats,str(out)],check=True)
    finally:
        server.should_exit=True
        thread.join(10)
        (out/'calls.json').write_text(json.dumps([c['schema'] for c in model.calls]))
