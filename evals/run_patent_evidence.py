"""Finite paired evidence evaluation. Live inference requires an explicit flag.

Public source snapshots, requests and judgments stay in an ignored output folder.
The product app never imports this module or the independent review provider.
"""
import argparse
import asyncio
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import html
import json
import os
from pathlib import Path
import re
import time

import httpx

from app.cnipa import fetch_patent_fulltext
from app.patent_evidence import check_source, patent_source_hash
from app.patent_models import PatentFulltextInput
from evals.evidence_checks import (generation_messages, check_generated, judge_messages,
                                   validate_judgment, run_offline_checks)

SELECTED = ('CN105835964A','CN121849250A','CN112693530A','CN201613954U','CN203268172U',
            'CN122830835A','CN1293134A','CN116227042A')
LIMITS = ['公开车辆气动主题的便利样本，不是随机样本或企业试点。',
          '规则仅检查结构与出处；模型辅助复核不是专家金标准或语义准确率。',
          '单样本每版只生成一次，差异也可能来自随机生成，不作统计因果结论。',
          '无附图、PDF、法律状态或工程试验。正式程序仍仅使用DeepSeek。']


def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,separators=(',',':'),sort_keys=True).encode()).hexdigest()


def save(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    pending=path.with_suffix(path.suffix+'.tmp')
    pending.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    os.replace(pending,path)


def validate_cases(cases):
    if not isinstance(cases,list) or not 1<=len(cases)<=5:raise ValueError('Expected 1–5 frozen public cases')
    identifiers=set();publications=set()
    for case in cases:
        identifier=case.get('case_id','')
        if not isinstance(identifier,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',identifier) or identifier in identifiers:
            raise ValueError('Case IDs must be safe and unique')
        identifiers.add(identifier)
        source=case['source_snapshot']
        body=PatentFulltextInput.model_validate({key:source[key] for key in ('query','field','page','position','publication_number')})
        checked=check_source(source,body)
        if checked['publication_number'] in publications:raise ValueError('Duplicate publication')
        publications.add(checked['publication_number'])
        if source.get('source_hash')!=patent_source_hash(checked):raise ValueError('Frozen source hash mismatch')
        for key,maximum,blank in (('need_snapshot',2000,True),('ranking_query',600,False)):
            value=case.get(key)
            if not isinstance(value,str) or len(value)>maximum or (not blank and not value.strip()):raise ValueError('Invalid frozen need')
    return deepcopy(cases)


def build_jobs(cases):
    return [dict(case_id=case['case_id'],variant=variant) for index,case in enumerate(cases)
            for variant in (('baseline','current') if index%2==0 else ('current','baseline'))]


def render_report(data):
    esc=lambda value:html.escape(str(value),quote=True)
    sections=[]
    for row in data.get('results',[]):
        generation=row.get('generation',{});judgment=row.get('judgment',{})
        reviews=judgment.get('reviews',[])
        counts=dict(Counter(x['verdict'] for x in reviews))
        sections.append(f'<section><h2>{esc(row["case_id"])} · {esc(row["variant"])}</h2>'
            f'<p>结构与引用：{esc(generation.get("valid",False))}；引文数：{esc(generation.get("citation_count",0))}；'
            f'模型辅助复核：{esc(judgment.get("status","未完成"))}，{esc(counts)}</p>'
            f'<details><summary>查看生成稿、引文与检查意见</summary><pre>{esc(json.dumps(row,ensure_ascii=False,indent=2))}</pre></details></section>')
    limits=''.join(f'<li>{esc(item)}</li>' for item in data.get('limitations',LIMITS))
    summary=json.dumps(data.get('summary',{}),ensure_ascii=False,indent=2)
    return ('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>专利证据评测运行报告</title><style>body{font:16px/1.65 system-ui,sans-serif;max-width:1050px;margin:36px auto;padding:0 20px;color:#183b36;background:#f5f8f5}section{background:white;border:1px solid #d5e0d8;border-radius:12px;padding:20px;margin:20px 0}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:14px/1.55 ui-monospace,monospace}summary{cursor:pointer}h1{font-size:28px}h2{font-size:20px}</style>'
        '<h1>专利证据评测运行报告</h1><p>规则检查与模型辅助复核分别记录，待人工与专家确认；未将模型意见当作事实正确率。</p>'
        f'<pre>{esc(summary)}</pre><ul>{limits}</ul>'+''.join(sections)+'</html>')


async def run_batch(cases,client,output_dir,*,time_limit=1800):
    cases=validate_cases(cases);output_dir=Path(output_dir);output_dir.mkdir(parents=True,exist_ok=True)
    jobs=build_jobs(cases);by_id={case['case_id']:case for case in cases}
    fingerprint=digest({'cases':cases,'prompts':[generation_messages(cases[0],v)[0] for v in ('baseline','current')],
                        'review_prompt':judge_messages(cases[0],_minimal_draft(cases[0]))[0],
                        'schema':'evidence-evaluation/1.0'})
    path=output_dir/'results.json'
    if path.exists():
        data=json.loads(path.read_text(encoding='utf-8'))
        if data.get('fingerprint')!=fingerprint:raise ValueError('Existing run uses different sources or prompts')
        for row in data['results']:
            if row['status']=='running':
                row['status']='interrupted';row.setdefault('judgment',{'status':'skipped','valid':False,'reason':'Interrupted job is not retried automatically'})
    else:
        data=dict(schema_version='evidence-evaluation/1.0',fingerprint=fingerprint,
            created_at=datetime.now(timezone.utc).isoformat(),limitations=LIMITS,cases=cases,results=[],summary={})
    started=time.monotonic()
    async def bounded_call(messages,**kwargs):
        remaining=started+time_limit-time.monotonic()
        if remaining<=0:raise TimeoutError('evaluation deadline')
        return await asyncio.wait_for(client.call(messages,**kwargs),timeout=remaining)
    for job in jobs:
        if any(row['case_id']==job['case_id'] and row['variant']==job['variant'] for row in data['results']):continue
        if time.monotonic()-started>time_limit:
            data['stop_reason']='time_limit';break
        case=by_id[job['case_id']];task_id=f'{job["case_id"]}-{job["variant"]}'
        row={**job,'source_hash':case['source_snapshot']['source_hash'],'status':'running'}
        data['results'].append(row);save(path,data)
        print(f'{task_id}: generate',flush=True)
        try:generated=await bounded_call(generation_messages(case,job['variant']),task_id=task_id,stage='generate')
        except Exception as exc:
            row.update(status='stopped',generation={'valid':False,'error':type(exc).__name__},judgment={'status':'skipped','valid':False})
            data['stop_reason']='time_limit' if isinstance(exc,TimeoutError) else type(exc).__name__;save(path,data);break
        row['raw_generation']=generated
        row['generation']=check_generated(generated.get('payload'),case) if generated.get('ok') else dict(valid=False,error=generated.get('error'),citation_count=0)
        save(path,data)
        if not generated.get('ok') and generated.get('error') in {'provider_auth','insufficient_balance','usage_exceeds_reservation','invalid_usage'}:
            data['stop_reason']=generated['error']
        if row['generation']['valid']:
            row['offline']=run_offline_checks(case,row['generation']['draft'])
            print(f'{task_id}: judge',flush=True)
            try:
                response=await bounded_call(judge_messages(case,row['generation']['draft']),task_id=task_id,stage='judge')
                row['raw_judgment']=response
                if not response.get('ok'):
                    if response.get('error') in {'provider_auth','insufficient_balance','usage_exceeds_reservation','invalid_usage'}:data['stop_reason']=response['error']
                    raise ValueError(str(response.get('error')))
                checked=validate_judgment(response['payload'],case,row['generation']['draft'])
                row['judgment']={'status':'completed','valid':True,**checked}
            except Exception as exc:
                row['judgment']={'status':'failed','valid':False,'error':str(exc)[:500]}
                if isinstance(exc,TimeoutError):data['stop_reason']='time_limit'
        else:row['judgment']={'status':'skipped','valid':False,'reason':'Generation failed provenance checks; no paid review'}
        row['status']='completed';save(path,data)
        print(f'{task_id}: done generation={row["generation"]["valid"]} judge={row["judgment"]["valid"]}',flush=True)
        if data.get('stop_reason'):break
    variants={variant:dict(jobs=sum(row['variant']==variant for row in data['results']),
        valid_generations=sum(row['variant']==variant and row.get('generation',{}).get('valid',False) for row in data['results']),
        valid_judgments=sum(row['variant']==variant and row.get('judgment',{}).get('valid',False) for row in data['results']),
        verdicts=dict(Counter(review['verdict'] for row in data['results'] if row['variant']==variant for review in row.get('judgment',{}).get('reviews',[])))) for variant in ('baseline','current')}
    data['summary']={'planned_jobs':len(jobs),'checkpointed_jobs':len(data['results']),'by_variant':variants,
                     'budget':client.snapshot() if hasattr(client,'snapshot') else {'calls':len(client.calls)}}
    data['finished_at']=datetime.now(timezone.utc).isoformat();save(path,data)
    (output_dir/'report.html').write_text(render_report(data),encoding='utf-8')
    return data


def _minimal_draft(case):
    section=next(s for s in ('claims','description') if case['source_snapshot'][s])
    paragraph=case['source_snapshot'][section][0]
    return dict(technical_points=[dict(text='仅用于计算固定审阅提示的版本',citations=[dict(section=section,paragraph_id=paragraph['id'],quote=paragraph['text'][:min(50,len(paragraph['text']))])])],conditions=[],limitations=[],relevance=dict(level='unclear',text='不作关联判断',citations=[]),open_questions=[])


async def prepare_cases(matching_path,output_dir):
    matching=json.loads(Path(matching_path).read_text(encoding='utf-8'));output_dir=Path(output_dir)
    target=output_dir/'cases.json'
    cases=validate_cases(json.loads(target.read_text(encoding='utf-8'))) if target.exists() else []
    events=json.loads((output_dir/'preparation.json').read_text(encoding='utf-8')) if (output_dir/'preparation.json').exists() else []
    requests=json.loads((output_dir/'source-requests.json').read_text(encoding='utf-8')) if (output_dir/'source-requests.json').exists() else []
    class SourceCounter(httpx.AsyncBaseTransport):
        def __init__(self):self.inner=httpx.AsyncHTTPTransport()
        async def handle_async_request(self,request):
            row={'provider':'cnipa','method':request.method,'path':request.url.path}
            try:
                response=await self.inner.handle_async_request(request);row['status']=response.status_code;return response
            except Exception as exc:row['error_type']=type(exc).__name__;raise
            finally:requests.append(row)
        async def aclose(self):pass
    counter=SourceCounter()
    for publication in SELECTED:
        if len(cases)>=5:break
        if any(x['publication_number']==publication for x in events):continue
        row=next(row for row in matching['records'] if row['publication_number']==publication)
        origin=row['origins'][0]
        body=PatentFulltextInput(publication_number=publication,**{key:origin[key] for key in ('query','field','page','position')})
        print(f'prepare source {publication}',flush=True)
        try:
            source=check_source(await fetch_patent_fulltext(body,transport=counter),body)
            source['source_hash']=patent_source_hash(source)
            case=dict(case_id=publication,source_snapshot=source,need_snapshot=matching['need_snapshot'],ranking_query=matching['ranking_query'])
            # Reproducibility, not hidden clipping: oversized sources are recorded and skipped.
            if len(json.dumps(generation_messages(case,'current'),ensure_ascii=False).encode())>65000:raise ValueError('Source exceeds evaluation input allowance')
            cases.append(case);events.append({'publication_number':publication,'status':'prepared','paragraphs':len(source['claims'])+len(source['description'])})
        except Exception as exc:events.append({'publication_number':publication,'status':'failed','error':type(exc).__name__,'error_code':getattr(exc,'code',None)})
        save(output_dir/'preparation.json',events)
        save(output_dir/'source-requests.json',requests)
    await counter.inner.aclose()
    if not cases:raise ValueError('No public source was available')
    save(target,validate_cases(cases));return cases


async def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',required=True);parser.add_argument('--prepare',action='store_true')
    parser.add_argument('--matching',default='outputs/patent-matching/round-2-export.json')
    parser.add_argument('--live',action='store_true');parser.add_argument('--offline',action='store_true')
    args=parser.parse_args();out=Path(args.out)
    if args.prepare:await prepare_cases(args.matching,out)
    if args.offline:
        old=json.loads(Path('outputs/patent-evidence/evidence-export.json').read_text(encoding='utf-8'))['run']
        case={key:old[key] for key in ('source_snapshot','need_snapshot','ranking_query')};case['case_id']='known-public-counterexample'
        save(out/'offline-public.json',run_offline_checks(case,old['model_draft']))
        print('Saved offline public replay; API model requests: 0',flush=True)
    if args.live:
        from app.config import load_settings
        from evals.budget import BudgetedFlashClient
        settings=load_settings()
        if not settings.configured or not os.getenv('MOONSHOT_API_KEY'):raise ValueError('Both explicitly approved provider keys must be configured locally')
        cases=validate_cases(json.loads((out/'cases.json').read_text(encoding='utf-8')))
        client=BudgetedFlashClient(out,api_key=settings.api_key,moonshot_api_key=os.getenv('MOONSHOT_API_KEY'),budget_cny=20,max_calls=20)
        try:await run_batch(cases,client,out)
        finally:client.close()


if __name__=='__main__':asyncio.run(main())
