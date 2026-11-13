"""Re-score explicitly supplied candidates with local BGE, without source acquisition.

The caller owns the candidates' provenance. This adapter cannot authenticate a
new database lookup and never retrieves source material or invokes generation.
"""
from typing import Annotated

from pydantic import Field, StringConstraints, field_validator, model_validator
from starlette.responses import JSONResponse

from app.models import StrictModel
from app.paper_models import RetrievalError
from app.retrieval import MESSAGES, rerank_papers


MAX_BODY_BYTES = 4 * 1024 * 1024
SCORE_FIELDS = ('id', 'raw_score', 'score', 'display_group', 'rerank_rank', 'unscored_reason',
                'tokens_before', 'tokens_after', 'truncated', 'passage_used', 'input_ids')


class PaperRerankCandidate(StrictModel):
    id: Annotated[str, StringConstraints(min_length=1)]
    title: Annotated[str, StringConstraints(min_length=1, max_length=2000)]
    abstract: Annotated[str, StringConstraints(min_length=1, max_length=30000)]
    original_rank: Annotated[int, Field(ge=1)]

    @field_validator('id', 'title', 'abstract')
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError('Candidate text must be nonblank')
        return value


class PaperRerankInput(StrictModel):
    ranking_query: Annotated[str, StringConstraints(min_length=1, max_length=600)]
    papers: list[PaperRerankCandidate] = Field(min_length=1, max_length=30)

    @field_validator('ranking_query')
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError('Matching query must be nonblank')
        return value

    @model_validator(mode='after')
    def unique_ids(self):
        ids = [paper.id for paper in self.papers]
        if len(set(ids)) != len(ids):
            raise ValueError('Candidate IDs must be unique')
        return self


async def rerank_paper_batch(body: PaperRerankInput, settings, transport=None):
    # No old score fields enter this independent working copy. The existing
    # adapter validates every ID, score and runtime field before applying any.
    papers = [paper.model_dump() | {'abstract_status': 'available'} for paper in body.papers]
    outcome = await rerank_papers(papers, body.ranking_query, settings, transport)
    if outcome['status'] != 'succeeded':
        code = (outcome.get('error') or {}).get('code')
        if code not in MESSAGES:
            code = 'invalid_response'
        status = (503 if code in {'not_ready', 'busy', 'queue_timeout'} else
                  504 if code == 'timeout' else
                  422 if code in {'query_too_long', 'invalid_input'} else 502)
        raise RetrievalError(code, MESSAGES[code], status)
    return dict(schema_version='paper-rerank-batch/1.0', status='succeeded',
                scores=[{key: paper[key] for key in SCORE_FIELDS} for paper in papers],
                metadata=outcome['metadata'], source_basis='reused_client_candidates')


class PaperRerankBodyLimitMiddleware:
    """Bound only local recovery POST bodies before a JSON parser receives them."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if (scope['type'] != 'http' or scope.get('path') != '/api/papers/rerank'
                or scope.get('method') != 'POST'):
            return await self.app(scope, receive, send)

        async def reject(status, code, message):
            await JSONResponse({'error': {'code': code, 'message': message}}, status_code=status)(scope, receive, send)

        declared = dict(scope.get('headers', [])).get(b'content-length')
        if declared is not None:
            try:
                length = int(declared)
                if length < 0:
                    raise ValueError()
            except (TypeError, ValueError):
                return await reject(422, 'invalid_input', '请求长度无效，未调用本地评分。')
            if length > MAX_BODY_BYTES:
                return await reject(413, 'paper_rerank_input_limit', '本地重排请求超过4MiB，未调用本地评分。')

        content = bytearray()
        while True:
            event = await receive()
            if event['type'] == 'http.disconnect':
                return
            chunk = event.get('body', b'')
            if len(content) + len(chunk) > MAX_BODY_BYTES:
                return await reject(413, 'paper_rerank_input_limit', '本地重排请求超过4MiB，未调用本地评分。')
            content.extend(chunk)
            if not event.get('more_body', False):
                break

        delivered = False

        async def replay():
            nonlocal delivered
            if delivered:
                return await receive()
            delivered = True
            return {'type': 'http.request', 'body': bytes(content), 'more_body': False}

        return await self.app(scope, replay, send)
