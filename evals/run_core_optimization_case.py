"""Explicit, bounded acceptance on the previous public two-material case.

Default is an inert preflight: no settings/keys, provider or ledger are opened.
--live is root's approved batch only: <=6 attempts and <=2 CNY, no retry. A failed
stage stops the run; it cannot silently repair responses or reuse an old budget.
"""
import argparse
import asyncio
from dataclasses import replace
import json
from pathlib import Path
import time

import httpx

from app.config import load_settings
from app.main import create_app
from app.technical_analysis import SYSTEM_PROMPT, bounded_message
from app.technical_sources import TechnicalSource, source_units
from evals.live_acceptance_guard import GuardedFlashTransport

BASELINE=Path('docs/engineering/evidence/complete-demo-2026-10-25/real-brief.json')


def write(path,value):
    with path.open('x',encoding='utf8') as stream:
        json.dump(value,stream,ensure_ascii=False,indent=2,allow_nan=False)
        stream.write('\n')


def inputs():
    old=json.loads(BASELINE.read_text(encoding='utf8'))
    bodies=[]
    for analysis in old['analyses']:
        source={k:v for k,v in analysis['source_snapshot'].items() if k!='source_hash'}
        bodies.append(dict(source=source,confirmed=True,need_context=old['need_context'],conditions=old['conditions']))
    return old,bodies


def preflight():
    old,bodies=inputs();items=[]
    for body in bodies:
        source=body['source']
        units=source_units(TechnicalSource.model_validate(source))
        message=bounded_message(dict(need_context=body['need_context'],conditions=body['conditions'],
            source={k:source[k] for k in ('source_id','kind','title','coverage')},source_units=units))
        wire=bounded_message(dict(model='deepseek-flash',messages=[dict(role='system',content=SYSTEM_PROMPT),dict(role='user',content=message)],
            response_format={'type':'json_object'},thinking={'type':'disabled'},max_tokens=4096))
        items.append(dict(source_id=source['source_id'],kind=source['kind'],units=len(units),request_bytes=len(wire.encode('utf8'))))
    return dict(mode='offline_preflight',provider_calls=0,settings_loaded=False,max_attempts=6,budget_cny=2,
        constructed_scenario=True,materials=items,condition_count=len(old['conditions']))


async def run_live(output, continue_route=None):
    check=preflight();settings=load_settings()
    if not settings.configured:raise RuntimeError('Model is not configured; no provider request was made.')
    if settings.model!='deepseek-flash':raise RuntimeError('Approved model is Flash only; no provider request was made.')
    output.mkdir(parents=True,exist_ok=False)
    write(output/'preflight.json',check)
    old,bodies=inputs();results=[];events=[];started=time.perf_counter()
    if continue_route is not None:
        if continue_route.resolve().parent!=output.resolve().parent:
            raise RuntimeError('Manual continuation must share the original batch ledger directory.')
        for index in range(1,len(bodies)+1):
            prior=json.loads((continue_route/f'analysis-{index}-v1.json').read_text(encoding='utf8'))
            if prior['status_code']!=200:raise RuntimeError('Only accepted material readings may be reused.')
            results.append(prior['result'])
            events.append(dict(stage=f'analysis-{index}-v1',accepted=True,reused=True))
    # Every manually revised attempt under this work unit shares ONE ledger.
    # A new output folder must never grant another six provider requests.
    ledger_dir=output.parent/'paid-ledger'
    guard=GuardedFlashTransport(ledger_dir,max_attempts=6,budget_microcny=2_000_000)
    # This batch has its own stricter total-attempt ledger; don't charge it twice
    # to the unrelated normal daily runtime ledger.
    app=create_app(settings=replace(settings,runtime_protection_enabled=False),transport=guard)
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://acceptance.local',timeout=95) as client:
            for index,body in ([] if continue_route is not None else enumerate(bodies,1)):
                stage=f'analysis-{index}-v1';source=body['source']
                (ledger_dir/'active-stage.json').write_text(json.dumps(dict(stage=stage,kind='analysis',source_id=source['source_id'])),encoding='utf8')
                response=await client.post('/api/technical/analyze',json=body)
                payload=response.json();write(output/f'{stage}.json',dict(status_code=response.status_code,result=payload))
                events.append(dict(stage=stage,source_id=source['source_id'],status_code=response.status_code,accepted=response.is_success))
                if not response.is_success:break
                results.append(payload)
            if len(results)==len(bodies):
                stage='routes-'+output.name.removeprefix('live-') if continue_route is not None else 'routes-v1'
                (ledger_dir/'active-stage.json').write_text(json.dumps(dict(stage=stage,kind='route')),encoding='utf8')
                response=await client.post('/api/technical/routes',json=dict(confirmed=True,need_context=old['need_context'],conditions=old['conditions'],analyses=results))
                payload=response.json();write(output/f'{stage}.json',dict(status_code=response.status_code,result=payload))
                events.append(dict(stage=stage,status_code=response.status_code,accepted=response.is_success))
        snapshot=guard.snapshot()
        summary=dict(schema_version='core-optimization-case/1.0',events=events,completed=len(events)==3 and all(e['accepted'] for e in events),
            elapsed_seconds=time.perf_counter()-started,attempts=snapshot['attempts'],conservative_cost_cny=snapshot['charged_microcny']/1_000_000,
            automatic_retries=0,reused_analyses=2 if continue_route is not None else 0,
            baseline='complete-demo-2026-10-25',created_after_optimization=True)
        write(output/'summary.json',summary)
        return summary
    finally:
        await guard.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live',action='store_true')
    parser.add_argument('--output',type=Path,default=Path('outputs/core-optimization-2026-10-25/live-v1'))
    parser.add_argument('--continue-route',type=Path,help='Explicit manual continuation after a prompt fix; uses the same six-attempt ledger.')
    args=parser.parse_args()
    result=asyncio.run(run_live(args.output,args.continue_route)) if args.live else preflight()
    print(json.dumps(result,ensure_ascii=True))
    return 0 if result.get('completed',True) else 1


if __name__=='__main__':raise SystemExit(main())
