"""Frozen topical contrast regression against an already-running loopback BGE.

No external API, weights, training, service startup, threshold tuning, or retry.
Run: python -m evals.run_relevance_regression --output outputs/relevance-run
Exit 0: all predeclared strict pairs pass; 1: semantic pair failure; 2: invalid or incomplete run.
"""
import argparse
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import html
import json
from pathlib import Path
import sys
import time

import httpx

if __package__ in (None, ''):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.retrieval import THRESHOLDS, TRANSFORM, checked_scores, local_base
from app.paper_models import RetrievalError

DEFAULT_FIXTURE = Path(__file__).resolve().parent/'fixtures/relevance-regression-2026-10-25.json'
LIMITS = [
    'This is a known-problem topical contrast regression, not general accuracy, corpus recall, calibration, or industrial feasibility.',
    'The eight records, three topics, and query variants share sources; pair assertions are not independent documents.',
    'All predeclared queries and strict pairs are reported. Ties fail. No best-language selection or threshold tuning is performed.',
    'Threshold visibility is separate from raw-score ordering. A negative score does not negate the fixture topic label.',
    'Only saved public title/abstract text is scored; no source freshness or full-paper/patent engineering claim is verified.',
]

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def unique_object(pairs):
    result={}
    for key,value in pairs:
        if key in result: raise ValueError('duplicate JSON key')
        result[key]=value
    return result

def strict_json(raw):
    return json.loads(raw,object_pairs_hook=unique_object,
        parse_constant=lambda value: (_ for _ in ()).throw(ValueError('nonfinite JSON')))

def load_fixture(path, maximum):
    if not 1 <= maximum <= 64: raise ValueError('max-pairs must be 1..64')
    raw=path.read_bytes(); data=strict_json(raw)
    if data.get('schema_version')!='relevance-regression-fixture/1.0': raise ValueError('fixture schema')
    records=data['records']; cases=data['cases']
    if not isinstance(records,list) or not records or not isinstance(cases,list) or not cases: raise ValueError('empty fixture')
    by_id={r['id']:r for r in records}
    if len(by_id)!=len(records) or len({c['case_id'] for c in cases})!=len(cases): raise ValueError('duplicate ids')
    for record in records:
        passage=record['title']+'\n'+record['abstract']
        if digest(passage.encode('utf8'))!=record['passage_sha256']: raise ValueError('passage hash mismatch')
        origin=record['origin']
        if '\\' in origin or origin.startswith('/') or ':' in origin: raise ValueError('nonportable origin')
    total=0
    for case in cases:
        ids=case['candidate_ids']; total+=len(ids)
        if not 1<=len(ids)<=30 or len(set(ids))!=len(ids) or not set(ids)<=set(by_id): raise ValueError('candidate ids')
        if digest(case['query'].encode('utf8'))!=case['query_sha256']: raise ValueError('query hash mismatch')
        if not 1<=len(case['query'])<=600: raise ValueError('query length')
        labels=case['explicit_topic_hits']+case['explicit_topic_contrasts']+case['unjudged_ids']
        if len(labels)!=len(set(labels)) or set(labels)!=set(ids): raise ValueError('labels must partition candidates')
        pairs=[(p['higher'],p['lower']) for p in case['expected_pairs']]
        if not pairs or len(pairs)!=len(set(pairs)) or any(h==l or h not in ids or l not in ids for h,l in pairs): raise ValueError('expected pairs')
    if total>maximum: raise ValueError('scoring pair budget exceeded before network')
    return raw,data,by_id,total

def save_json(path,data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf8')

def render_report(report):
    esc=lambda value: html.escape(str(value),quote=True)
    summary=report['summary']
    chunks=['<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">',
        '<title>Frozen relevance regression</title><style>body{font:16px/1.6 system-ui;max-width:1150px;margin:30px auto;padding:0 20px}table{border-collapse:collapse;width:100%;font-size:14px}td,th{border:1px solid #bbb;padding:6px;text-align:left}section{margin:25px 0}pre{white-space:pre-wrap;overflow-wrap:anywhere}.notice{background:#fff3d5;padding:16px}</style>',
        '<h1>Frozen relevance regression</h1><p class="notice">'+esc(LIMITS[0])+'</p>',
        '<p>Strict pairs passed '+str(summary['pair_passes'])+'/'+str(summary['expected_pairs'])+
        '; ties '+str(summary['pair_ties'])+'; misordered '+str(summary['pair_misorders'])+
        '; unscored '+str(summary['unscored_expected_pairs'])+'. Topic-hit occurrences below the current display threshold: '+str(summary['topic_hits_below_threshold'])+'.</p>',
        '<p>Scoring pairs attempted '+str(summary['scoring_pairs_attempted'])+'; paid API calls 0; automatic retries 0. <a href="report.json">Complete JSON</a> · <a href="fixture.json">Frozen inputs</a></p>',
        '<ul>'+''.join('<li>'+esc(x)+'</li>' for x in LIMITS)+'</ul>',
        '<h2>Topic, language, and kind denominators</h2><pre>'+esc(json.dumps(report['breakdowns'],ensure_ascii=False,indent=2))+'</pre>']
    for case in report['cases']:
        chunks+=['<section><h2>'+esc(case['case_id'])+'</h2><p>'+esc(case['query'])+'</p>']
        if case.get('error'): chunks+=['<p>Unscored: '+esc(case['error'])+'</p>']
        chunks+=['<table><tr><th>Rank</th><th>Record / frozen label</th><th>Raw score</th><th>Display score/group</th><th>Tokens/truncation</th></tr>']
        for row in case['ranking']:
            chunks+=['<tr><td>'+str(row['rank'])+'</td><td>'+esc(row['title'])+'<br>'+esc(row['id'])+' / '+esc(row['label'])+'</td><td>'+str(row['raw_score'])+'</td><td>'+str(round(row['score'],6))+' / '+esc(row['display_group'])+'</td><td>'+str(row['tokens_before'])+' → '+str(row['tokens_after'])+' / '+str(row['truncated'])+'</td></tr>']
        chunks+=['</table><ul>']
        for pair in case['pairs']:
            chunks+=['<li>'+esc(pair['higher'])+' &gt; '+esc(pair['lower'])+': '+esc(pair['status'])+'; margin '+esc(pair.get('margin'))+'</li>']
        chunks+=['</ul></section>']
    chunks+=['<h2>Language variant deltas</h2><pre>'+esc(json.dumps(report['language_variants'],ensure_ascii=False,indent=2))+'</pre></html>']
    return ''.join(chunks)

def run(fixture_raw,fixture,records,total,output,base,transport=None):
    output.mkdir(parents=True,exist_ok=False)
    (output/'requests').mkdir();(output/'responses').mkdir()
    (output/'fixture.json').write_bytes(fixture_raw)
    report=dict(schema_version='relevance-regression-report/1.0',started_at=datetime.now(timezone.utc).isoformat(),
        fixture_sha256=digest(fixture_raw),execution=dict(mode='mock_transport' if transport else 'already_running_loopback_bge',
        base_url=base,paid_api_calls=0,external_requests=0,automatic_retries=0,weights_loaded_by_runner=False,
        service_restarts=0,thresholds_changed=False,python_version=sys.version.split()[0],httpx_version=httpx.__version__),thresholds=THRESHOLDS,score_transform=TRANSFORM,
        scope=fixture['scope'],limitations=LIMITS,cases=[])
    started=time.perf_counter(); attempted=0
    with httpx.Client(transport=transport,timeout=httpx.Timeout(45,connect=2),trust_env=False,follow_redirects=False) as client:
        for case in fixture['cases']:
            candidates=[{**{k:records[identifier][k] for k in ('id','title','abstract')},'original_rank':index}
                for index,identifier in enumerate(case['candidate_ids'],1)]
            payload=dict(ranking_query=case['query'],papers=candidates)
            request=client.build_request('POST',base+'/rerank',json=payload)
            request_name=f'{len(report["cases"])+1:02d}.json'
            (output/'requests'/request_name).write_bytes(request.content)
            result={k:case[k] for k in ('case_id','topic','query_language','query','query_sha256','label_basis')}
            result.update(kind=records[case['candidate_ids'][0]]['kind'],request_file='requests/'+request_name,
                request_sha256=digest(request.content),ranking=[],pairs=[],error=None)
            attempt_started=time.perf_counter(); attempted+=len(candidates)
            try:
                with closing(client.send(request,stream=True)) as response:
                    raw=bytearray()
                    for chunk in response.iter_bytes():
                        raw.extend(chunk)
                        if len(raw)>4*1024*1024: raise ValueError('response exceeds 4MiB')
                    (output/'responses'/request_name).write_bytes(raw)
                    result.update(response_file='responses/'+request_name,response_sha256=digest(raw),http_status=response.status_code)
                    if response.status_code!=200: raise ValueError('non-200 BGE response')
                    scores,metadata=checked_scores(strict_json(raw),candidates)
                result['metadata']=metadata
                ordered=sorted(candidates,key=lambda row:(-scores[row['id']]['raw_score'],row['original_rank']))
                for rank,row in enumerate(ordered,1):
                    identifier=row['id']; score=scores[identifier]
                    label='hit' if identifier in case['explicit_topic_hits'] else 'contrast' if identifier in case['explicit_topic_contrasts'] else 'unjudged'
                    result['ranking'].append(dict(id=identifier,title=row['title'],label=label,rank=rank,
                        passage_sha256=records[identifier]['passage_sha256'],**score))
                for pair in case['expected_pairs']:
                    margin=scores[pair['higher']]['raw_score']-scores[pair['lower']]['raw_score']
                    result['pairs'].append(dict(**pair,margin=margin,higher_raw=scores[pair['higher']]['raw_score'],
                        lower_raw=scores[pair['lower']]['raw_score'],status='pass' if margin>0 else 'tie' if margin==0 else 'misordered'))
            except (httpx.HTTPError,ValueError,TypeError,KeyError,OverflowError) as error:
                result['error']=type(error).__name__+': '+('loopback request failed' if isinstance(error,httpx.HTTPError) else str(error))
                result['ranking']=[]
                result['pairs']=[dict(**pair,status='unscored',margin=None) for pair in case['expected_pairs']]
            result['wall_ms']=(time.perf_counter()-attempt_started)*1000
            report['cases'].append(result)
    pairs=[p for c in report['cases'] for p in c['pairs']]
    hits=[r for c in report['cases'] for r in c['ranking'] if r['label']=='hit']
    report['summary']=dict(records=len(records),topics=len({c['topic'] for c in fixture['cases']}),cases=len(fixture['cases']),
        expected_pairs=len(pairs),pair_passes=sum(p['status']=='pass' for p in pairs),pair_ties=sum(p['status']=='tie' for p in pairs),
        pair_misorders=sum(p['status']=='misordered' for p in pairs),unscored_expected_pairs=sum(p['status']=='unscored' for p in pairs),
        case_errors=sum(c['error'] is not None for c in report['cases']),scoring_pairs_planned=total,scoring_pairs_attempted=attempted,
        topic_hit_occurrences=len(hits),topic_hits_below_threshold=sum(r['display_group']=='below_threshold' for r in hits),
        wall_seconds=time.perf_counter()-started)
    groups=defaultdict(dict)
    for case in report['cases']:
        groups[(case['topic'],case['kind'])][case['query_language']]=dict(case_id=case['case_id'],
            hit_ranks={r['id']:r['rank'] for r in case['ranking'] if r['label']=='hit'},
            pair_margins={p['higher']+' > '+p['lower']:p.get('margin') for p in case['pairs']})
    report['language_variants']=[]
    for (topic,kind),variants in groups.items():
        item=dict(topic=topic,kind=kind,variants=variants)
        if 'zh' in variants and 'en' in variants:
            zh,en=variants['zh'],variants['en']
            item['en_minus_zh']=dict(hit_rank_deltas={key:en['hit_ranks'][key]-value for key,value in zh['hit_ranks'].items() if key in en['hit_ranks']},
                pair_margin_deltas={key:en['pair_margins'][key]-value for key,value in zh['pair_margins'].items()
                    if value is not None and en['pair_margins'].get(key) is not None})
        report['language_variants'].append(item)
    report['breakdowns']={}
    for field in ('topic','query_language','kind'):
        groups=defaultdict(list)
        for case in report['cases']: groups[case[field]].append(case)
        report['breakdowns'][field]={}
        for key,cases in groups.items():
            rows=[pair for case in cases for pair in case['pairs']]
            hits=[row for case in cases for row in case['ranking'] if row['label']=='hit']
            report['breakdowns'][field][key]=dict(cases=len(cases),expected_pairs=len(rows),
                pair_passes=sum(row['status']=='pass' for row in rows),ties=sum(row['status']=='tie' for row in rows),
                misorders=sum(row['status']=='misordered' for row in rows),unscored=sum(row['status']=='unscored' for row in rows),
                topic_hit_occurrences=len(hits),topic_hits_below_threshold=sum(row['display_group']=='below_threshold' for row in hits))
    report['completed_at']=datetime.now(timezone.utc).isoformat()
    save_json(output/'report.json',report)
    (output/'report.html').write_text(render_report(report),encoding='utf8')
    return report

def main(argv=None,transport=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixture',type=Path,default=DEFAULT_FIXTURE)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--base-url',default='http://127.0.0.1:8765')
    parser.add_argument('--max-pairs',type=int,default=64)
    args=parser.parse_args(argv)
    try:
        base=local_base(args.base_url)
        if args.output.exists(): raise ValueError('output already exists; evidence cannot be overwritten')
        raw,fixture,records,total=load_fixture(args.fixture,args.max_pairs)
        report=run(raw,fixture,records,total,args.output,base,transport)
    except (OSError,ValueError,TypeError,KeyError,RetrievalError) as error:
        print('Preflight rejected: '+type(error).__name__,file=sys.stderr);return 2
    summary=report['summary']
    print(json.dumps(summary,ensure_ascii=False))
    return 2 if summary['case_errors'] else 0 if summary['pair_passes']==summary['expected_pairs'] else 1

if __name__=='__main__':
    raise SystemExit(main())
