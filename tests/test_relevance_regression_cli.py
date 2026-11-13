"""Mock loopback scoring only: no model weights or actual network calls."""
import importlib
import json
from pathlib import Path

import httpx

FIXTURE = Path(__file__).resolve().parents[1] / 'evals/fixtures/relevance-regression-2026-10-25.json'

def subject():
    return importlib.import_module('evals.run_relevance_regression')

def transport(calls, broken=False, ordered_scores=None):
    def handle(request):
        calls.append(request)
        assert request.url.host == '127.0.0.1'
        payload = json.loads(request.content)
        rows = []
        for paper in payload['papers']:
            rows.append(dict(id=paper['id'],raw_score=(ordered_scores or {}).get(paper['id'],-2.0),tokens_before=2,tokens_after=2,
                truncated=False,passage_used=paper['title'],input_ids=[1,2]))
        if broken: rows.pop()
        return httpx.Response(200,json=dict(model='BAAI/bge-reranker-v2-m3',
            revision='953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e',device='cuda:0',dtype='float16',
            max_length=512,query_max_tokens=192,batch_size=3,duration_ms=1.0,scores=rows))
    return httpx.MockTransport(handle)

def test_strict_ties_fail_and_threshold_audit_is_separate(tmp_path):
    calls=[]
    result = subject().main(['--fixture',str(FIXTURE),'--output',str(tmp_path/'out')],transport=transport(calls))
    report=json.loads((tmp_path/'out/report.json').read_text(encoding='utf8'))
    assert result == 1
    assert len(calls) == 8
    assert report['summary']['scoring_pairs_attempted'] == 32
    assert report['summary']['expected_pairs'] == 26
    assert report['summary']['pair_ties'] == 26
    assert report['summary']['pair_passes'] == 0
    assert report['summary']['topic_hits_below_threshold'] == 10
    assert report['breakdowns']['query_language']['zh']['expected_pairs'] == 13
    assert all(value['pair_passes']==0 for value in report['breakdowns']['topic'].values())
    assert report['language_variants'][0]['en_minus_zh']['hit_rank_deltas']
    assert report['execution']['paid_api_calls'] == 0
    assert report['execution']['automatic_retries'] == 0
    assert 'not general accuracy' in (tmp_path/'out/report.html').read_text(encoding='utf8')
    assert len(list((tmp_path/'out/requests').glob('*.json'))) == 8
    assert len(list((tmp_path/'out/responses').glob('*.json'))) == 8

def test_endpoint_pair_budget_and_hash_fail_before_any_request(tmp_path):
    for args in (['--base-url','https://api.example.org'],['--max-pairs','31']):
        calls=[]
        assert subject().main(['--fixture',str(FIXTURE),'--output',str(tmp_path/'out')]+args,
            transport=transport(calls)) == 2
        assert calls == [] and not (tmp_path/'out').exists()
    data=json.loads(FIXTURE.read_text(encoding='utf8'))
    data['records'][0]['abstract']+='changed'
    bad=tmp_path/'changed.json';bad.write_text(json.dumps(data),encoding='utf8')
    calls=[]
    assert subject().main(['--fixture',str(bad),'--output',str(tmp_path/'out')],transport=transport(calls)) == 2
    assert calls == [] and not (tmp_path/'out').exists()

def test_missing_returned_id_is_retained_as_failure_without_retry(tmp_path):
    calls=[]
    assert subject().main(['--fixture',str(FIXTURE),'--output',str(tmp_path/'out')],
        transport=transport(calls,broken=True)) == 2
    report=json.loads((tmp_path/'out/report.json').read_text(encoding='utf8'))
    assert len(calls)==8 and report['summary']['case_errors']==8
    assert report['summary']['pair_passes']==0
    assert report['summary']['unscored_expected_pairs']==26

def test_misorder_exposes_both_raw_scores_without_relabeling(tmp_path):
    calls=[]
    assert subject().main(['--fixture',str(FIXTURE),'--output',str(tmp_path/'out')],
        transport=transport(calls,ordered_scores={'https://openalex.org/W2610790980':3.0}))==1
    report=json.loads((tmp_path/'out/report.json').read_text(encoding='utf8'))
    case=report['cases'][0]
    assert case['ranking'][0]['id']=='https://openalex.org/W2610790980'
    assert case['ranking'][0]['label']=='contrast'
    failed=case['pairs'][0]
    assert failed['status']=='misordered' and failed['margin']==-5.0
    assert failed['higher_raw']==-2.0 and failed['lower_raw']==3.0

def test_output_cannot_overwrite_prior_evidence(tmp_path):
    target=tmp_path/'out';target.mkdir();(target/'report.json').write_text('keep',encoding='utf8')
    calls=[]
    assert subject().main(['--fixture',str(FIXTURE),'--output',str(target)],transport=transport(calls))==2
    assert not calls and (target/'report.json').read_text(encoding='utf8')=='keep'
