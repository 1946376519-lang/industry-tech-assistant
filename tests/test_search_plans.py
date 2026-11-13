"""Search-plan prompt and adapter boundaries, with no real model requests."""
import asyncio
import copy
import json
import re
from types import SimpleNamespace

import httpx
import pytest

from app.paper_models import RetrievalError, SearchNeed
from app.search_plans import generate_search_plan


SETTINGS = SimpleNamespace(configured=True, api_key='test-only-key',
                           model='deepseek-flash', base_url='https://model.invalid')
NEED = SearchNeed(problem='滚动轴承振动异常，需要识别早期故障', goals=['故障识别准确率达到95%'],
                  contexts=['高湿环境连续运行'], existing_conditions=['现有振动传感器'],
                  constraints=['不更换主机', '单台改造预算2000元'])
PLAN = {'query': 'bearing fault diagnosis', 'explanation_zh': '先查找轴承故障诊断研究；工况和改造限制保留供后续核对。',
        'terms': [{'zh': '轴承', 'en': 'bearing'}, {'zh': '故障诊断', 'en': 'fault diagnosis'},
                  {'zh': '振动', 'en': 'vibration'}, {'zh': '高湿环境', 'en': 'humid environment'},
                  {'zh': '传感器', 'en': 'sensor'}]}


def generate(response_plan):
    requests = []

    def provider(request):
        requests.append(request)
        assert request.url.path == '/chat/completions'
        return httpx.Response(200, json={'choices': [{'finish_reason': 'stop',
            'message': {'content': json.dumps(response_plan, ensure_ascii=False)}}]})

    result = asyncio.run(generate_search_plan(NEED, SETTINGS, httpx.MockTransport(provider)))
    return result, requests


def test_outbound_prompt_defines_small_core_query_and_does_not_require_all_terms():
    _, requests = generate(PLAN)
    instructions = json.loads(requests[0].content)['messages'][0]['content']
    # This checks the instructions actually sent at the API boundary, not model quality.
    assert 'OpenAlex' in instructions and 'AND' in instructions
    assert re.search(r'1\s*[—–-]\s*2\s*个核心技术概念', instructions)
    assert re.search(r'2\s*[—–-]\s*5\s*个英文词', instructions)
    assert all(word in instructions for word in ('工况', '数值指标', '禁止事项', 'terms', 'explanation_zh'))
    assert re.search(r'不要[^。\n]*terms[^。\n]*(?:全部|所有)[^。\n]*AND', instructions)


def test_adapter_preserves_full_need_and_reference_terms_without_expanding_query():
    original_need = copy.deepcopy(NEED.model_dump())
    result, requests = generate(PLAN)
    outbound = json.loads(requests[0].content)
    assert json.loads(outbound['messages'][1]['content']) == original_need
    assert NEED.model_dump() == original_need
    assert result['query'] == 'bearing fault diagnosis'
    assert result['terms'] == PLAN['terms']
    assert 'AND' not in result['query'] and 'humid' not in result['query']
    assert set(result) == {'query', 'terms', 'explanation_zh', 'model', 'generated_at'}
    assert outbound['response_format'] == {'type': 'json_object'}
    assert len(requests) == 1


def test_invalid_model_plan_does_not_retry_or_return_a_new_ranking_query():
    requests = []

    def provider(request):
        requests.append(request)
        return httpx.Response(200, json={'choices': [{'finish_reason': 'stop',
            'message': {'content': json.dumps(PLAN | {'ranking_query': 'silently overwrite confirmed topic'})}}]})

    with pytest.raises(RetrievalError) as error:
        asyncio.run(generate_search_plan(NEED, SETTINGS, httpx.MockTransport(provider)))
    assert error.value.code == 'invalid_response'
    assert len(requests) == 1
