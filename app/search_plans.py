"""Optional search-word generation; not retrieval or evidence generation."""
import asyncio
from datetime import datetime, timezone
import json

import httpx

from app.paper_models import RetrievalError, SearchNeed, SearchPlan

PROMPT = '''你帮助企业用户把已明确的技术需求组织为科研文献检索词。
输入包含problem、goals、contexts、existing_conditions、constraints，不含未知事项。
仅据已明确的主题和对象建议一个英文检索式，不能编造技术、来源或论文，也不要把预算数字硬塞进主题词。
只返回JSON对象：query（1至200字符），explanation_zh（1至500字符中文说明），
terms（最多8组{zh,en}中英术语，每个值1至100字符）。不返回其他字段，不自动执行检索。'''


async def generate_search_plan(need: SearchNeed, settings, transport=None):
    if not settings.configured:
        raise RetrievalError('not_configured', '未配置 DeepSeek，仍可手动填写检索词。', 503)
    try:
        async with asyncio.timeout(60):
            async with httpx.AsyncClient(timeout=60, transport=transport) as client:
                response = await client.post(settings.base_url.rstrip('/') + '/chat/completions',
                    headers={'Authorization': f'Bearer {settings.api_key}'}, json={
                        'model': settings.model, 'messages': [{'role': 'system', 'content': PROMPT},
                        {'role': 'user', 'content': json.dumps(need.model_dump(), ensure_ascii=False)}],
                        'response_format': {'type': 'json_object'}, 'thinking': {'type': 'disabled'}, 'max_tokens': 4096})
    except (httpx.TimeoutException, TimeoutError):
        raise RetrievalError('timeout', '检索词建议超时，已有输入与记录已保留。', 504) from None
    except httpx.RequestError:
        raise RetrievalError('network_error', '无法连接生成服务，仍可手动填写检索词。') from None
    errors = {401: ('provider_auth', '模型认证失败，请检查本地配置。'),
              403: ('provider_auth', '模型认证失败，请检查本地配置。'),
              402: ('insufficient_balance', '模型账户余额不足，仍可手动填写检索词。'),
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
        plan = SearchPlan.model_validate(json.loads(choice['message']['content']))
    except (ValueError, TypeError, KeyError, IndexError):
        raise RetrievalError('invalid_response', '检索词建议未通过格式检查，已有输入与记录已保留。') from None
    return plan.model_dump() | {'model': settings.model, 'generated_at': datetime.now(timezone.utc).isoformat()}
