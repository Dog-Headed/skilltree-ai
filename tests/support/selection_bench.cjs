const {chromium}=require('playwright');
const fs=require('node:fs/promises'), assert=require('node:assert/strict');
(async()=>{
 const [url,mode,repeats,out]=process.argv.slice(2), modern=mode==='after';
 const browser=await chromium.launch({headless:true,executablePath:process.env.SKILLTREE_TEST_CHROMIUM});
 try {
  for(let round=0;round<Number(repeats);round++) for(const width of [390,1440]){
   const context=await browser.newContext({viewport:{width,height:width===390?844:900}});
   const page=await context.newPage(), rows=[], errors=[],writes=[];
   page.on('pageerror',e=>errors.push(e.message));
   page.on('request',r=>{if(r.method()==='POST')writes.push(r.postDataJSON()?.action||new URL(r.url()).pathname.split('/').pop())});
   page.setDefaultTimeout(11000);
   const loc=s=>page.locator(s), btn=name=>page.getByRole('button',{name,exact:true}).first();
   const prefix=out+'/'+width+'-'+round;
   await page.addInitScript(()=>{
     addEventListener('click',e=>{
       if(!e.target.closest('button'))return;
       const t=window.timings={start:performance.now()};
       function frame(){
         if(t!==window.timings)return;
         const elapsed=performance.now()-t.start;
         if(document.body?.getAttribute('aria-busy')==='true'){
           t.busyFrame??=elapsed;
           if(document.querySelector('#live-generation-text')?.textContent)t.firstText??=elapsed;
         }else if(t.busyFrame!=null){t.readyFrame=elapsed;return}
         if(elapsed<13000)requestAnimationFrame(frame);
       }
       requestAnimationFrame(frame);
     },true);
   });
   async function overflow(){
     assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'page overflow');
   }
   async function run(key,control,ready){
     const sent=page.waitForRequest(r=>r.method()==='POST');
     await (typeof control==='string'?btn(control):control).click();
     await sent;
     await loc('body[aria-busy=false]').waitFor();
     if(ready)await loc(ready).first().waitFor();
     await page.evaluate(()=>new Promise(requestAnimationFrame));
     const times=await page.evaluate(()=>({...window.timings,complete:performance.now()-window.timings.start}));
     rows.push({key,...times}); await overflow();
     console.log(width,round,key,Math.round(times.complete));
   }
   try {
     await page.goto(url,{waitUntil:'domcontentloaded'});
     await loc('#create-form textarea[name=goal]').waitFor();
     rows.push({key:'coldForm',complete:await page.evaluate(()=>performance.now())});
     if(!round)await page.screenshot({path:prefix+'-home.png'});
     await loc('#create-form textarea[name=goal]').fill(['读懂股票价格涨跌','区分英语时态','理解信号采样'][round%3]);
     await loc('#create-form textarea[name=prior]').fill('零基础');
     await run('plant','种下这棵树');
     await run('plan','AI 整理学习计划');
     await run('confirm','确认这条路线');
     const ready='.lesson-body .aid-choice:enabled';
     await run('begin','开始学习',ready);
     if(!round)await page.screenshot({path:prefix+'-lesson.png'});
     const quiz='我准备好了，开始小测', submit='提交这次小测';
     async function answer(wrong){
       for(let i=0;i<3;i++){
         const choices=loc('#question-'+i+' .answer-choice');
         await choices.nth(wrong&&i===0?2:0).click();
         if(await loc('#question-'+i+' input[type=checkbox]').count())await choices.nth(1).click();
       }
     }
     await run('quiz',quiz,'#question-2');
     if(!round)await page.screenshot({path:prefix+'-quiz.png'});
     await run('back','先返回教学',ready);
     await run('cached',quiz,'#question-2');
     await answer(false);
     await run('grade',submit,'.result-view');
     if(!round)await page.screenshot({path:prefix+'-result.png'});
     if(modern){
       await run('next','继续学习',ready);
       for(const q of ['刚才的条件是什么？','这个条件换一下还成立吗？']){
         await loc('.composer textarea').fill(q);
         await run('ask',loc('.composer button[type=submit]'),ready);
       }
       const aids=loc('.lesson-body .lesson-aid'), pick=(n,i)=>aids.nth(n).locator('.aid-choice').nth(i);
       let n=writes.length;
       await pick(0,0).click();assert.equal(writes.length,n);
       await run('single',btn('确认并发送'),ready);
       await pick(1,0).click();assert.equal(writes.length,n+1);
       await run('multi',pick(1,1),ready);
       await run('fill',pick(2,2),'.composer');
       assert.equal(writes.length,n+3);
       await page.reload();
       await loc('.lesson-body .aid-choice:disabled').first().waitFor();
       assert.equal(await loc('.lesson-body .aid-choice:disabled').count(),9);
       assert.equal(await loc('.dialogue .bubble.me').count(),5);
       await run('secondQuiz',quiz,'#question-2');
       await run('backWithHistory','先返回教学','.composer');
       assert.equal(await loc('.dialogue .bubble.me').count(),5);
       await run('secondCached',quiz,'#question-2');
       await answer(true);
       await run('diagnosis',submit,'.result-view');
       await run('remediate','开始针对性补弱','.lesson-body .markdown, .lesson-body p');
       await run('retryQuiz',quiz,'#question-2');
       await answer(false);await run('retryGrade',submit,'.result-view');
       await run('third','继续学习',ready);
       await run('pause','休息，保留当前进度');
       const deepLink=page.url();await page.goto('about:blank');await page.goto(deepLink);
       await loc(ready).first().waitFor();
       assert.ok((await loc('body').innerText()).includes('综合应用'));
       await run('lastQuiz',quiz,'#question-2');
       await answer(false);await run('finish',submit,'.result-view');
       await btn('查看学习小结').click();
       await page.getByRole('heading',{name:'这次学习已经完成',exact:true}).waitFor();
     }
     assert.deepEqual(errors,[]);
     await fs.writeFile(prefix+'.json',JSON.stringify({width,round,rows,writes,errors},null,2));
   } catch(e){
     console.error((await loc('body').innerText()).slice(-620),errors);
     await page.screenshot({path:prefix+'-error.png'});
     throw e;
   }finally{await context.close()}
  }
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
