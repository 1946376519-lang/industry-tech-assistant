"""One approved 16-attempt/1-CNY experiment, separate from production."""
import argparse
import asyncio
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import html
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path.cwd()
sys.path.insert(0, str(ROOT))
from evals.budget import BudgetedFlashClient, BudgetError

PREP = ROOT / 'outputs/semantic-answer-preflight-2026-10-23'
LABELS = ('supported', 'contradicted', 'insufficient')
STOP = {'provider_auth', 'insufficient_balance', 'rate_limited', 'invalid_usage', 'usage_exceeds_reservation'}


def validate_batch(payload, cases):
    """Retain valid distinct in-scope rows; never accept duplicate/cross-case IDs."""
    known = {c['case_id']: c for c in cases}
    errors = {key: 'missing_item' for key in known}
    if not isinstance(payload, dict) or set(payload) != {'reviews'} or not isinstance(payload['reviews'], list):
        return {}, {key: 'invalid_envelope' for key in known}
    reviews = payload['reviews']
    if len(reviews) > 3 or any(not isinstance(r, dict) or type(r.get('case_id')) is not str or r['case_id'] not in known for r in reviews):
        return {}, {key: 'batch_scope_violation' for key in known}
    counts = Counter(r['case_id'] for r in reviews)
    valid = {}
    for row in reviews:
        key = row['case_id']
        if counts[key] != 1:
            errors[key] = 'duplicate_item'
            continue
        error = 'invalid_item_contract'
        if (set(row) == {'case_id', 'verdict', 'reason', 'unit_ids'}
                and type(row['verdict']) is str and row['verdict'] in LABELS
                and isinstance(row['reason'], str) and row['reason'].strip() and len(row['reason']) <= 200
                and isinstance(row['unit_ids'], list) and len(row['unit_ids']) <= 3):
            ids = row['unit_ids']
            allowed = {u['unit_id'] for u in known[key]['source_units']}
            if (all(type(identifier) is str and identifier in allowed for identifier in ids)
                    and len(ids) == len(set(ids)) and (row['verdict'] == 'insufficient' or ids)):
                valid[key] = deepcopy(row)
                errors.pop(key, None)
                continue
        errors[key] = error
    return valid, errors


def summary(data):
    primary = [r for r in data['results'] if r['group'] == 'controlled']
    explored = [r for r in data['results'] if r['group'] == 'public_challenge']
    valid = [r for r in primary if r['status'] == 'completed']
    matched = [r for r in valid if r['model_selection']['verdict'] == r['expected_verdict']]
    matrix = {e: {a: 0 for a in LABELS} for e in LABELS}
    for r in valid:
        matrix[r['expected_verdict']][r['model_selection']['verdict']] += 1
    return dict(planned_items=46, maximum_requests=16, attempted_requests=data['ledger']['calls'],
        controlled=dict(planned=36, structurally_valid=len(valid), matches=len(matched),
            fixed_denominator=36, matches_over_all=round(len(matched)/36, 6),
            matches_over_completed=round(len(matched)/len(valid), 6) if valid else None,
            incomplete=36-len(valid), mismatched_ids=[r['case_id'] for r in valid if r not in matched],
            confusion_matrix=matrix, categories={cat: dict(planned=sum(r['category']==cat for r in primary),
                completed=sum(r['category']==cat for r in valid), matches=sum(r['category']==cat for r in matched))
                for cat in ('numeric_bounds', 'units', 'evidence_status')}),
        public_challenges=dict(planned=10, completed=sum(r['status']=='completed' for r in explored),
            incomplete=sum(r['status']!='completed' for r in explored), accuracy=None,
            verdict_counts=dict(Counter(r['model_selection']['verdict'] for r in explored if r['status']=='completed'))),
        charged_upper_cny=data['ledger']['charged_upper_cny'],
        known_usage={key:sum(b['usage'][key] for b in data['batches'] if b.get('usage'))
            for key in ('prompt_tokens','completion_tokens','total_tokens')},
        unknown_usage_requests=sum(b['status']!='not_run' and b.get('usage') is None for b in data['batches']))


def save(path, payload):
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, prefix='answer-', suffix='.tmp', delete=False) as stream:
        temp = Path(stream.name)
        json.dump(payload, stream, ensure_ascii=False, allow_nan=False, indent=2)
        stream.write('\n')
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def render(data):
    esc = lambda x: html.escape(str(x), quote=True)
    s = data['summary']
    c = s['controlled']
    labels = {'supported':'支持','contradicted':'冲突','insufficient':'信息不足',None:'无标准答案'}
    parts = ['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
        '<title>DeepSeek中文证据核对实测</title><style>body{font:16px/1.7 system-ui;max-width:1050px;margin:28px auto;padding:0 18px;background:#f4f7f5;color:#203e38}section,.notice{background:white;border:1px solid #d8e2db;border-radius:12px;padding:18px;margin:18px 0;overflow-wrap:anywhere}pre{white-space:pre-wrap;overflow-wrap:anywhere}.notice{background:#fff1da}blockquote{margin:10px 0;padding:12px;background:#edf4ee;border-left:4px solid #53836e}h1{font-size:28px}h2{font-size:21px}</style>',
        '<h1>DeepSeek中文证据核对实测</h1><p class="notice">仅36条规则题计算标签一致率；真实改写仅提供模型意见，不作为标准答案。不是工程适用性准确率。</p>',
        '<p>规则题符合预期 <strong>'+str(c['matches'])+'/36（'+f'{100*c["matches_over_all"]:.1f}'+'%）</strong>；完成 '+str(c['structurally_valid'])+'，未完成 '+str(c['incomplete'])+'。</p>',
        '<p>真实改写完成 '+str(s['public_challenges']['completed'])+'/10；API请求 '+str(s['attempted_requests'])+'/16；保守费用 '+str(s['charged_upper_cny'])+' 元。</p>',
        '<p><a href="results.json" download>下载完整结果</a></p><details><summary>分类、混淆矩阵与用量</summary><pre>'+esc(json.dumps(s,ensure_ascii=False,indent=2))+'</pre></details>']
    for r in data['results']:
        parts.extend(['<section><h2>'+esc(r['case_id'])+' · '+('规则题' if r['group']=='controlled' else '真实改写／无标准标签')+'</h2>',
            '<p>主张：'+esc(r['claim_text'])+'</p><p>预期：'+labels[r['expected_verdict']]+'；状态：'+esc(r['status'])+'</p>'])
        if r.get('model_selection'):
            m=r['model_selection']
            parts.append('<p>DeepSeek：'+labels[m['verdict']]+'；'+esc(m['reason'])+'</p>')
            if r['group']=='controlled':
                parts.append('<p>符合预设规则：'+('是' if m['verdict']==r['expected_verdict'] else '否')+'</p>')
            for u in r['copied_evidence']:
                parts.append('<blockquote>'+esc(u['text'])+'</blockquote>')
        if r.get('error'):
            parts.append('<p>未完成原因：'+esc(r['error'])+'</p>')
        parts.append('<details><summary>给定全部原文及来源</summary><pre>'+esc(json.dumps(
            {k:r[k] for k in ('source_units','provenance','edit') if k in r},ensure_ascii=False,indent=2))+'</pre></details></section>')
    parts.append('<p>新题集及新批量协议，不能与上轮18题相减声称提升。费用按高峰未缓存费率估计，以平台账单为准。正式网页未改动。</p></html>')
    return ''.join(parts)


async def run(args):
    if args.budget != 1 or args.max_calls != 16 or args.output.exists():
        raise ValueError('Only this newly approved 16-call/1-CNY fresh run is allowed')
    rows=json.loads((PREP/'cases.json').read_text(encoding='utf-8'))
    prep=json.loads((PREP/'preparation.json').read_text(encoding='utf-8'))
    requests=json.loads((PREP/'requests-preview.json').read_text(encoding='utf-8'))
    fingerprint=hashlib.sha256(json.dumps(rows,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    if len(rows)!=46 or len(requests)!=16 or fingerprint!=prep['cases_canonical_sha256']:
        raise ValueError('Frozen cases changed')
    mapping={r['case_id']:r for r in rows}
    seen=[]
    for b in requests:
        ids=b['case_ids']
        if not 1<=len(ids)<=3 or any(i not in mapping for i in ids): raise ValueError('Invalid batch scope')
        seen.extend(ids)
        messages=b['request']['messages']
        if hashlib.sha256(messages[0]['content'].encode()).hexdigest()!=prep['system_prompt_sha256']:
            raise ValueError('Frozen prompt changed')
        if json.loads(messages[1]['content'])!={'items':[{k:mapping[i][k] for k in ('case_id','claim_text','source_units')} for i in ids]}:
            raise ValueError('Blinded request changed')
        body=json.dumps(b['request'],ensure_ascii=False,allow_nan=False,separators=(',',':')).encode()
        if (set(b['request'])!={'model','messages','response_format','thinking','max_tokens'}
                or b['request']['response_format']!={'type':'json_object'}
                or b['request']['max_tokens']!=4096 or b['request']['thinking']!={'type':'disabled'}
                or b['request']['model']!='deepseek-flash' or len(body)>80000
                or b['reserved_microcny']!=(len(body)+256)*2+4096*8):
            raise ValueError('Frozen client settings changed')
    if Counter(seen)!=Counter(mapping.keys()) or sum(b['reserved_microcny'] for b in requests)>1000000:
        raise ValueError('Batch coverage or budget changed')
    from app.config import load_settings
    settings=load_settings()
    if not settings.configured: raise ValueError('DeepSeek unavailable')
    client=BudgetedFlashClient(args.output,api_key=settings.api_key,max_calls=16,budget_cny=1)
    data=dict(schema_version='semantic-answer-run/1.0',experiment_role='semantic_judge',
        authorization=dict(maximum_requests=16,budget_cny=1,automatic_retries=False),
        started_at=datetime.now(timezone.utc).isoformat(),finished_at=None,requested_model='deepseek-flash',
        returned_model_versions=[],source_dataset_sha256=prep['source_dataset_sha256'],
        cases_canonical_sha256=fingerprint,prompt_sha256=prep['system_prompt_sha256'],
        price_checked_on='2026-10-23',pricing_source=prep['pricing_source'],
        batches=[dict(batch_id=b['batch_id'],case_ids=b['case_ids'],group=b['group'],status='not_run',usage=None) for b in requests],
        results=[dict(deepcopy(r),status='not_run',model_selection=None,copied_evidence=[],error=None) for r in rows],
        ledger=client.snapshot(),stop_reason=None,summary={})
    results={r['case_id']:r for r in data['results']}
    try:
        data['summary']=summary(data)
        save(args.output/'results.json',data)
        for planned,batch in zip(requests,data['batches']):
            try:
                reply=await client.call(planned['request']['messages'],task_id=batch['batch_id'],stage='generate')
            except BudgetError:
                data['stop_reason']='budget_or_attempt_gate'
                break
            batch.update(status='attempted',usage=reply['usage'],error=reply['error'],
                raw_payload=reply['payload'],cost_upper_cny=reply['cost_cny'],response_model=reply['provider_response_model'])
            members=[results[i] for i in batch['case_ids']]
            if reply['ok']:
                valid,errors=validate_batch(reply['payload'],members)
            else:
                valid,errors={}, {i:reply['error'] or 'request_failed' for i in batch['case_ids']}
            for row in members:
                key=row['case_id']
                row.update(status='incomplete',error=errors.get(key))
                if key in valid:
                    selected=valid[key]
                    units={u['unit_id']:u for u in row['source_units']}
                    row.update(status='completed',model_selection=selected,error=None,
                        copied_evidence=[deepcopy(units[i]) for i in selected['unit_ids']])
            data['ledger']=client.snapshot()
            data['returned_model_versions']=sorted({b['response_model'] for b in data['batches'] if b.get('response_model')})
            data['summary']=summary(data)
            save(args.output/'results.json',data)
            print(batch['batch_id']+': '+str(len(valid))+'/'+str(len(members))+' completed',flush=True)
            if reply['error'] in STOP:
                data['stop_reason']=reply['error']
                break
        data['finished_at']=datetime.now(timezone.utc).isoformat()
        data['ledger']=client.snapshot()
        data['summary']=summary(data)
        save(args.output/'results.json',data)
        (args.output/'report.html').write_text(render(data),encoding='utf-8')
        print(json.dumps(data['summary'],ensure_ascii=False),flush=True)
    finally:
        client.close()


def self_test():
    a=dict(case_id='A',source_units=[dict(unit_id='A_main',text='原文')])
    b=dict(case_id='B',source_units=[dict(unit_id='B_main',text='原文')])
    r=dict(case_id='A',verdict='supported',reason='原文明示。',unit_ids=['A_main'])
    assert validate_batch(dict(reviews=[r]),[a,b])[1]=={'B':'missing_item'}
    assert validate_batch(dict(reviews=[r,r]),[a,b])[1]['A']=='duplicate_item'
    for changed in [dict(r,unit_ids=['B_main']),dict(r,unit_ids=['A_main','A_main']),dict(r,unit_ids=[]),
            dict(r,reason=''),dict(r,reason='字'*201),dict(r,verdict=[]),dict(r,quote='多余字段')]:
        assert 'A' not in validate_batch(dict(reviews=[changed]),[a])[0]
    assert validate_batch(dict(reviews=[dict(r,case_id='Z')]),[a])[1]['A']=='batch_scope_violation'
    assert validate_batch(dict(reviews=[dict(r,verdict='insufficient',unit_ids=[])]),[a])[0]
    print('11 batch protocol checks passed, no settings or API loaded')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    modes=parser.add_mutually_exclusive_group(required=True)
    modes.add_argument('--self-test',action='store_true')
    modes.add_argument('--live',action='store_true')
    parser.add_argument('--budget',type=int,default=1)
    parser.add_argument('--max-calls',type=int,default=16)
    parser.add_argument('--output',type=Path,default=Path('outputs/semantic-answer-live-2026-10-23'))
    args=parser.parse_args()
    if args.self_test: self_test()
    else: asyncio.run(run(args))
