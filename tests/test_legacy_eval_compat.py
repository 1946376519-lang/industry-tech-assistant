"""Historical paired runs must remain replayable after product prompt upgrades."""
import asyncio
import importlib
from copy import deepcopy

import pytest

from test_eval_runner import case, FakeClient
from test_patent_evidence import draft


def test_product_prompt_change_cannot_rewrite_historical_evaluation_fingerprint(tmp_path,monkeypatch):
    import app.patent_evidence as product
    import evals.evidence_checks as checks
    import evals.run_patent_evidence as runner
    try:
        monkeypatch.setattr(product,'SYSTEM_PROMPT',checks._METADATA_GUARD+'\nProduction protocol A')
        importlib.reload(checks)
        first=asyncio.run(runner.run_batch([case()],FakeClient(),tmp_path))
        monkeypatch.setattr(product,'SYSTEM_PROMPT',checks._METADATA_GUARD+'\nProduction protocol B with source unit IDs')
        importlib.reload(checks)
        no_more_calls=FakeClient()
        resumed=asyncio.run(runner.run_batch([case()],no_more_calls,tmp_path))
        assert resumed['results']==first['results'] and no_more_calls.calls==[]
    finally:
        monkeypatch.undo()
        importlib.reload(checks)


@pytest.mark.parametrize('entrypoint',['generation','messages','judgment'])
def test_historical_protocol_cannot_silently_accept_unreviewed_inferences(entrypoint):
    from evals import evidence_checks as checks
    value=deepcopy(draft());value['inferences']=[deepcopy(value['technical_points'][0])]
    if entrypoint=='generation':assert checks.check_generated(value,case())['valid'] is False
    elif entrypoint=='messages':
        with pytest.raises(ValueError):checks.judge_messages(case(),value)
    else:
        response={'reviews':[dict(item_id=i,verdict='unclear',reason='合成复核',evidence=[]) for i in ('technical_points:0','relevance')]}
        with pytest.raises(ValueError):checks.validate_judgment(response,case(),value)


def test_historical_generation_rejects_new_reference_metadata():
    from evals import evidence_checks as checks
    value=deepcopy(draft());value['technical_points'][0]['citations'][0]['unit_id']='u000001'
    value['technical_points'][0]['citations'][0]['quote']='1.一种合成结构，包含散热片。\n'
    assert checks.check_generated(value,case())['valid'] is False


def test_historical_judge_rejects_unknown_new_reference_metadata():
    from evals import evidence_checks as checks
    value=deepcopy(draft());ref=deepcopy(value['technical_points'][0]['citations'][0]);ref['unit_id']='u999999'
    response={'reviews':[dict(item_id=i,verdict='supported',reason='合成意见',evidence=[ref]) for i in ('technical_points:0','relevance')]}
    with pytest.raises(ValueError):checks.validate_judgment(response,case(),value)
