"""Controlled follow-up: actual batch checklist, partial failures and no re-spending."""
import asyncio
from copy import deepcopy
import importlib
import json

import pytest

from test_eval_runner import case


def runner():
    try:
        return importlib.import_module('evals.run_evidence_units')
    except ModuleNotFoundError:
        pytest.fail('Source-unit evaluation runner is not implemented')


def selection():
    return dict(technical_points=[dict(text='合成技术点',unit_ids=['u000001'])],
        conditions=[dict(text='合成条件',unit_ids=['u000001'])],limitations=[],
        inferences=[dict(text='初步推测，尚待验证。',unit_ids=['u000001'])],
        relevance=dict(level='unclear',text='尚不确定适用性。',unit_ids=[]),open_questions=['实际工况是什么？'])


class Client:
    def __init__(self, mode='success'):
        self.mode=mode;self.calls=[]
    async def call(self,messages,*,task_id,stage):
        self.calls.append((task_id,stage))
        if stage=='generate':
            payload=selection()
            if self.mode=='bad_generation':payload['technical_points'][0]['unit_ids']=['bad-unit']
        else:
            body=json.loads(messages[1]['content'])
            identifiers=body['expected_item_ids']
            if self.mode=='timeout' and len(self.calls)==2:return dict(ok=False,error='timeout',payload=None)
            if self.mode=='auth':return dict(ok=False,error='provider_auth',payload=None)
            if self.mode=='missing' and len(self.calls)==2:identifiers=identifiers[:1]
            payload={'reviews':[dict(item_id=i,verdict='unclear',reason='合成复核尚不确定。',unit_ids=[]) for i in identifiers]}
        return dict(ok=True,error=None,payload=payload,usage=dict(prompt_tokens=10,completion_tokens=5,total_tokens=15))


def test_end_to_end_copies_source_runs_exact_batches_and_checkpoints_no_retry(tmp_path):
    module=runner();client=Client()
    result=asyncio.run(module.run_unit_evaluation(case(),client,tmp_path))
    assert result['generation']['valid'] is True
    assert result['generation']['draft']['technical_points'][0]['citations'][0]['quote']=='1.一种合成结构，包含散热片。\n'
    assert [stage for _,stage in client.calls]==['generate','judge','judge']
    assert result['review']['status']=='completed'
    assert result['review']['planned_items']==4 and result['review']['completed_items']==4
    assert result['review']['unfinished']==[]
    assert json.loads((tmp_path/'results.json').read_text(encoding='utf-8'))==result
    assert '未完成' in (tmp_path/'report.html').read_text(encoding='utf-8')
    other=Client()
    assert asyncio.run(module.run_unit_evaluation(case(),other,tmp_path))==result
    assert other.calls==[]


@pytest.mark.parametrize('mode,expected_finished,reason',[('missing',2,'missing'),('timeout',1,'timeout')])
def test_missing_or_timeout_stays_unfinished_while_next_batch_can_complete(tmp_path,mode,expected_finished,reason):
    client=Client(mode)
    result=asyncio.run(runner().run_unit_evaluation(case(),client,tmp_path))
    assert result['review']['status']=='incomplete'
    assert result['review']['completed_items']==expected_finished
    assert reason in {x['reason'] for x in result['review']['unfinished']}
    assert len(client.calls)==3  # Failed batch is never retried.


def test_invalid_generation_retains_raw_failure_and_does_not_pay_review(tmp_path):
    client=Client('bad_generation')
    result=asyncio.run(runner().run_unit_evaluation(case(),client,tmp_path))
    assert result['generation']['valid'] is False
    assert result['raw_generation']['payload']['technical_points'][0]['unit_ids']==['bad-unit']
    assert len(client.calls)==1 and result['review']['status']=='not_started'


def test_critical_auth_stops_future_batches_and_marks_every_unreviewed_item(tmp_path):
    client=Client('auth')
    result=asyncio.run(runner().run_unit_evaluation(case(),client,tmp_path))
    assert len(client.calls)==2
    assert result['stop_reason']=='provider_auth'
    assert result['review']['completed_items']==0 and len(result['review']['unfinished'])==4


def test_changed_source_or_need_cannot_resume_into_saved_paid_results(tmp_path):
    module=runner();asyncio.run(module.run_unit_evaluation(case(),Client(),tmp_path))
    changed=deepcopy(case());changed['need_snapshot']='另一个需求'
    unused=Client()
    with pytest.raises(ValueError):asyncio.run(module.run_unit_evaluation(changed,unused,tmp_path))
    assert unused.calls==[]


def test_interrupted_checkpoint_does_not_repeat_possible_paid_generation(tmp_path):
    module=runner();asyncio.run(module.run_unit_evaluation(case(),Client(),tmp_path))
    saved=json.loads((tmp_path/'results.json').read_text(encoding='utf-8'))
    saved.pop('finished_at');saved['status']='running';saved['generation']={'valid':False}
    saved['review']={'status':'not_started','planned_items':0,'completed_items':0,'unfinished':[],'reviews':[],'batches':[]}
    (tmp_path/'results.json').write_text(json.dumps(saved,ensure_ascii=False),encoding='utf-8')
    unused=Client();resumed=asyncio.run(module.run_unit_evaluation(case(),unused,tmp_path))
    assert unused.calls==[] and resumed['stop_reason']=='interrupted'


def test_budget_refusal_never_marks_unreviewed_items_as_passed(tmp_path):
    from evals.budget import BudgetError
    class Limited(Client):
        async def call(self,messages,*,task_id,stage):
            if stage=='judge':raise BudgetError('approved call limit reached')
            return await super().call(messages,task_id=task_id,stage=stage)
    client=Limited();result=asyncio.run(runner().run_unit_evaluation(case(),client,tmp_path))
    assert result['stop_reason']=='budget_limit'
    assert result['review']['completed_items']==0 and len(result['review']['unfinished'])==4


def test_input_size_refusal_is_reported_separately_from_budget_exhaustion(tmp_path):
    from evals.budget import BudgetError
    class Oversize(Client):
        async def call(self,messages,*,task_id,stage):
            if stage=='judge':raise BudgetError('serialized request body exceeds 80000 UTF-8 bytes')
            return await super().call(messages,task_id=task_id,stage=stage)
    result=asyncio.run(runner().run_unit_evaluation(case(),Oversize(),tmp_path))
    assert result['stop_reason']=='input_limit'
    assert {x['reason'] for x in result['review']['unfinished']}=={'input_limit'}


def test_outer_deadline_cancels_active_request_without_extra_calls(tmp_path):
    class Slow(Client):
        cancelled=False
        async def call(self,messages,*,task_id,stage):
            self.calls.append((task_id,stage))
            try:await asyncio.sleep(60)
            except asyncio.CancelledError:self.cancelled=True;raise
    client=Slow();result=asyncio.run(runner().run_unit_evaluation(case(),client,tmp_path,time_limit=.01))
    assert client.cancelled and len(client.calls)==1
    assert result['stop_reason']=='time_limit'
