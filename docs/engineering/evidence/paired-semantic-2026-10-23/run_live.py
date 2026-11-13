"""Single approved comparison; frozen inputs, 16 attempts, 1 CNY, no retries."""
import argparse
import asyncio
from collections import Counter
from copy import deepcopy
from datetime import datetime,timezone
import hashlib
import html
import json
from pathlib import Path
import sys
import tempfile

ROOT=Path.cwd()
sys.path.insert(0,str(ROOT))
from evals.budget import BudgetedFlashClient,BudgetError
from evals.semantic_protocol import validate_reviews

SOURCE=ROOT/'docs/engineering/evidence/review-sandbox-2026-10-23/sandbox.json'
SOURCE_SHA='799e5f1efee5620bcb346272c6edb7653b924dd61f47bb75e69c8b1609d49e4a'
LABELS=('supported','contradicted','insufficient')
ARMS=('baseline','revised')
STOP={'provider_auth','insufficient_balance','rate_limited','invalid_usage','usage_exceeds_reservation'}

def now(): return datetime.now(timezone.utc).isoformat()

def preflight(path=SOURCE):
    raw=Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=SOURCE_SHA: raise ValueError('Frozen source fingerprint changed')
    data=json.loads(raw)
    cases=data['holdout_cases'];comparison=data['comparison'];batches=comparison['batches']
    if len(cases)!=24 or len(batches)!=16 or comparison['status']!='not_run': raise ValueError('Frozen scope changed')
    expected_ids=[f'H{i:03d}' for i in range(1,25)]
    if [c['case_id'] for c in cases]!=expected_ids: raise ValueError('Case identities changed')
    mapping={c['case_id']:c for c in cases}
    if Counter(c['expected_verdict'] for c in cases)!=Counter(dict.fromkeys(LABELS,8)): raise ValueError('Labels changed')
    coverage={a:[] for a in ARMS};pairs={};seen=set()
    for b in batches:
        variant=b['variant'];ids=b['case_ids'];request=b['request']
        if variant not in ARMS or b['batch_id'] in seen or not 1<=len(ids)<=3: raise ValueError('Invalid batch')
        seen.add(b['batch_id']);coverage[variant].extend(ids)
        projected=[dict(case_id=i,claim_text=mapping[i]['claim_text'],
            source_units=[dict(unit_id=i+'_main',text=mapping[i]['source_text'])]) for i in ids]
        messages=request['messages']
        if len(messages)!=2 or messages[0]['role']!='system' or messages[1]['role']!='user': raise ValueError('Invalid roles')
        if json.loads(messages[1]['content'])!={'items':projected}: raise ValueError('Blinded input changed')
        if hashlib.sha256(messages[0]['content'].encode()).hexdigest()!=b['prompt_sha256']: raise ValueError('Prompt changed')
        if (set(request)!={'model','messages','response_format','thinking','max_tokens'}
                or request['model']!='deepseek-flash' or request['response_format']!={'type':'json_object'}
                or request['thinking']!={'type':'disabled'} or request['max_tokens']!=4096): raise ValueError('Client settings changed')
        body=json.dumps(request,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode()
        if len(body)>80000 or b['reserved_microcny']!=(len(body)+256)*2+4096*8: raise ValueError('Reservation changed')
        pairs.setdefault(b['pair_id'],[]).append(b)
    for ids in coverage.values():
        if Counter(ids)!=Counter(expected_ids): raise ValueError('Coverage changed')
    for pair in pairs.values():
        if len(pair)!=2 or {b['variant'] for b in pair}!=set(ARMS): raise ValueError('Pair missing')
        if pair[0]['case_ids']!=pair[1]['case_ids'] or pair[0]['request']['messages'][1]!=pair[1]['request']['messages'][1]: raise ValueError('Pair not identical')
    if len(pairs)!=8 or sum(b['reserved_microcny'] for b in batches)!=615800: raise ValueError('Budget changed')
    return data

def initial_data(source):
    batches=source['comparison']['batches']
    rows=[]
    for case in source['holdout_cases']:
        for arm in ARMS:
            rows.append(dict(case_id=case['case_id'],variant=arm,category=case['category'],
                source_units=[dict(unit_id=case['case_id']+'_main',text=case['source_text'])],
                claim_text=case['claim_text'],expected_verdict=case['expected_verdict'],
                label_basis=case['label_basis'],status='not_run',model_verdict=None,raw_model_verdict=None,
                reason=None,evidence_relation=None,error=None,flags=[],copied_evidence=[]))
    return dict(schema_version='paired-semantic-evaluation/1.0',started_at=now(),finished_at=None,
        authorization=dict(maximum_requests=16,budget_cny=1,automatic_retries=False,
            user_approval='批准：最多16次，预算1元',separate_from_prior_budget=True),
        source_sandbox_sha256=SOURCE_SHA,source_code_commit='5162bd4',
        holdout_canonical_sha256=source['comparison']['holdout_canonical_sha256'],
        requested_model='deepseek-flash',returned_model_versions=[],
        documented_version='DeepSeek-V4.1-Flash-1017; exact server weights not exposed',
        price_checked_on='2026-10-23',pricing_source='https://api-docs.deepseek.com/zh-cn/quick_start/pricing/',
        cost_basis='conservative peak uncached input2/output8 CNY per million, not provider bill',
        requests=deepcopy(batches),batches=[dict(batch_id=b['batch_id'],pair_id=b['pair_id'],variant=b['variant'],
            case_ids=b['case_ids'],status='not_run',usage=None) for b in batches],results=rows,
        ledger=dict(calls=0,charged_upper_cny=0,records=[]),stop_reason=None,summary={})

def summarize(data):
    variants={}
    for arm in ARMS:
        rows=[r for r in data['results'] if r['variant']==arm]
        completed=[r for r in rows if r['status']=='completed']
        matches=[r for r in completed if r['model_verdict']==r['expected_verdict']]
        raw=[r for r in rows if r['raw_model_verdict'] in LABELS]
        matrix={e:{a:0 for a in LABELS} for e in LABELS}
        for r in completed:
            if r['model_verdict'] in LABELS: matrix[r['expected_verdict']][r['model_verdict']]+=1
        variants[arm]=dict(fixed_denominator=24,completed=len(completed),incomplete=24-len(completed),
            accepted_matches=len(matches),accepted_agreement_all=len(matches)/24,
            accepted_agreement_completed=len(matches)/len(completed) if completed else None,
            raw_labels_available=len(raw),raw_label_matches=sum(r['raw_model_verdict']==r['expected_verdict'] for r in raw),
            mismatched_ids=[r['case_id'] for r in completed if r['model_verdict']!=r['expected_verdict']],
            unfinished_ids=[r['case_id'] for r in rows if r['status']!='completed'],
            protocol_errors=dict(Counter(r['error'] for r in rows if r.get('error'))),
            soft_flagged_items=sum(bool(r['flags']) for r in completed),confusion_matrix=matrix,
            categories={cat:dict(planned=8,completed=sum(r['category']==cat for r in completed),
                matches=sum(r['category']==cat for r in matches)) for cat in ('numeric_bounds','units','evidence_status')})
    paired=Counter()
    for number in range(1,25):
        pair={r['variant']:r for r in data['results'] if r['case_id']==f'H{number:03d}'}
        ok={a:pair[a]['status']=='completed' and pair[a]['model_verdict']==pair[a]['expected_verdict'] for a in ARMS}
        key=('both_correct' if all(ok.values()) else 'baseline_only_correct' if ok['baseline'] else
            'revised_only_correct' if ok['revised'] else 'neither_correct_or_incomplete')
        paired[key]+=1
    ledger=data['ledger']
    return dict(variants=variants,paired={k:paired[k] for k in ('both_correct','baseline_only_correct','revised_only_correct','neither_correct_or_incomplete')},
        attempted_requests=ledger['calls'],maximum_requests=16,charged_upper_cny=ledger['charged_upper_cny'],
        known_usage={k:sum(b['usage'][k] for b in data['batches'] if b.get('usage')) for k in ('prompt_tokens','completion_tokens','total_tokens')},
        unknown_usage_requests=sum(b['status']=='attempted' and b.get('usage') is None for b in data['batches']),
        unattempted_requests=sum(b['status']=='not_run' for b in data['batches']),
        numerical_guard_applied_to_scores=False,industrial_accuracy=None)

def save(path,payload):
    with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=path.parent,prefix='paired-',suffix='.tmp',delete=False) as stream:
        temp=Path(stream.name)
        json.dump(payload,stream,ensure_ascii=False,allow_nan=False,indent=2)
        stream.write('\n')
    try: temp.replace(path)
    finally: temp.unlink(missing_ok=True)

def render(data):
    esc=lambda x:html.escape(str(x),quote=True)
    names={'baseline':'原提示词','revised':'改进提示词'}
    labels={'supported':'支持','contradicted':'反驳','insufficient':'信息不足',None:'未完成'}
    cats={'numeric_bounds':'数值上下限','units':'单位换算','evidence_status':'证据状态与适用范围'}
    s=data['summary']
    parts=['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
        '<title>DeepSeek证据核对：同题对照报告</title><style>body{font:16px/1.7 system-ui;max-width:1050px;margin:26px auto;padding:0 18px;color:#203e38;background:#f4f7f5}section,.notice{background:white;border:1px solid #d4e1d9;border-radius:12px;padding:18px;margin:18px 0;overflow-wrap:anywhere}table{border-collapse:collapse;width:100%;font-size:15px}td,th{border:1px solid #ccdcd1;padding:9px;text-align:left}pre{white-space:pre-wrap;overflow-wrap:anywhere}.notice{background:#fff0d6}blockquote{padding:12px;background:#eef4ee;border-left:4px solid #54836b;margin:12px 0}h1{font-size:28px}h2{font-size:21px}</style>',
        '<h1>DeepSeek证据核对：同题对照报告</h1><p class="notice">两个版本分别回答同一批24道合成规则题。这里的准确率指符合预设文本规则的比例，不代表真实专利或企业方案的准确率。程序没有替模型修改答案。</p>',
        '<table><tr><th>版本</th><th>符合规则／全部题</th><th>完成</th><th>未完成</th></tr>']
    for a in ARMS:
        arm=s['variants'][a]
        parts.append('<tr><td>'+names[a]+'</td><td>'+str(arm['accepted_matches'])+'/24（'+f'{arm["accepted_agreement_all"]*100:.1f}%'+'）</td><td>'+str(arm['completed'])+'</td><td>'+str(arm['incomplete'])+'</td></tr>')
    parts.append('</table><p>调用 '+str(s['attempted_requests'])+'/16 次；已知token用量 '+str(s['known_usage']['total_tokens'])+'；高峰未缓存费率估算 '+str(s['charged_upper_cny'])+' 元。未知用量请求 '+str(s['unknown_usage_requests'])+' 次。实际扣费以平台账单为准。</p>')
    parts.append('<p>调用同一服务别名，关闭思考；每批3题，版本先后顺序交替、不重试。改进版同时改变提示词和输出协议，单轮小样本不能归因某一个修改有效。</p><p><a href="results.json" download>下载完整记录</a></p><h2>按题型比较</h2><table><tr><th>题型</th><th>原版符合规则</th><th>改进版符合规则</th></tr>')
    for category in cats:
        parts.append('<tr><td>'+cats[category]+'</td>'+''.join('<td>'+str(s['variants'][a]['categories'][category]['matches'])+'/8</td>' for a in ARMS)+'</tr>')
    parts.append('</table><details><summary>展开完整统计与未完成原因</summary><pre>'+esc(json.dumps(s,ensure_ascii=False,indent=2))+'</pre></details><h2>逐题查看原文与两个回答</h2>')
    for n in range(1,25):
        pair=[r for r in data['results'] if r['case_id']==f'H{n:03d}'];first=pair[0]
        parts.append('<section><details><summary>'+first['case_id']+' · '+cats[first['category']]+' · 预期：'+labels[first['expected_verdict']]+'</summary><blockquote>'+esc(first['source_units'][0]['text'])+'</blockquote><p>待核主张：'+esc(first['claim_text'])+'</p>')
        for r in pair:
            correct=r['status']=='completed' and r['model_verdict']==r['expected_verdict']
            raw_label=r['raw_model_verdict']
            label_text=labels.get(raw_label,'标签无效') if raw_label is None or type(raw_label) is str else '标签无效'
            parts.append('<h3>'+names[r['variant']]+'：'+label_text+'（'+('符合规则' if correct else '未完成' if r['status']!='completed' else '不符合规则')+'）</h3><p>'+esc(r['reason'])+'</p>')
            if r['error']: parts.append('<p>未完成原因：'+esc(r['error'])+'</p>')
            if r['flags']: parts.append('<p>辅助回看提示（不自动改判）：'+esc(r['flags'])+'</p>')
        parts.append('</details></section>')
    parts.append('<p>这24题未用于此前API作答，但仍属于同模板系列，尚无行业专家金标准；本次没有调用15段真实材料、AnchorCite、BGE或Kimi。正式网页未改动。</p></html>')
    return ''.join(parts)

async def execute(source,client,out):
    data=initial_data(source)
    index={(r['case_id'],r['variant']):r for r in data['results']}
    data['ledger']=client.snapshot();data['summary']=summarize(data)
    save(out/'results.json',data)
    for planned,batch in zip(data['requests'],data['batches']):
        batch['status']='in_flight';save(out/'results.json',data)
        try: reply=await client.call(planned['request']['messages'],task_id=batch['batch_id'],stage='generate')
        except BudgetError:
            batch['status']='not_sent';data['stop_reason']='budget_or_attempt_gate';break
        batch.update(status='attempted',usage=reply['usage'],error=reply['error'],raw_payload=reply['payload'],
            cost_upper_cny=reply['cost_cny'],response_model=reply['provider_response_model'])
        members=[index[(i,batch['variant'])] for i in batch['case_ids']]
        if reply['ok']: checked=validate_reviews(reply['payload'],members,batch['variant'])
        else: checked={i:dict(valid=False,error=reply['error'] or 'request_failed',model_verdict=None,
            raw_model_verdict=None,reason=None,evidence_relation=None,flags=[],copied_evidence=[]) for i in batch['case_ids']}
        for row in members:
            c=checked[row['case_id']]
            row.update(status='completed' if c['valid'] else 'incomplete',
                **{k:deepcopy(c[k]) for k in ('error','model_verdict','raw_model_verdict','reason','evidence_relation','flags','copied_evidence')})
        data['ledger']=client.snapshot();data['summary']=summarize(data)
        data['returned_model_versions']=sorted({b['response_model'] for b in data['batches'] if b.get('response_model')})
        save(out/'results.json',data)
        print(batch['batch_id']+': '+str(sum(c['valid'] for c in checked.values()))+'/'+str(len(members))+' completed',flush=True)
        if reply['error'] in STOP or reply['usage'] is None:
            data['stop_reason']=reply['error'] or 'unknown_usage';break
    data['finished_at']=now();data['ledger']=client.snapshot();data['summary']=summarize(data)
    save(out/'results.json',data)
    (out/'report.html').write_text(render(data),encoding='utf-8')
    return data

async def live(args):
    if args.max_calls!=16 or args.budget!=1 or args.output.exists() or args.output.is_symlink(): raise ValueError('Fresh approved scope only')
    source=preflight()
    from app.config import load_settings
    settings=load_settings()
    if not settings.configured: raise ValueError('DeepSeek key unavailable')
    client=BudgetedFlashClient(args.output,api_key=settings.api_key,max_calls=16,budget_cny=1)
    try: data=await execute(source,client,args.output)
    finally: client.close()
    print(json.dumps(data['summary'],ensure_ascii=False),flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--preflight',action='store_true');group.add_argument('--live',action='store_true')
    parser.add_argument('--max-calls',type=int,default=16);parser.add_argument('--budget',type=int,default=1)
    parser.add_argument('--output',type=Path,default=Path('outputs/paired-eval-live-2026-10-23'))
    args=parser.parse_args()
    if args.preflight:
        d=preflight();print(json.dumps(dict(cases=24,requests=16,reserved_cny=d['comparison']['budget_estimate_cny'],api_calls=0)))
    else: asyncio.run(live(args))
