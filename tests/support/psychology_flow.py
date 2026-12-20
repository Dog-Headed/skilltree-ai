"""Isolated guest UI benchmark. Synthetic content only, no external services."""
import asyncio
from collections import Counter
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
from threading import Thread
from time import monotonic, sleep

from playwright.sync_api import sync_playwright
import uvicorn

from app.v3.learning_repository import LearningRepository
from deploy.training_demo import create_app, TRAINING_WORK
from tests.day11_support import _payload
from tests.test_selection_flow import ChoiceFixture


STEM = '以下哪个流派最可能用“条件反射”解释恐惧？'
CHOICES = ['精神分析','行为主义','人本主义']
TOPICS = ['工作记忆','主要心理学流派','经典条件反射']
TEXT = ['工作记忆能暂时保持并加工当前任务需要的信息。试想一边记住数字，一边按倒序复述。',
        '理解不同流派时，可以比较各自关注的问题、解释方式和研究方法。',
        '经典条件反射关注刺激之间的联系。先想一想在配对之前和之后，同一个声音分别引发什么反应。']


CASES = {
    '心理学': (TOPICS, TEXT, STEM, CHOICES, '工作记忆与简单复述有什么区别？',
              '行为主义关注学习和行为改变，条件反射可以解释习得的恐惧。'),
    '日语': (['餐厅问候','礼貌点餐','结账请求'],
            ['进店时听到いらっしゃいませ，是店员在欢迎顾客。', '对比口语表达时，要注意对象和礼貌程度。', 'お会計をお願いします可以用来请求结账。'],
            '在餐厅想礼貌地要水，下面哪一句更合适？',['水をくれ','お水をください','水がない'],
            'いらっしゃいませ是谁在说？','お水をください用ください表达请求，对店员比命令式的くれ更礼貌。'),
    'SQL': (['一行记录','分组统计','筛选结果'],
           ['订单表中每一行代表一笔订单。','同一城市的订单可以先分组，再计算每组的统计量。','HAVING 用于对分组结果进行筛选。'],
           '要按城市分组统计所有订单的笔数，每组用哪个表达式？',['SUM(金额)','COUNT(*)','MAX(金额)'],
           '两笔订单各自占几行？','COUNT(*) 统计组内行数。SUM 求和，MAX 取最大值。'),
}


class Course(ChoiceFixture):
    subject='心理学'
    variant='text'

    def _plan(self,data):
        topics, text, *_ = CASES[self.subject]
        plan=super()._plan(data)
        for i,n in enumerate(plan['nodes']):
            n.update(title=topics[i],description=text[i])
            for j,o in enumerate(n['objectives']):
                o['observable_outcome']='辨认'+topics[i]+['的定义','的应用','的例子'][j]
        return plan

    def _invoke(self,schema,messages):
        _, text, stem, choices, _, feedback = CASES[self.subject]
        if schema=='StudyNotes':
            heading=_payload(messages)['section_headings'][0]
            return {'content':heading+'\n'+''.join(text)*2}
        out=super()._invoke(schema,messages)
        if schema=='LearningPreparation':
            out['subject_label']=self.subject
        if schema=='TutorReply':
            data=_payload(messages)
            idx=int(data['node']['node_id'][-1])
            out.pop('teaching_aids',None)
            out['text']=(text[idx]+'\n\n')*6
            if data.get('question'):
                out['text']=feedback if '随堂作答' in data['question'] else text[idx]
            elif idx==1:
                out['text']+='理解检查：'+stem+'\n\n'+'\n\n'.join(
                    f'{k}. {value}' for k,value in zip('ABC',choices))+'\n\n请选择一个选项。'
                if self.variant=='bad':
                    out['teaching_aids']=[dict(kind='not_supported',title='invalid')]
                if self.variant=='valid':
                    out['teaching_aids']=[dict(kind='practice',title='理解检查',question=stem,
                        options=choices,correct=1,explanation=feedback)]
        return out


def instrument():
    for method in ('save_evaluation','save_diagnosis'):
        old=getattr(LearningRepository,method)
        def stamp(*a,fn=old,key=method,**kw):
            result=fn(*a,**kw)
            stamps[key]=monotonic()
            return result
        setattr(LearningRepository,method,stamp)


stamps={}
rows=[]


def run(browser,origin,model,width,delay,variant,updated):
    model.variant=variant
    topics, _, stem, choices, followup, feedback = CASES[model.subject]
    def shot(name, element):
        if target:=os.getenv('SKILLTREE_SHOTS'):
            element.screenshot(path=str(Path(target)/f'{model.subject}-{width}-{variant}-{name}.png'))
    context=browser.new_context(base_url=origin,viewport={'width':width,'height':844 if width<800 else 900},is_mobile=width<800,has_touch=width<800)
    page=context.new_page()
    page.set_default_timeout(15000)
    traffic=[]
    errors=[]
    def track(request):
        path=request.url.split(origin)[-1]
        if request.method=='POST':
            stamps['sent']=monotonic()
            traffic.append('POST '+str(request.post_data_json.get('action',path.split('/')[-1])))
        elif path.startswith('/jobs/'):
            traffic.append('SSE' if path.endswith('/events') else 'job')
        elif path.startswith('/projects'):
            traffic.append('list' if path=='/projects' else 'project')
        else:traffic.append('asset')
    page.on('request',track)
    page.on('pageerror',lambda e:errors.append(type(e).__name__))
    page.add_init_script("""addEventListener('click',e=>{
      if(!e.target.closest('button'))return;
      const t=window.measure={start:performance.now(),origin:scrollY};
      function frame(){
        if(window.measure!==t)return;
        const elapsed=performance.now()-t.start;
        if(document.body.getAttribute('aria-busy')==='true')t.busy??=elapsed;
        const text=document.querySelector('.lesson-body .reading, .lesson-body .markdown, .lesson-body p');
        if(text && text.innerText.trim() && text.offsetHeight && !text.closest('#live-generation')){
          t.readable??=elapsed;t.position??=scrollY;
        }
        if(t.busy!=null && document.body.getAttribute('aria-busy')==='false'){t.ready=elapsed;return;}
        if(elapsed<15000)requestAnimationFrame(frame);
      }
      requestAnimationFrame(frame);
    },true);""")
    loc=page.locator
    def btn(s):return page.get_by_role('button',name=s,exact=True).first
    def action(kind,b,selector=None):
        sleep(.05)
        traffic.clear();stamps.clear()
        before=model.call_counts.copy()
        with page.expect_request(lambda r:r.method=='POST'):
            (btn(b) if isinstance(b,str) else b).click()
        now=stamps.pop('sent')
        page.wait_for_function('()=>window.measure?.ready>0')
        if selector:loc(selector).first.wait_for()
        stat=page.evaluate('window.measure')
        if kind in ('back','back2'):
            if updated:loc('.lesson-body .aid-choice').first.wait_for()
            page.wait_for_timeout(180)
            stat['settled']=page.evaluate('scrollY')
        row=dict(subject=model.subject,width=width,delay=delay,variant=variant,step=kind,
                 **{k:round(v,2) for k,v in stat.items() if k!='start'},
                 requests=dict(Counter(traffic)),models=dict(model.call_counts-before),
                 **{k:round((v-now)*1000,2) for k,v in stamps.items()})
        rows.append(row)
        print(row,flush=True)
        if kind in ('back','back2'):
            assert not row['models']
            assert row['requests']['POST return_to_teaching']==1
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        return row
    page.goto('/')
    loc('#create-form textarea[name=goal]').fill(model.subject+'基础，从'+'到'.join(topics))
    loc('#create-form textarea[name=prior]').fill('零基础')
    for k,b in [('plant','种下这棵树'),('plan','AI 整理学习计划'),('confirm','确认这条路线'),('begin','开始学习')]:
        action(k,b)
    def snapshot(node):
        pid=context.request.get('/projects').json()[0]['project_id']
        data=context.request.get('/projects/'+pid).json()
        assert data['current_node_id']=='step'+str(node)
        turn=data['conversation'][0]
        if updated or 'teaching_ui' in turn:loc('.lesson-body .aid-choice').first.wait_for()
        record=dict(subject=model.subject,step='card'+str(node),width=width,delay=delay,variant=variant,ui='teaching_ui' in turn,
                 check='lesson_check' in turn,options=loc('.lesson-body .aid-choice:visible').count(),
                 question_count=loc('.lesson-body').inner_text().count(stem),completed=len(data['completed_node_ids']))
        rows.append(record);print(record,flush=True)
        if updated:
            assert record['options']>0
            if node==1:assert record['question_count']==1 and record['completed']==1
        return record
    snapshot(0)
    if updated:
        loc('.lesson-body .aid-choice').first.click()
        shot('goal',loc('.lesson-body .lesson-aid').first)
    loc('.composer textarea').fill(followup)
    action('ask',loc('.composer button[type=submit]').inner_text())
    assert loc('.dialogue .aid-choice').count()==0
    quiz='我准备好了，开始小测'
    def choose(bad=False):
        for i in range(3):
            controls=loc('#question-'+str(i)+' .answer-choice')
            controls.nth(2 if i==0 and bad else 0).click()
            if i==1:controls.nth(1).click()
    start=action('quiz',quiz,'#question-2')
    choose()
    back=action('back','先返回教学','.lesson-body')
    if updated:assert all(abs(start['origin']-back[k])<=2 for k in ('position','settled')), (start,back)
    action('reopen',quiz,'#question-2')
    assert loc('#quiz-form input:checked').count()==4
    action('grade','提交这次小测','.result-view')
    action('next','继续学习','.lesson-body')
    snapshot(1)
    if updated:
        answer=loc('.lesson-body .aid-choice').nth(1)
        card=loc('.lesson-body .lesson-aid').first
        assert feedback not in loc('.lesson-body').inner_text()
        assert loc('.lesson-body .aid-choice').all_inner_texts()==choices
        shot('before',card)
        action('respond',answer,'.dialogue .bubble.me')
        assert rows[-1]['requests']['POST ask']==1
        assert feedback in loc('.dialogue').inner_text()
        shot('answered',card)
        shot('feedback',loc('.dialogue').first)
        assert rows[-1]['models'].get('TutorReply')==1
        page.reload();loc('.dialogue .bubble.me').wait_for()
        assert loc('.dialogue .bubble.me').count()==1
        loc('.lesson-body .aid-choice:disabled').nth(2).wait_for()
        assert loc('.lesson-body .aid-choice:disabled').count()==3
    start2=action('quiz2',quiz,'#question-2')
    choose(True)
    page.reload();loc('#question-2').wait_for()
    back2=action('back2','先返回教学','.lesson-body')
    if updated:assert all(abs(start2['origin']-back2[k])<=2 for k in ('position','settled')), (start2,back2)
    snapshot(1)
    action('reopen2',quiz,'#question-2')
    assert loc('#quiz-form input:checked').count()==4
    action('diagnose','提交这次小测','.result-view')
    assert not errors
    context.close()


def main():
    global current_delay
    updated=sys.argv[1]=='new'
    dest=Path(sys.argv[2])
    instrument()
    model=Course()
    current_delay=0
    TRAINING_WORK.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=TRAINING_WORK) as root, socket.socket() as sock:
        for port in range(18820,18879):
            try:sock.bind(('127.0.0.1',port));break
            except OSError:continue
        gateway=create_app(root=root,port=port,llm=model)
        async def app(scope,receive,send):
            if current_delay and scope.get('method')=='POST' and scope.get('path','').endswith('/resume'):
                event=await receive()
                if json.loads(event['body']).get('action')=='return_to_teaching':
                    await asyncio.sleep(current_delay)
                first=[event]
                async def replay():return first.pop() if first else await receive()
                return await gateway(scope,replay,send)
            return await gateway(scope,receive,send)
        server=uvicorn.Server(uvicorn.Config(app,log_level='error',access_log=False))
        thread=Thread(target=server.run,kwargs={'sockets':[sock]},daemon=True)
        thread.start()
        try:
            for _ in range(500):
                if server.started:break
                sleep(.02)
            assert server.started
            with sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=os.environ.get('SKILLTREE_TEST_CHROMIUM','/tmp/chromium'))
                scenarios=[(390,0,'text'),(1440,0,'bad'),(390,3,'bad'),(1440,3,'text'),(768,0,'valid')]
                if updated:
                    scenarios.extend([(390,0,'valid'),(390,0,'text')])
                for i,(width,delay,variant) in enumerate(scenarios):
                    model.subject={5:'日语',6:'SQL'}.get(i,'心理学')
                    current_delay=delay
                    run(browser,'http://127.0.0.1:'+str(port),model,width,delay,variant,updated)
                    dest.write_text(json.dumps(rows,indent=2,ensure_ascii=False))
                browser.close()
        finally:
            server.should_exit=True
            thread.join(10)


if __name__=='__main__':
    main()
