"""Source-unit follow-up with finite per-item review and a shared approved ledger.

The product app does not import this runner. No retries or live calls on import.
"""
import argparse
import asyncio
from datetime import datetime, timezone
import html
import json
import os
from pathlib import Path
from types import SimpleNamespace

from app.patent_evidence import SYSTEM_PROMPT, generation_payload, selected_draft
from app.evidence_units import build_source_units
from evals.batched_review import (build_review_batches, review_batch_messages,
                                  review_items, validate_review_batch)
from evals.budget import BudgetError, BudgetedFlashClient
from evals.run_patent_evidence import digest, save, validate_cases

CRITICAL = {'provider_auth', 'insufficient_balance', 'usage_exceeds_reservation', 'invalid_usage'}


def now():
    return datetime.now(timezone.utc).isoformat()


def preflight_reason(error):
    message=str(error)
    if 'serialized request body' in message:return 'input_limit'
    if 'attempt limit' in message or 'call limit' in message or 'cannot cover' in message:return 'budget_limit'
    return 'preflight_refused'


def generation_messages(case):
    body=SimpleNamespace(need_snapshot=case['need_snapshot'],ranking_query=case['ranking_query'])
    return [dict(role='system',content=SYSTEM_PROMPT),dict(role='user',content=json.dumps(
        generation_payload(body,case['source_snapshot']),ensure_ascii=False))]


def render_report(data):
    esc=lambda value:html.escape(str(value),quote=True)
    generation=data.get('generation',{});review=data.get('review',{})
    rows=''.join(f'<tr><td>{esc(r["item_id"])}</td><td>{esc(r["reason"])}</td></tr>' for r in review.get('unfinished',[]))
    return ('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>原文编号引用与分批复核</title><style>body{font:16px/1.7 system-ui;max-width:1000px;margin:30px auto;padding:0 20px;background:#f5f8f5;color:#183b36}section{padding:20px;margin:20px 0;background:#fff;border:1px solid #d5e0d8;border-radius:10px}pre{white-space:pre-wrap;overflow-wrap:anywhere}td,th{padding:8px;border-bottom:1px solid #ddd;text-align:left}</style>'
        '<h1>原文编号引用与分批复核</h1><p>模型选择原文编号，程序复制对应原文。复核只表示模型已检查，仍需人工核对。</p>'
        f'<section><h2>{esc(data["case_id"])}</h2><p>引用检查：{esc(generation.get("valid",False))}；'
        f'复核完成：{esc(review.get("completed_items",0))}/{esc(review.get("planned_items",0))}；状态：{esc(review.get("status","not_started"))}</p>'
        f'<h3>未完成的条目</h3><table><tr><th>条目</th><th>原因</th></tr>{rows}</table></section>'
        f'<section><h2>费用记录</h2><pre>{esc(json.dumps(data.get("budget",{}),ensure_ascii=False,indent=2))}</pre></section>'
        f'<section><details><summary>查看原稿、清单与逐项结果</summary><pre>{esc(json.dumps(data,ensure_ascii=False,indent=2))}</pre></details></section></html>')


async def run_unit_evaluation(case,client,output_dir,*,time_limit=900):
    case=validate_cases([case])[0]
    out=Path(output_dir);out.mkdir(parents=True,exist_ok=True);path=out/'results.json'
    messages=generation_messages(case)
    fingerprint=digest(dict(case=case,generation=messages,review_protocol='source-unit-review/1.0',
        # Freeze the actual review instructions too; never mix prompts across resumes.
        review_system=review_batch_messages(case,dict(technical_points=[dict(text='指纹占位',citations=[])],
            conditions=[],limitations=[],inferences=[],relevance=dict(level='unclear',text='暂不判断',citations=[]),open_questions=[]),['relevance'])[0]))
    if path.exists():
        data=json.loads(path.read_text(encoding='utf-8'))
        if data.get('fingerprint')!=fingerprint:raise ValueError('Frozen input or prompts changed')
        if not data.get('finished_at'):
            data.update(status='incomplete',stop_reason='interrupted',finished_at=now())
            for item in data.get('review',{}).get('unfinished',[]):
                if item['reason']=='not_started':item['reason']='interrupted'
            save(path,data);(out/'report.html').write_text(render_report(data),encoding='utf-8')
        return data  # No automatic re-spending, including interrupted requests.
    data=dict(schema_version='source-unit-evaluation/1.0',case_id=case['case_id'],fingerprint=fingerprint,
        source_hash=case['source_snapshot']['source_hash'],created_at=now(),status='running',
        generation={'valid':False},review=dict(status='not_started',planned_items=0,completed_items=0,
            reviews=[],unfinished=[],batches=[]),source_snapshot=case['source_snapshot'],
        need_snapshot=case['need_snapshot'],ranking_query=case['ranking_query'])
    save(path,data)
    deadline=asyncio.get_running_loop().time()+time_limit
    task=f'units-{case["case_id"]}-{fingerprint[:10]}'
    async def call(msg,stage,suffix):
        remaining=deadline-asyncio.get_running_loop().time()
        if remaining<=0:raise TimeoutError
        return await asyncio.wait_for(client.call(msg,task_id=task+suffix,stage=stage),remaining)
    def finish():
        data.update(status='completed' if data['generation']['valid'] and data['review']['status']=='completed' else 'incomplete',finished_at=now())
        if hasattr(client,'snapshot'):data['budget']=client.snapshot()
        save(path,data);(out/'report.html').write_text(render_report(data),encoding='utf-8')
        return data
    print(f'{case["case_id"]}: source-unit generation',flush=True)
    try:
        response=await call(messages,'generate','-generation');data['raw_generation']=response
        if not response.get('ok'):
            data['generation']['error']=response.get('error');data['stop_reason']=response.get('error')
            return finish()
        draft,count=selected_draft(response.get('payload'),case['source_snapshot'])
        data['generation']=dict(valid=True,draft=draft,citation_count=count,source_units=build_source_units(case['source_snapshot']))
    except BudgetError as exc:
        data['stop_reason']=preflight_reason(exc);return finish()
    except TimeoutError:
        data['stop_reason']='time_limit';return finish()
    except (ValueError,TypeError,KeyError):
        data['generation']['error']='invalid_selection';return finish()
    batches=build_review_batches(draft)
    identifiers=[item['item_id'] for item in review_items(draft)]
    unfinished={i:'not_started' for i in identifiers}
    review=data['review'];review.update(status='incomplete',planned_items=len(identifiers))
    def update_review():
        review['unfinished']=[dict(item_id=i,reason=unfinished[i]) for i in identifiers if i in unfinished]
        review['completed_items']=len(review['reviews'])
        review['status']='completed' if not unfinished else 'incomplete'
    update_review();save(path,data)
    for index,item_ids in enumerate(batches):
        batch=dict(batch_index=index,item_ids=item_ids,status='running')
        review['batches'].append(batch);save(path,data)
        print(f'{case["case_id"]}: review batch {index+1}/{len(batches)}, items={item_ids}',flush=True)
        try:
            response=await call(review_batch_messages(case,draft,item_ids),'judge',f'-review-{index+1:03d}')
            batch['raw_response']=response
            if response.get('ok'):
                checked=validate_review_batch(response['payload'],case,draft,item_ids)
                batch['check']=checked;batch['status']=checked['status']
                review['reviews'].extend(checked['reviews'])
                for item in checked['reviews']:unfinished.pop(item['item_id'],None)
                for item in checked['unfinished']:unfinished[item['item_id']]=item['reason']
            else:
                error=response.get('error') or 'invalid_response'
                batch.update(status='incomplete',error=error)
                for identifier in item_ids:unfinished[identifier]=error
                if error in CRITICAL:data['stop_reason']=error
        except BudgetError as exc:
            reason=preflight_reason(exc)
            batch.update(status='incomplete',error=reason);data['stop_reason']=reason
        except TimeoutError:
            batch.update(status='incomplete',error='time_limit');data['stop_reason']='time_limit'
        if data.get('stop_reason'):
            for identifier in unfinished:
                if unfinished[identifier]=='not_started':unfinished[identifier]=data['stop_reason']
        update_review();save(path,data)
        if data.get('stop_reason'):break
    return finish()


async def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',required=True)
    parser.add_argument('--corpus',default='outputs/evidence-eval-2026-10-21/cases.json')
    parser.add_argument('--case-id',default='CN105835964A')
    parser.add_argument('--budget-dir',default='outputs/evidence-eval-2026-10-21')
    parser.add_argument('--live',action='store_true')
    args=parser.parse_args()
    if not args.live:parser.error('This runner requires explicit --live; offline checks use pytest')
    from app.config import load_settings
    if not (Path(args.budget_dir)/'budget-ledger.json').is_file():
        raise ValueError('Existing approved budget ledger is required; no new budget is opened')
    cases=validate_cases(json.loads(Path(args.corpus).read_text(encoding='utf-8')))
    case=next(c for c in cases if c['case_id']==args.case_id)
    settings=load_settings()
    if not settings.configured or not os.getenv('MOONSHOT_API_KEY'):raise ValueError('Explicit approved keys missing')
    client=BudgetedFlashClient(args.budget_dir,api_key=settings.api_key,moonshot_api_key=os.getenv('MOONSHOT_API_KEY'),budget_cny=20,max_calls=20)
    try:await run_unit_evaluation(case,client,args.out)
    finally:client.close()


if __name__=='__main__':asyncio.run(main())
