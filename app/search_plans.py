"""Optional search-word generation; not retrieval or evidence generation."""
import asyncio
from datetime import datetime, timezone
import json

import httpx

from app.paper_models import RetrievalError, SearchNeed, SearchPlan

PROMPT = '''你帮助企业用户把已明确的技术需求组织为科研文献检索词。
输入包含problem、goals、contexts、existing_conditions、constraints，不含未知事项。
为OpenAlex的首次文献召回建议一个简洁英文query；这里只提出建议，不执行检索。
query只保留1—2个核心技术概念，围绕技术对象和技术问题，通常用2—5个英文词表达；这是选择概念，不是机械截断词数。
OpenAlex中空格分开的裸词默认按AND匹配，叠加过多词会要求研究同时满足全部内容。
不要把terms列表中的所有术语或同义词，以及整段需求串联成多条件AND检索式。
确需同义词时，可在同一核心概念内使用一组括号OR，不把近义词重复作为额外AND条件。
工况、数值指标、预算、禁止事项及部署限制保留在原需求卡，供后续适用性核对；在explanation_zh说明本次query选取的核心及没有纳入的条件。
只有定义核心技术对象或问题本身必需的场景信息才作为核心概念的一部分，不机械追加或删除所有场景词。
terms用于中英术语解释及人工考虑后续扩展，不表示每一项都必须加入query；不要据此自动扩写query。
仅据用户明确提供的信息建议词语，不能编造技术、来源或论文，不声称已经找到资料或验证方案。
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
