"""Offline checks for the single approved experiment; never load credentials."""
import asyncio
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import sys

import httpx
import pytest

ROOT=Path.cwd()
sys.path.insert(0,str(ROOT))

def module():
    path=ROOT/'outputs/paired-eval-preflight-2026-10-23/run_live.py'
    assert path.is_file(), 'Approved paired evaluator is not implemented yet'
    spec=importlib.util.spec_from_file_location('paired_live',path)
    m=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m

def test_frozen_input_and_blinding(tmp_path):
    m=module();d=m.preflight()
    assert len(d['holdout_cases'])==24 and len(d['comparison']['batches'])==16
    changed=tmp_path/'changed.json'
    changed.write_bytes(m.SOURCE.read_bytes()+b' ')
    with pytest.raises(ValueError,match='fingerprint'):
        m.preflight(changed)
    for b in d['comparison']['batches']:
        payload=json.loads(b['request']['messages'][1]['content'])
        assert all(set(i)=={'case_id','claim_text','source_units'} for i in payload['items'])

def test_summary_keeps_missing_answers_in_fixed_denominator():
    m=module();data=m.initial_data(m.preflight())
    summary=m.summarize(data)
    for arm in summary['variants'].values():
        assert arm['fixed_denominator']==24 and arm['incomplete']==24
        assert arm['accepted_matches']==0 and arm['raw_label_matches']==0
        assert arm['accepted_agreement_all']==0
        assert {c['planned'] for c in arm['categories'].values()}=={8}

def test_raw_label_and_extra_protocol_failure_are_reported_separately():
    m=module();data=m.initial_data(m.preflight())
    row=next(r for r in data['results'] if r['variant']=='revised')
    row.update(status='incomplete',raw_model_verdict=row['expected_verdict'],
        error='relation_verdict_mismatch',flags=['relation_verdict_mismatch'])
    s=m.summarize(data)['variants']['revised']
    assert s['raw_label_matches']==1 and s['accepted_matches']==0 and s['incomplete']==24
    assert s['protocol_errors']=={'relation_verdict_mismatch':1}

def test_paired_change_is_not_replaced_with_numeric_guard():
    m=module();data=m.initial_data(m.preflight())
    for r in data['results']:
        r.update(status='completed',model_verdict=r['expected_verdict'],raw_model_verdict=r['expected_verdict'])
    data['results'][0]['model_verdict']='invalid'
    data['results'][0]['raw_model_verdict']='invalid'
    s=m.summarize(data)
    assert s['paired']['revised_only_correct']==1
    assert s['paired']['baseline_only_correct']==0
    assert s['variants']['baseline']['accepted_matches']==23
    assert s['variants']['revised']['accepted_matches']==24

@pytest.mark.parametrize('bad',[[],{},['supported']])
def test_malformed_verdict_can_still_be_reported_as_unfinished(bad):
    m=module();data=m.initial_data(m.preflight())
    data['results'][0].update(status='incomplete',raw_model_verdict=bad,error='invalid_item_contract')
    data['summary']=m.summarize(data)
    assert '标签无效' in m.render(data)
    assert data['summary']['variants']['baseline']['incomplete']==24

def test_unsent_budget_refusal_is_not_a_request_with_unknown_usage():
    m=module();data=m.initial_data(m.preflight())
    data['batches'][0]['status']='not_sent'
    assert m.summarize(data)['unknown_usage_requests']==0

@pytest.mark.parametrize('mode',['missing','auth'])
def test_actual_budget_client_no_retry_and_durable_results(tmp_path,mode):
    m=module();source=m.preflight()
    answers={r['case_id']:r['expected_verdict'] for r in source['holdout_cases']}
    mapping={'supported':'entails','contradicted':'counterexample','insufficient':'not_established'}
    received=[]
    def handler(request):
        body=json.loads(request.content)
        items=json.loads(body['messages'][1]['content'])['items']
        revised='evidence_relation' in body['messages'][0]['content']
        received.append((revised,[i['case_id'] for i in items]))
        assert 'expected_verdict' not in request.content.decode()
        if mode=='auth': return httpx.Response(401)
        rows=[]
        for i in items:
            label=answers[i['case_id']]
            row=dict(case_id=i['case_id'],verdict=label,reason='原文核对。',unit_ids=[i['source_units'][0]['unit_id']])
            if revised: row['evidence_relation']=mapping[label]
            rows.append(row)
        if revised and len(received)==2: rows.pop()
        return httpx.Response(200,json={'model':'deepseek-flash','choices':[{'finish_reason':'stop','message':{'content':json.dumps({'reviews':rows})}}],
            'usage':{'prompt_tokens':100,'completion_tokens':100,'total_tokens':200}})
    out=tmp_path/'run'
    client=m.BudgetedFlashClient(out,transport=httpx.MockTransport(handler),max_calls=16,budget_cny=1)
    try: result=asyncio.run(m.execute(source,client,out))
    finally: client.close()
    saved=json.loads((out/'results.json').read_text(encoding='utf-8'))
    assert saved==result
    assert (out/'report.html').is_file()
    assert len(received)==(1 if mode=='auth' else 16)
    assert result['ledger']['calls']==len(received)
    if mode=='auth':
        assert result['stop_reason']=='provider_auth'
        assert result['summary']['unknown_usage_requests']==1
    else:
        assert result['summary']['variants']['baseline']['accepted_matches']==24
        assert result['summary']['variants']['revised']['accepted_matches']==23
        assert result['summary']['variants']['revised']['incomplete']==1
        assert result['summary']['known_usage']['total_tokens']==3200
        assert result['summary']['charged_upper_cny']==0.016
