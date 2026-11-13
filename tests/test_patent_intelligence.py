"""Offline boundary tests for patent query planning and the reused BGE adapter."""
import asyncio
import copy
import json

import httpx
import pytest
from pydantic import ValidationError

from app.config import Settings
from app.paper_models import RetrievalError


def plan_payload():
    return {
        'technical_concepts': ['下压力'], 'application_contexts': ['汽车'],
        'expansion_terms': ['气动下压力', '尾翼'],
        'queries': [{'query': '下压力', 'field': 'title', 'rationale': '先检索技术概念，再用汽车场景排序。'},
                    {'query': '尾翼', 'field': 'abstract', 'rationale': '候选同义技术路径，需要人工核对。'}],
        'ranking_query': '汽车行驶中增加气动下压力',
        'explanation_zh': '汽车作为应用场景保留，不把两个词直接拼成名称检索词。',
    }


def call_plan(payload=None, status=200, finish='stop', text=' 下压力 汽车 '):
    from app.patent_intelligence import generate_patent_plan
    from app.patent_intelligence_models import PatentPlanInput
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(status, json={'choices': [{'finish_reason': finish,
            'message': {'content': json.dumps(payload if payload is not None else plan_payload(), ensure_ascii=False)}}]})

    result = asyncio.run(generate_patent_plan(PatentPlanInput(text=text),
        Settings(api_key='unit-secret'), httpx.MockTransport(handler)))
    return result, calls


def test_plan_separates_concept_and_context_and_makes_one_generation_call():
    result, calls = call_plan()
    assert result['technical_concepts'] == ['下压力']
    assert result['application_contexts'] == ['汽车']
    assert [route['query'] for route in result['queries']] == ['下压力', '尾翼']
    assert result['model'] == 'deepseek-flash'
    assert result['generated_at']
    assert 'unit-secret' not in json.dumps(result)
    assert len(calls) == 1
    request = json.loads(calls[0].content)
    assert request['thinking'] == {'type': 'disabled'}
    assert request['response_format'] == {'type': 'json_object'}
    assert json.loads(request['messages'][1]['content']) == {'text': '下压力 汽车'}


def test_plan_requests_reviewable_topic_suggestion_and_preserves_complete_need():
    full_need = '汽车行驶中增加气动下压力；预算十万元，部署到现有车辆，停机时间不超过一天。'
    result, calls = call_plan(text=full_need)

    assert len(calls) == 1
    request = json.loads(calls[0].content)
    assert request['max_tokens'] == 4096
    assert json.loads(request['messages'][1]['content']) == {'text': full_need}
    guidance = request['messages'][0]['content']
    assert '简洁技术主题建议' in guidance
    assert '核心技术对象、技术问题和所属领域' in guidance
    assert '不编造领域、技术或目标' in guidance
    assert '不要把预算、部署、停机等适用性条件及其他约束写入 ranking_query' in guidance
    assert '完整需求保留，供后续适用性分析使用' in guidance
    assert '待人工核对的AI建议' in guidance
    assert '客户端不会自动采用或覆盖使用者当前的BGE排序主题' in guidance
    assert result['ranking_query'] == '汽车行驶中增加气动下压力'


@pytest.mark.parametrize('mutation', [
    lambda p: p.update(queries=[]),
    lambda p: p['queries'].append(copy.deepcopy(p['queries'][0])),
    lambda p: p['queries'][0].update(query='名称=下压力'),
    lambda p: p['queries'][0].update(field='description'),
    lambda p: p.update(extra='not allowed'),
    lambda p: p.update(technical_concepts=['x'] * 7),
    lambda p: p.update(ranking_query='x' * 601),
    lambda p: p.update(expansion_terms=[' ']),
])
def test_invalid_generated_plan_is_rejected_without_silent_repair(mutation):
    payload = plan_payload()
    mutation(payload)
    with pytest.raises(RetrievalError) as error:
        call_plan(payload)
    assert error.value.code == 'invalid_response'


@pytest.mark.parametrize('status,code', [(401, 'provider_auth'), (402, 'insufficient_balance'),
                                      (429, 'rate_limited'), (500, 'invalid_response')])
def test_plan_safe_provider_error(status, code):
    with pytest.raises(RetrievalError) as error:
        call_plan(status=status)
    assert error.value.code == code
    assert 'unit-secret' not in str(error.value)


def test_truncated_plan_is_not_accepted_as_complete():
    with pytest.raises(RetrievalError) as error:
        call_plan(finish='length')
    assert error.value.code == 'invalid_response'


def test_plan_without_config_does_not_call_network():
    from app.patent_intelligence import generate_patent_plan
    from app.patent_intelligence_models import PatentPlanInput
    def forbidden(request):
        raise AssertionError('Unexpected provider call')
    with pytest.raises(RetrievalError) as error:
        asyncio.run(generate_patent_plan(PatentPlanInput(text='散热'), Settings(), httpx.MockTransport(forbidden)))
    assert error.value.code == 'not_configured'


@pytest.mark.parametrize('text', ['', '  ', 'x' * 2001, 123])
def test_plan_input_rejects_empty_overlong_or_non_text(text):
    from app.patent_intelligence_models import PatentPlanInput
    with pytest.raises(ValidationError):
        PatentPlanInput(text=text)


def rerank_body(records=None):
    from app.patent_intelligence_models import PatentRerankInput
    return PatentRerankInput(ranking_query='汽车气动下压力', records=records or [
        {'publication_number': 'CN123456789A', 'title': '可调尾翼', 'abstract': '一种汽车尾翼控制结构。'},
        {'publication_number': 'CN123456780A', 'title': '另一种尾翼', 'abstract': None},
        {'publication_number': 'CN123456781A', 'title': '控制器', 'abstract': '一种气动力控制系统。'},
    ])


def bge_response(ids, raw_scores=None):
    raw_scores = raw_scores or [2., -1.]
    return {'model': 'BAAI/bge-reranker-v2-m3',
        'revision': '953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e', 'max_length': 512,
        'query_max_tokens': 192, 'batch_size': 3, 'device': 'cuda:0', 'dtype': 'torch.float16', 'duration_ms': 2.,
        'scores': [{'id': id_, 'raw_score': score, 'tokens_before': 3, 'tokens_after': 3,
                    'input_ids': [0, 10, 2], 'truncated': False, 'passage_used': '标题\n摘要'}
                   for id_, score in zip(ids, raw_scores)]}


def test_patent_rerank_reuses_bge_scores_and_keeps_missing_abstract_unscored():
    from app.patent_intelligence import rerank_patents
    calls = []
    def handler(request):
        calls.append(request)
        body = json.loads(request.content)
        assert request.url.host == '127.0.0.1'
        assert request.url.path == '/rerank'
        assert [p['id'] for p in body['papers']] == ['CN123456789A', 'CN123456781A']
        assert body['ranking_query'] == '汽车气动下压力'
        return httpx.Response(200, json=bge_response(['CN123456789A', 'CN123456781A']))
    result = asyncio.run(rerank_patents(rerank_body(), Settings(), httpx.MockTransport(handler)))
    assert result['rerank']['status'] == 'succeeded'
    assert len(calls) == 1
    rows = result['records']
    assert [r['publication_number'] for r in rows] == ['CN123456789A', 'CN123456780A', 'CN123456781A']
    assert rows[0]['raw_score'] == 2.
    assert rows[0]['score'] == pytest.approx(0.7615941559557649)
    assert rows[0]['display_group'] == 'recommended'
    assert rows[0]['rerank_rank'] == 1
    assert rows[2]['score'] == pytest.approx(-0.46211715726000974)
    assert rows[2]['display_group'] == 'supplementary'
    assert rows[2]['rerank_rank'] == 2
    assert rows[1]['score'] is None and rows[1]['unscored_reason'] == 'missing_abstract'
    assert rows[1]['display_group'] == 'unscored'
    assert rows[1]['truncated'] is False
    assert rows[0]['input_ids'] == [0, 10, 2]
    assert rows[0]['passage_used'] == '标题\n摘要'
    assert result['score_transform'] == 'tanh_half_logit_v1'
    assert result['thresholds']['recommended']['lower'] == 0


def test_no_patent_abstract_never_calls_bge_or_generation():
    from app.patent_intelligence import rerank_patents
    def forbidden(request):
        raise AssertionError('Missing abstracts must not be sent for title-only scoring')
    body = rerank_body([{'publication_number': 'CN123456789A', 'title': '标题', 'abstract': '  '}])
    result = asyncio.run(rerank_patents(body, Settings(api_key='unused'), httpx.MockTransport(forbidden)))
    assert result['rerank']['status'] == 'not_applicable'
    assert result['records'][0]['unscored_reason'] == 'missing_abstract'
    assert result['records'][0]['display_group'] == 'unscored'
    assert result['records'][0]['truncated'] is False


def test_mismatched_bge_ids_fail_whole_batch_without_score_leakage():
    from app.patent_intelligence import rerank_patents
    def handler(request):
        return httpx.Response(200, json=bge_response(['CN123456789A', 'CN999999999A']))
    result = asyncio.run(rerank_patents(rerank_body(), Settings(), httpx.MockTransport(handler)))
    assert result['rerank']['status'] == 'failed'
    assert result['rerank']['error']['code'] == 'invalid_response'
    assert all(row['score'] is None and row['raw_score'] is None for row in result['records'])
    assert all(row['display_group'] == 'unscored' for row in result['records'])
    assert all(row['truncated'] is False for row in result['records'])
    assert result['records'][0]['unscored_reason'] == 'invalid_response'
    assert result['records'][1]['unscored_reason'] == 'missing_abstract'


def test_rerank_rejects_external_bge_url_without_network():
    from app.patent_intelligence import rerank_patents
    def forbidden(request):
        raise AssertionError('Only loopback may receive BGE requests')
    result = asyncio.run(rerank_patents(rerank_body(), Settings(reranker_base_url='https://example.test'),
        httpx.MockTransport(forbidden)))
    assert result['rerank']['status'] == 'unavailable'
    assert result['records'][0]['score'] is None


@pytest.mark.parametrize('change', [
    lambda b: b.update(records=[]),
    lambda b: b.update(records=b['records'] * 31),
    lambda b: b['records'].append(copy.deepcopy(b['records'][0])),
    lambda b: b['records'][0].update(publication_number='https://example.test'),
    lambda b: b['records'][0].update(abstract='x' * 30001),
    lambda b: b['records'][0].update(title=' '),
    lambda b: b['records'][0].update(secret='no'),
    lambda b: b.update(ranking_query=' '),
    lambda b: b.update(ranking_query='x' * 601),
])
def test_patent_rerank_rejects_invalid_batch(change):
    from app.patent_intelligence_models import PatentRerankInput
    body = {'ranking_query': '汽车', 'records': [
        {'publication_number': 'CN123456789A', 'title': '尾翼', 'abstract': '摘要'}]}
    change(body)
    with pytest.raises(ValidationError):
        PatentRerankInput.model_validate(body)
