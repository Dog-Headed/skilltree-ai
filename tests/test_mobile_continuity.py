"""Opt-in local Chromium regression. Uses the same synthetic choices as the flow suite."""
import os
import socket
import time
from threading import Thread

import pytest
import uvicorn
from app.v3.learning_api import create_learning_app
from app.v3.runtime_storage import initialize_learning_storage
from app.v3.storage import V3Paths, initialize_storage
from tests.test_selection_flow import ChoiceFixture


@pytest.mark.parametrize('width', [360, 390, 768, 1440])
def test_local_example_and_quiz_return(tmp_path, width):
    sync = pytest.importorskip('playwright.sync_api')
    executable = os.getenv('SKILLTREE_TEST_CHROMIUM')
    if not executable:
        pytest.skip('Set SKILLTREE_TEST_CHROMIUM to run the local browser regression')
    paths = initialize_learning_storage(initialize_storage(V3Paths(tmp_path/'course')))
    model = ChoiceFixture()
    app = create_learning_app(paths, llm=model)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        server = uvicorn.Server(uvicorn.Config(app,log_level='error'))
        thread = Thread(target=server.run,kwargs={'sockets':[sock]},daemon=True)
        thread.start()
        try:
            deadline=time.monotonic()+10
            while not server.started and time.monotonic()<deadline:
                time.sleep(.02)
            assert server.started
            with sync.sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=executable)
                try:
                    page=browser.new_page(viewport={'width':width,'height':844}, reduced_motion='reduce')
                    page.set_default_timeout(8000)
                    page.goto('http://127.0.0.1:'+str(sock.getsockname()[1]))
                    check_home(page)
                    exercise(page, model)
                finally:
                    browser.close()
        finally:
            server.should_exit=True
            thread.join(10)


def check_home(page):
    goal = page.locator('#create-form textarea[name=goal]')
    prior = page.locator('#create-form textarea[name=prior]')
    hint = page.locator('.goal-hint')
    swap = page.get_by_role('button', name='换一批', exact=True)
    cards = page.locator('.preset-button')
    def batch():
        return set(cards.evaluate_all('items=>items.map(x=>x.dataset.idea)'))
    page.locator('.goal-hint[data-phase=still]').wait_for()
    assert '日语' in hint.inner_text() and hint.get_attribute('aria-hidden') == 'true'
    assert not goal.input_value() and not goal.evaluate('t=>t.validity.valid')
    assert swap.get_attribute('type') == 'button'
    original = batch()
    assert len(original) == 3
    page.emulate_media(reduced_motion='no-preference')
    page.locator('.goal-hint[data-phase=typing]').wait_for()
    assert not goal.input_value() and not goal.evaluate('t=>t.validity.valid')
    goal.focus()
    assert hint.is_hidden()
    goal.dispatch_event('compositionstart')
    goal.fill('xin')
    goal.dispatch_event('compositionend')
    goal.fill('')
    assert hint.is_hidden()
    goal.blur()
    page.locator('.goal-hint[data-phase=waiting]').wait_for()
    goal.fill('自己写下的目标')
    prior.fill('刚入门')
    assert hint.is_hidden() and batch()==original
    swap.focus()
    swap.press('Enter')
    assert not original & batch()
    assert goal.input_value()=='自己写下的目标' and prior.input_value()=='刚入门'
    assert swap.evaluate('b=>document.activeElement===b')
    before = batch()
    page.reload()
    cards.first.wait_for()
    assert not before & batch() and hint.is_hidden()
    assert goal.input_value()=='自己写下的目标'
    requests = []
    page.on('request',lambda req:requests.append(req.url) if req.method=='POST' or '/material-packs' in req.url else None)
    # Exercise the real DOM, including the no-storage path. No clock/network
    # dependency or random order assumption. A batch may never overlap its predecessor.
    seen = page.evaluate("""() => {
      Object.defineProperty(window,'sessionStorage',{configurable:true,get(){throw Error('blocked')}});
      const goal=document.querySelector('#create-form textarea[name=goal]');
      const prior=document.querySelector('#create-form textarea[name=prior]');
      const row=document.querySelector('#goal-ideas');
      const swap=document.querySelector('.swap-ideas'), seen={}, height=row.offsetHeight;
      let last=[];
      for(let n=0;n<100;n++){
        const cards=[...row.querySelectorAll('button')], ids=cards.map(c=>c.dataset.idea);
        if(new Set(ids).size!==3 || ids.some(k=>last.includes(k))) throw Error('repeat');
        if(height!==row.offsetHeight || row.scrollWidth>row.clientWidth+1) throw Error('layout');
        for(const card of cards){
          card.click();
          if(prior.value!=='刚入门'||!document.querySelector('.goal-hint').hidden) throw Error('input');
          seen[card.dataset.idea]=[card.querySelector('span').textContent,goal.value];
        }
        const text=goal.value;
        swap.click();
        if(goal.value!==text) throw Error('overwrite');
        last=ids;
        if(Object.keys(seen).length===12 && n>=10) break;
      }
      delete window.sessionStorage;
      return seen;
    }""")
    keywords = {'travel-ja':'日语','bias':'偏差','cash':'利润','budget':'预算','llm':'大模型',
                'sql':'SQL','probability':'质检','logic':'新闻标题','inflation':'钱',
                'python-ledger':'Python','poetry':'古诗','email-tone':'英语'}
    assert set(seen)==set(keywords)
    for key,word in keywords.items():
        title, text=seen[key]
        assert word in text and (word in title or key=='inflation')
    assert not requests and prior.input_value()=='刚入门'
    assert not page.locator('#create-form [name=subject]').count()
    prior.fill('')
    page.emulate_media(reduced_motion='reduce')


def exercise(page, model):
    loc=page.locator
    def btn(label):
        return page.get_by_role('button',name=label,exact=True).first
    goal=loc('#create-form textarea[name=goal]')
    goal.wait_for()
    assert btn('种下这棵树').bounding_box()['y'] < 740
    requests=[]
    page.on('request',lambda r:requests.append(r.url) if '/material-packs/' in r.url else None)
    loc('.preset-button').first.click()
    assert goal.input_value()
    goal.fill('学会识别句式')
    page.wait_for_load_state('networkidle')
    assert goal.input_value()=='学会识别句式'
    assert not requests
    for label in ('种下这棵树','AI 整理学习计划','确认这条路线','开始学习','我准备好了，开始小测'):
        btn(label).click()
    loc('#question-2').wait_for()
    loc('#question-1 .answer-choice').first.click()
    assert '已选 1 项' in loc('.picked-count').inner_text()
    loc('#question-2 .answer-choice').first.click()
    calls = model.call_counts.copy()
    btn('先返回教学').click()
    btn('我准备好了，开始小测').click()
    loc('#question-2').wait_for()
    assert loc('#question-2 input:checked').count()==1
    assert loc('#question-1 input:checked').count()==1
    assert page.evaluate('scrollY>0 && document.documentElement.scrollWidth<=innerWidth+1')
    assert loc('#question-2').bounding_box()['y'] < page.viewport_size['height']
    btn('回看讲解').click()
    btn('我准备好了，开始小测').wait_for()
    assert model.call_counts==calls

    # A held POST must not hold the reader. No Tutor writes while authority
    # to ask/submit is being reconciled. Keep the scroll chosen during it.
    btn('我准备好了，开始小测').click()
    loc('#question-2').wait_for()
    pending=[]
    page.route('**/resume',lambda r:pending.append(r))
    with page.expect_request('**/resume'):
        btn('先返回教学').click()
    loc('#return-sync').wait_for()
    loc('.lesson-body p').first.wait_for()
    assert len(pending)==1 and pending[0].request.post_data_json['assessment_id']
    assert not loc('.composer').count()
    page.evaluate("window.scrollTo({top:0,behavior:'instant'})")
    page.mouse.move(190,410)
    page.mouse.wheel(0,180)
    until=time.monotonic()+3
    while page.evaluate('scrollY')<=50 and time.monotonic()<until:
        page.wait_for_timeout(20)
    assert page.evaluate('scrollY')>50
    pos=page.evaluate('scrollY')
    pending.pop().continue_()
    btn('我准备好了，开始小测').wait_for()
    assert abs(page.evaluate('scrollY')-pos)<12
    assert model.call_counts==calls
    page.unroute('**/resume')
    btn('我准备好了，开始小测').click()
    loc('#question-2').wait_for()
    # Playwright request interception also exercises the GET recovery failure.
    page.route('**/projects/**',lambda r:r.abort())
    btn('先返回教学').click()
    btn('回到本机答题稿').wait_for()
    assert '尚未确认' in loc('#return-sync').inner_text()
    assert loc('.lesson-body p').first.is_visible()
    assert not loc('.composer').count()
    page.unroute('**/projects/**')
    btn('回到本机答题稿').click()
    assert loc('#question-2 input:checked').count()==1
    assert model.call_counts==calls
