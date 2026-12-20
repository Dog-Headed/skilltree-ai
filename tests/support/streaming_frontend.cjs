const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
(async()=>{
 const [baseURL,pid,size,evidence]=process.argv.slice(2),width=Number(size);
 const browser=await chromium.launch({headless:true,...(process.env.SKILLTREE_TEST_CHROMIUM
   ? {executablePath:process.env.SKILLTREE_TEST_CHROMIUM,args:['--no-sandbox','--disable-dev-shm-usage']}
   : {channel:process.env.SKILLTREE_TEST_BROWSER_CHANNEL||'msedge'})});
 const context=await browser.newContext({baseURL,viewport:{width,height:width===390?844:960}});
 try {
  const login=await context.request.post('/auth/login',{headers:{Origin:baseURL,'X-SkillTree-Login':'1'},data:{account:'stream-browser@example.test',password:'test-password-2026'}});
  assert.equal(login.status(),200);
  const page=await context.newPage(),errors=[],writes=[];
  page.on('pageerror',e=>errors.push(e.message));page.on('request',r=>{if(r.method()==='POST'&&new URL(r.url()).pathname.includes('/projects/'))writes.push(r.url());});
  let release, ready;
  const emptyReceived=new Promise(r=>ready=r), hold=new Promise(r=>release=r);
  if(width===390) await page.route('**/jobs/active',async route=>{
    const response=await route.fetch();
    assert.ok(!(await response.json()).job);
    ready();
    await hold;
    await route.fulfill({response});
  },{times:1});
  await page.addInitScript(()=>{
    addEventListener('click',e=>{
      if(e.target.closest('button'))window.lessonTimes={start:performance.now()};
    },true);
    new MutationObserver(()=>{
      const times=window.lessonTimes, live=document.querySelector('#live-generation');
      if(!times||!live)return;
      const ms=performance.now()-times.start;
      times.waiting??=ms;
      if(live.querySelector('#live-generation-text')?.textContent)times.firstText??=ms;
      if(live.querySelector('.lesson-aid'))times.firstCard??=ms;
    }).observe(document,{childList:true,subtree:true,characterData:true});
  });
  await page.goto('/#/p/'+pid+'/learn');
  if(width===390)await Promise.race([emptyReceived,page.waitForTimeout(10000).then(()=>{throw Error('missing initial lookup')})]);
  await page.getByRole('button',{name:'开始学习',exact:true}).click();
  const live=page.locator('#live-generation'),text=page.locator('#live-generation-text');
  const cards=live.locator('.lesson-aid');
  const waitForCount=(n)=>page.waitForFunction(n=>document.querySelectorAll('#live-generation .lesson-aid').length===n,n);
  await page.locator('.lesson-sheet > #live-generation.lesson-body').waitFor();
  assert.equal(await page.locator('.main-inner > #live-generation').count(),0);
  assert.equal(await text.textContent(),'');
  release();
  await page.waitForFunction(()=>document.getElementById('live-generation-text')?.textContent.length>100);
  const opening=await page.evaluate(()=>window.lessonTimes);
  const before=(await text.textContent()).length;
  await page.waitForFunction(n=>document.getElementById('live-generation-text')?.textContent.length>n+25,before);
  assert.equal(await live.locator('img').count(),0);assert.equal(await page.evaluate(()=>window.streamInjected),undefined);
  // Refresh subscribes to the saved task instead of repeating begin.
  await page.reload();await page.locator('.lesson-sheet > #live-generation.lesson-body').waitFor();
  await page.waitForFunction(n=>document.getElementById('live-generation-text')?.textContent.length>=n,before);
  await waitForCount(1);
  assert.equal(await cards.count(),1);
  assert.equal(await live.locator('#live-generation-aids').getAttribute('inert'),'true');
  await page.screenshot({path:evidence+'/live-teaching.png',fullPage:true});
  await waitForCount(2);
  await live.waitFor({state:'hidden',timeout:20000});
  assert.equal(writes.filter(u=>u.endsWith('/begin')).length,1);
  const finalOpening=page.locator('.lesson-body .lesson-aid');
  await finalOpening.nth(1).waitFor();
  assert.equal(await finalOpening.count(),2);
  await finalOpening.first().getByRole('button',{name:'赋值后'}).click();
  assert.equal(await finalOpening.first().getByRole('button',{name:'赋值后'}).getAttribute('aria-pressed'),'true');
  const question='请用一个生活中的例子解释。';
  await page.locator('textarea[name="question"]').fill(question);
  await page.locator('.composer button[type="submit"]').click();
  await page.locator('.dialogue > #live-generation.bubble.tutor').waitFor();
  assert.equal(await page.locator('.dialogue > .bubble.me p').last().textContent(),question);
  assert.equal(await page.locator('.main-inner > #live-generation').count(),0);
  await waitForCount(1);
  await page.screenshot({path:evidence+'/live-ask.png',fullPage:true});
  await waitForCount(2);
  await live.evaluate(el=>el.scrollIntoView({block:'start',behavior:'instant'}));
  const top=(await live.boundingBox()).y;
  await live.waitFor({state:'hidden',timeout:20000});
  const followUp=await page.evaluate(()=>({...window.lessonTimes,completed:performance.now()-window.lessonTimes.start}));
  const finalBubble=page.locator('.dialogue > .bubble.tutor').last();
  await finalBubble.locator('.lesson-aid').nth(1).waitFor();
  assert.equal(await finalBubble.locator('.lesson-aid').count(),2);
  assert.ok(Math.abs((await finalBubble.boundingBox()).y-top)<45,'Final reply displaced the scrolled-to draft');
  let view=await (await context.request.get('/projects/'+pid)).json();assert.equal(view.conversation.length,2);
  await page.reload();await page.locator('.composer').waitFor();assert.equal(await live.isVisible(),false);
  assert.equal(await page.evaluate(()=>window.streamInjected),undefined);
  // EventSource unavailable: show an inline waiting reply, then read the saved result without posting again.
  await page.addInitScript(()=>{window.EventSource=undefined;});await page.reload();
  await page.locator('textarea[name="question"]').fill('再举一个不同的例子。');await page.locator('.composer button[type="submit"]').click();
  await page.locator('.dialogue > #live-generation.bubble.tutor').waitFor();
  assert.equal(await text.textContent(),'');
  release();
  await live.waitFor({state:'hidden',timeout:20000});
  view=await (await context.request.get('/projects/'+pid)).json();assert.equal(view.conversation.length,3);
  assert.equal(writes.length,3);assert.deepEqual(errors,[]);
  await page.screenshot({path:evidence+'/final-teaching.png',fullPage:true});
  await fs.writeFile(evidence+'/result.json',JSON.stringify({width,opening,followUp,writes:writes.length,conversation:view.conversation.length,noScriptErrors:true,reloadNoDuplicate:true,pollFallback:true,cardsStreamedInReply:true},null,2));
 } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exit(1);});
