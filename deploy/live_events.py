"""Authenticated read-only SSE subscriptions to one durable background job."""
import asyncio
import json
import time
from fastapi.responses import StreamingResponse


async def serve_events(gateway, scope, receive, send, job_id, account, token):
    headers=dict(scope['headers'])
    origin=headers.get(b'origin',b'').decode('latin1')
    if headers.get(b'sec-fetch-site')==b'cross-site' or (origin and origin.rstrip('/')!=gateway.origin):
        return await gateway.reply(send,403,{'error':{'code':'invalid_origin','message':'请从当前页面查看任务。'}})
    job=await asyncio.to_thread(gateway.jobs.public,job_id,account)
    if job is None:
        return await gateway.reply(send,404,{'error':{'code':'not_found','message':'任务不存在。'}})
    connections=gateway.live_connections
    if connections.get(account,0)>=2:
        return await gateway.reply(send,429,{'error':{'code':'stream_limit','message':'请保留最多两个实时查看窗口。'}})
    connections[account]=connections.get(account,0)+1

    async def events():
        start=heartbeat=authenticated=time.monotonic();last=None;last_frame=None
        yield 'retry: 1500\n\n'
        while time.monotonic()-start<1200 and not gateway.runner.stopping:
            now=time.monotonic()
            if gateway.auth and now-authenticated>=2:
                if await asyncio.to_thread(gateway.auth.session,token)!=account:
                    yield 'event: closed\ndata: {}\n\n';return
                authenticated=now
            job=await asyncio.to_thread(gateway.jobs.public,job_id,account)
            if job is None:
                yield 'event: closed\ndata: {}\n\n';return
            if job['state'] not in ('queued','running'):
                # If a last card and the job finish between polls, deliver the
                # canonical teaching payload in the same slot before closing.
                result=job.get('result')
                tutor=result.get('tutor') if isinstance(result,dict) else None
                if (job['state']=='completed' and isinstance(result,dict) and result.get('page_state') in ('learning','exploring')
                        and last_frame and last_frame.get('stage')=='teaching'
                        and (last_frame.get('text') or last_frame.get('assembling_cards') or last_frame.get('teaching_ui'))
                        and isinstance(tutor,dict) and isinstance(tutor.get('text'),str)):
                    final={'state':'completed','stage':'teaching','text':tutor['text']}
                    if tutor.get('teaching_ui'):final['teaching_ui']=tutor['teaching_ui']
                    yield 'event: progress\ndata: '+json.dumps(final,ensure_ascii=False,separators=(',',':'))+'\n\n'
                yield 'event: done\ndata: '+json.dumps({'state':job['state']})+'\n\n';return
            progress=await asyncio.to_thread(gateway.jobs.public_progress,job_id,account)
            value={'state':job['state'],'position':job['position'],**(progress or {})}
            encoded=json.dumps(value,ensure_ascii=False,separators=(',',':'))
            if encoded!=last:
                # Each frame is a full bounded snapshot. Reconnection needs no
                # replay of raw model tokens or a second inference request.
                yield 'event: progress\ndata: '+encoded+'\n\n'
                last=encoded;last_frame=value;heartbeat=now
            elif now-heartbeat>=10:
                yield ': keepalive\n\n';heartbeat=now
            finished = getattr(gateway.runner, "completions", {}).get(job_id)
            if finished is None:
                await asyncio.sleep(.06)
            else:
                try:
                    await asyncio.wait_for(finished.wait(), timeout=.25)
                except asyncio.TimeoutError:
                    pass
        yield 'event: closed\ndata: {}\n\n'

    try:
        await StreamingResponse(events(),media_type='text/event-stream',headers={
            'Cache-Control':'no-store, no-transform','X-Accel-Buffering':'no'})(scope,receive,send)
    finally:
        count=connections.get(account,1)-1
        if count:connections[account]=count
        else:connections.pop(account,None)
