"""Generate reviewable patent routes, then reuse the validated local BGE adapter."""
import asyncio
import copy
from datetime import datetime, timezone
import json

import httpx

from app.paper_models import RetrievalError
from app.patent_intelligence_models import PatentPlan, PatentPlanInput, PatentRerankInput
from app.retrieval import rerank_papers, THRESHOLDS, TRANSFORM

PROMPT = '''你帮助企业用户提出中国专利检索计划。这里只生成建议，不执行检索，不声称找到专利或方案。
把输入拆成技术概念 technical_concepts 和应用场景 application_contexts；保留二者的区别。
提出最多4条互不相同的普通关键词检索路线 queries，每条使用一个简短中文技术概念或候选同义词。
不要把应用场景和技术概念用空格拼成一个检索词；例如“下压力 汽车”应先检索“下压力”，保留“汽车”用于后续相关性排序。
可提出 expansion_terms 作为需要使用者人工核对的扩展假设，不能将其写成已证实事实、引用、专利或来源。
query 只允许1至100字符普通关键词，不使用布尔式、字段表达式或网址，不含 < > ' & \\ / * # @ + - ? = ; 及控制字符。
field 仅为 title（名称）或 abstract（摘要）。每条 rationale 用中文解释选词依据及检索意图。
ranking_query 是供本地BGE与中文专利材料比较的简洁技术主题建议，必须使用简短中文技术主题，至少包含中文汉字；可保留PLC、AI等必要英文缩写，不能仅返回英文关键词。
仅包含用户已提供的核心技术对象、技术问题和所属领域；不编造领域、技术或目标。
不要把预算、部署、停机等适用性条件及其他约束写入 ranking_query；完整需求保留，供后续适用性分析使用。
ranking_query 仅为待人工核对的AI建议，客户端不会自动采用或覆盖使用者当前的BGE排序主题。
仅返回完整JSON对象，所有字段必需，不含额外字段：
technical_concepts（最多6个1至100字符字符串）、application_contexts（最多6个1至100字符字符串）、
expansion_terms（最多8个1至100字符字符串）、queries（1至4条{query,field,rationale}，rationale为1至300字符）、
ranking_query（1至600字符）、explanation_zh（1至800字符中文，说明建议仍需人工确认，不等于全部相关专利或解决方案）。'''


async def generate_patent_plan(body: PatentPlanInput, settings, transport=None):
    if not settings.configured:
        raise RetrievalError('not_configured', '未配置 DeepSeek，仍可手动填写专利检索词。', 503)
    try:
        async with asyncio.timeout(60):
            async with httpx.AsyncClient(timeout=60, transport=transport) as client:
                response = await client.post(settings.base_url.rstrip('/') + '/chat/completions',
                    headers={'Authorization': f'Bearer {settings.api_key}'}, json={
                        'model': settings.model,
                        'messages': [{'role': 'system', 'content': PROMPT},
                                     {'role': 'user', 'content': json.dumps(body.model_dump(), ensure_ascii=False)}],
                        'response_format': {'type': 'json_object'}, 'thinking': {'type': 'disabled'},
                        'max_tokens': 4096})
    except (httpx.TimeoutException, TimeoutError):
        raise RetrievalError('timeout', '专利检索计划生成超时，已有输入与记录已保留。', 504) from None
    except httpx.RequestError:
        raise RetrievalError('network_error', '无法连接生成服务，仍可手动填写专利检索词。') from None
    errors = {401: ('provider_auth', '模型认证失败，请检查本地配置。'),
              403: ('provider_auth', '模型认证失败，请检查本地配置。'),
              402: ('insufficient_balance', '模型账户余额不足，仍可手动填写专利检索词。'),
              429: ('rate_limited', '模型服务限流，请稍后主动重试。')}
    if response.status_code in errors:
        code, message = errors[response.status_code]
        raise RetrievalError(code, message, 429 if response.status_code == 429 else 502)
    try:
        if response.status_code != 200:
            raise ValueError()
        choice = response.json()['choices'][0]
        if not isinstance(choice, dict) or choice.get('finish_reason') != 'stop':
            raise ValueError()
        plan = PatentPlan.model_validate(json.loads(choice['message']['content']))
    except (ValueError, TypeError, KeyError, IndexError):
        raise RetrievalError('invalid_response', '专利检索计划未通过格式检查，已有输入与记录已保留。') from None
    return plan.model_dump() | {'model': settings.model, 'generated_at': datetime.now(timezone.utc).isoformat()}


async def rerank_patents(body: PatentRerankInput, settings, transport=None):
    candidates = []
    score_fields = ('raw_score', 'score', 'display_group', 'rerank_rank', 'unscored_reason',
                    'tokens_before', 'tokens_after', 'truncated', 'passage_used', 'input_ids')
    for rank, record in enumerate(body.records, 1):
        available = record.abstract is not None and bool(record.abstract.strip())
        candidate = {'id': record.publication_number, 'title': record.title, 'abstract': record.abstract,
                     'original_rank': rank, 'abstract_status': 'available' if available else 'missing'}
        candidate.update({field: None for field in score_fields})
        candidate['display_group'] = 'unscored'
        candidate['truncated'] = False
        candidate['unscored_reason'] = None if available else 'missing_abstract'
        candidates.append(candidate)
    rerank = await rerank_papers(candidates, body.ranking_query, settings, transport)
    return {'ranking_query': body.ranking_query,
            'records': [{'publication_number': candidate['id']} |
                        {field: candidate[field] for field in score_fields} for candidate in candidates],
            'rerank': rerank, 'score_transform': TRANSFORM, 'thresholds': copy.deepcopy(THRESHOLDS)}
