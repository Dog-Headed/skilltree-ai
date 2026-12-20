/* Server-validated public snapshots only; canonical DTOs still drive learning. */
'use strict';
(() => {
  const labels={working:'正在准备这次学习…',scope:'正在确认学习范围…',notes:'正在整理学习资料…',
    plan:'正在安排学习路线…',teaching:'正在为你展开讲解…',quiz:'正在准备这一节的小测…',
    grade:'正在核对作答与评分…',diagnosis:'正在判断下一步学习安排…',review:'正在核对题目与反馈…',checking:'正在整理生成内容…'};
  let active=null;
  function clear() { active?.stop(); active=null; }
  function watch(jobId,{onProgress,onDone}={}) {
    clear();
    const source=typeof EventSource==='function'?new EventSource('/jobs/'+encodeURIComponent(jobId)+'/events'):null;
    let errors=0,stopped=false,label='';
    const handle={get label(){return label;},stop(){if(stopped)return;stopped=true;source?.close();}};
    active=handle;
    source?.addEventListener('progress',event=>{
      if(stopped || active!==handle)return;
      let value;try{value=JSON.parse(event.data);}catch{return;}
      label=value.state==='queued'?'正在排队 · 等待位置第 '+(Number(value.position)||1)+' 位':labels[value.stage]||labels.working;
      const busy=document.getElementById('busy-text');if(busy)busy.textContent=label;
      onProgress?.(value);errors=0;
    });
    source?.addEventListener('done',()=>{handle.stop();onDone?.();});
    source?.addEventListener('closed',()=>{handle.stop(); onProgress?.(null);});
    if(source)source.onerror=()=>{if(++errors>=3)handle.stop();};
    return handle;
  }
  addEventListener('pagehide',clear);
  window.SkillTreeLive={watch,clear};
})();
