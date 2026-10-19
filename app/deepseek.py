import asyncio
from datetime import datetime, timezone
import json

import httpx

from app.config import Settings
from app.models import ModelRun, validate_model_draft
from app.prompts import SYSTEM_PROMPT


class GenerationError(Exception):
    def __init__(self, code: str, message: str, status_code: int):
        super().__init__(message)
        self.code, self.message, self.status_code = code, message, status_code


def invalid_response() -> GenerationError:
    return GenerationError("invalid_response", "模型返回内容未通过格式或原文引用检查，原有需求卡已保留。请修改描述后再试。", 502)


async def generate_card(
    text: str,
    settings: Settings,
    transport: httpx.AsyncBaseTransport | None = None,
) -> ModelRun:
    if not settings.configured:
        raise GenerationError("not_configured", "请在本地 .env 配置 DeepSeek 密钥后重启服务。手动填写与下载仍可使用。", 503)
    try:
        async with asyncio.timeout(60):
            async with httpx.AsyncClient(timeout=60, transport=transport) as client:
                response = await client.post(
                    settings.base_url.rstrip("/") + "/chat/completions",
                    headers={"Authorization": f"Bearer {settings.api_key}"},
                    json={"model": settings.model, "messages": [
                        {"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": text}],
                        "response_format": {"type": "json_object"}, "thinking": {"type": "disabled"},
                        "max_tokens": 4096},
                )
    except (httpx.TimeoutException, TimeoutError):
        raise GenerationError("timeout", "模型请求超时，原有内容已保留。请稍后再试。", 504) from None
    except httpx.RequestError:
        raise GenerationError("network_error", "暂时无法连接模型服务，请检查网络及服务地址。原有内容已保留。", 502) from None

    if response.status_code in (401, 403):
        raise GenerationError("provider_auth", "模型认证失败，请检查本地密钥及账户权限后重启服务。", 502)
    if response.status_code == 402:
        raise GenerationError("insufficient_balance", "模型账户余额不足，请检查 DeepSeek 账户。", 502)
    if response.status_code == 429:
        raise GenerationError("rate_limited", "模型服务请求过于频繁，请稍后再试。", 429)
    if response.status_code != 200:
        raise invalid_response()
    try:
        choice = response.json()["choices"][0]
        content = choice["message"]["content"]
        if choice.get("finish_reason") != "stop" or not isinstance(content, str) or not content.strip():
            raise ValueError("Incomplete response")
        draft = validate_model_draft(json.loads(content), text)
    except (ValueError, TypeError, KeyError, IndexError):
        raise invalid_response() from None
    return ModelRun(source_text=text, model=settings.model,
                    generated_at=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"), model_draft=draft)
