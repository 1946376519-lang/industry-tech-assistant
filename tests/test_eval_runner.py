"""Frozen-source paired evaluation orchestration, with no real model calls."""
import asyncio
from copy import deepcopy
import importlib
import json
import time
from types import SimpleNamespace

import pytest

from test_patent_evidence import source, draft, independent_hash


def runner():
    try:
        return importlib.import_module('evals.run_patent_evidence')
    except ModuleNotFoundError:
        pytest.fail('Bounded evidence evaluation runner is not implemented')


def case(index=0):
    data=source()
    data['publication_number']=f'CN11900000{index+1}A'
    data['source_hash']=independent_hash(data)
    return dict(case_id=f'case-{index}',source_snapshot=data,need_snapshot='电机过热',
                ranking_query='降低电机温度')


class FakeClient:
    def __init__(self,invalid=False):self.calls=[];self.invalid=invalid
    async def call(self,messages,*,task_id,stage):
        self.calls.append((task_id,stage))
        payload=draft()
        if stage=='generate' and self.invalid:
            payload['technical_points'][0]['citations'][0]['quote']='不存在的引文'
        if stage=='judge':
            payload={'reviews':[dict(item_id=item,verdict='unclear',reason='合成裁判未确定。',evidence=[]) for item in ('technical_points:0','relevance')]}
        return dict(request_id=str(len(self.calls)),ok=True,payload=payload,error=None,
                    usage={'prompt_tokens':10,'completion_tokens':10,'total_tokens':20},cost_cny=.0001)


def test_job_schedule_pairs_same_source_and_alternates_prompt_order():
    value=runner().build_jobs([case(0),case(1)])
    assert [(j['case_id'],j['variant']) for j in value]==[
        ('case-0','baseline'),('case-0','current'),('case-1','current'),('case-1','baseline')]


def test_local_manifest_checks_identity_hash_uniqueness_and_five_case_limit():
    module=runner()
    assert module.validate_cases([case()])==[case()]
    for cases in ([case(),case()], [case(i) for i in range(6)]):
        with pytest.raises(ValueError):module.validate_cases(cases)
    changed=case();changed['source_snapshot']['claims'][0]['text']+='改变'
    with pytest.raises(ValueError):module.validate_cases([changed])


def test_one_case_gets_two_generations_two_blind_judgments_and_durable_report(tmp_path):
    module=runner();client=FakeClient()
    result=asyncio.run(module.run_batch([case()],client,tmp_path))
    assert len(client.calls)==4
    assert len(result['results'])==2
    assert all(x['generation']['valid'] for x in result['results'])
    assert all(x['judgment']['valid'] for x in result['results'])
    assert (tmp_path/'results.json').is_file()
    assert (tmp_path/'report.html').is_file()
    assert json.loads((tmp_path/'results.json').read_text(encoding='utf-8'))['results']==result['results']
    # A second invocation must not spend tokens on already checkpointed jobs.
    other=FakeClient()
    resumed=asyncio.run(module.run_batch([case()],other,tmp_path))
    assert other.calls==[] and resumed['results']==result['results']


def test_structural_generation_failure_skips_paid_judge_and_retains_failed_draft(tmp_path):
    client=FakeClient(invalid=True)
    result=asyncio.run(runner().run_batch([case()],client,tmp_path))
    assert len(client.calls)==2
    assert all(not x['generation']['valid'] for x in result['results'])
    assert all(x['judgment']['status']=='skipped' for x in result['results'])
    assert all(x['raw_generation']['payload'] for x in result['results'])


def test_report_escapes_untrusted_text_and_distinguishes_judge_from_human(tmp_path):
    module=runner();data=dict(results=[],limitations=['<script>alert(1)</script>'])
    html=module.render_report(data)
    assert '<script>alert(1)</script>' not in html
    assert '&lt;script&gt;' in html
    assert '模型辅助' in html and '人工' in html


def test_review_auth_failure_stops_further_paid_attempts(tmp_path):
    class Unauthorized(FakeClient):
        async def call(self,messages,*,task_id,stage):
            result=await super().call(messages,task_id=task_id,stage=stage)
            if stage=='judge':result.update(ok=False,error='provider_auth',payload=None)
            return result
    client=Unauthorized()
    result=asyncio.run(runner().run_batch([case()],client,tmp_path))
    assert len(client.calls)==2
    assert result['stop_reason']=='provider_auth'


def test_round_deadline_interrupts_active_call_and_does_not_start_judge(tmp_path,monkeypatch):
    subject=runner()
    # Isolate the active-call timeout from checkpoint filesystem latency. Only
    # the runner's startup clock is fixed; asyncio.wait_for still uses real time.
    monkeypatch.setattr(subject,'time',SimpleNamespace(monotonic=lambda:0.0))
    class Slow(FakeClient):
        async def call(self,messages,*,task_id,stage):
            self.calls.append((task_id,stage))
            try:await asyncio.sleep(1)
            except asyncio.CancelledError:
                self.cancelled=True
                raise
            return {'ok':False,'error':'unexpected'}
    client=Slow()
    started=time.monotonic()
    result=asyncio.run(subject.run_batch([case()],client,tmp_path,time_limit=.01))
    assert time.monotonic()-started<.2
    assert len(client.calls)==1
    assert client.cancelled is True
    assert result['stop_reason']=='time_limit'


def test_round_deadline_before_start_never_calls_provider(tmp_path,monkeypatch):
    subject=runner();ticks=iter([0.0,0.02])
    monkeypatch.setattr(subject,'time',SimpleNamespace(monotonic=lambda:next(ticks)))
    client=FakeClient()
    result=asyncio.run(subject.run_batch([case()],client,tmp_path,time_limit=.01))
    assert not client.calls
    assert result['stop_reason']=='time_limit'
