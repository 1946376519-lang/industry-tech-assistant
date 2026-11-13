import json
import mimetypes
from pathlib import Path
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from app.config import Settings, load_settings
from app.cnipa import search_patents
from app.deepseek import GenerationError, generate_card
from app.models import DemandInput, ModelRun
from app.paper_models import PaperSearchInput, SearchNeed, RetrievalError
from app.patent_models import PatentFulltextInput, PatentSearchInput
from app.patent_intelligence_models import PatentPlanInput, PatentRerankInput
from app.patent_intelligence import generate_patent_plan, rerank_patents
from app.patent_evidence import generate_patent_evidence
from app.patent_evidence_models import PatentEvidenceInput
from app.patent_comparison import generate_patent_comparison
from app.patent_comparison_models import PatentComparisonInput
from app.candidate_routes import generate_candidate_routes, RouteBodyLimitMiddleware
from app.candidate_routes_models import CandidateRoutesInput
from app.retrieval import retrieval_status, search_papers
from app.search_plans import generate_search_plan
from app.technical_analysis import TechnicalAnalysisRequest, analyze_technical_source
from app.technical_routes import TechnicalRoutesRequest, build_technical_routes
from app.runtime_model_protection import create_runtime_protection, RuntimeProtectionError
from app.patent_source_cache import OfficialPatentSnapshots
from app.paper_rerank import PaperRerankInput, PaperRerankBodyLimitMiddleware, rerank_paper_batch
from app.openalex_access import OpenAlexAccess

STATIC = Path(__file__).resolve().parent / "static"
mimetypes.add_type("text/javascript", ".mjs")


def create_app(
    settings: Settings | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    openalex_transport: httpx.AsyncBaseTransport | None = None,
    reranker_transport: httpx.AsyncBaseTransport | None = None,
    cnipa_transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    settings = settings if settings is not None else load_settings()
    runtime = create_runtime_protection(settings, transport=transport) if getattr(settings, 'runtime_protection_enabled', False) else None
    if runtime is not None:
        transport = runtime
    patent_sources = OfficialPatentSnapshots(transport=cnipa_transport)
    paper_source = OpenAlexAccess(transport=openalex_transport,
                                 api_key=getattr(settings, 'openalex_api_key', None))

    @asynccontextmanager
    async def lifespan(application):
        try:
            yield
        finally:
            try:
                await patent_sources.aclose()
            finally:
                if runtime is not None:
                    await runtime.close()

    app = FastAPI(title="企业技术需求助手", docs_url=None, redoc_url=None, lifespan=lifespan)
    app.state.patent_source_snapshots = patent_sources
    app.state.paper_source_access = paper_source
    app.add_middleware(RouteBodyLimitMiddleware)
    app.add_middleware(PaperRerankBodyLimitMiddleware)
    # Version the whole relative ES-module graph, including cached controllers.
    app.mount("/assets/20261025-paper-recovery", StaticFiles(directory=STATIC), name="release-assets")
    app.mount("/assets/20261025-uipro-live", StaticFiles(directory=STATIC), name="uipro-live-assets")
    app.mount("/assets/20261025-uipro", StaticFiles(directory=STATIC), name="uipro-initial-assets")
    app.mount("/assets/20261025-complete-demo", StaticFiles(directory=STATIC), name="complete-demo-assets")
    app.mount("/assets/20261025-team-trial", StaticFiles(directory=STATIC), name="team-trial-assets")
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/healthz")
    def health():
        return {"status": "ok"}

    @app.get("/api/config-status")
    def config_status():
        return {"configured": settings.configured, "model": settings.model}

    @app.get('/api/model-usage')
    async def model_usage():
        return {'enabled': False} if runtime is None else {'enabled': True, **await runtime.snapshot()}

    @app.get('/api/patent-source-status')
    async def patent_source_status():
        return patent_sources.diagnostics()

    @app.get('/api/paper-source-status')
    async def paper_source_status():
        return paper_source.snapshot()

    @app.exception_handler(RuntimeProtectionError)
    async def runtime_protection_error(request, error):
        return JSONResponse(status_code=error.status_code, content={'error': {'code': error.code, 'message': error.message}})

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, error):
        messages = {
            '/api/papers/search': '检索词须为1至200字符，匹配需求须为1至600字符，且不含额外字段。',
            '/api/papers/rerank': '技术主题须为1至600字符，每批1至30篇已有论文、编号唯一；标题最多2000字符、摘要最多30000字符，不含额外字段。未重新检索来源或调用生成模型。',
            '/api/search-plans': '技术问题须为1至2000字符；其余每类最多20条、每条1至500字符，合计不超过10000字符。',
            '/api/patents/search': '专利检索词须为1至100字符的普通关键词，字段限名称或摘要，页码为1至500；请勿输入检索表达式或额外字段。',
            '/api/patents/fulltext': '请提供有效的原检索词、字段、页码、候选位置与中国专利公开号。',
            '/api/patents/plan': '请提供1至2000字符的技术需求，不含额外字段。',
            '/api/patents/rerank': '匹配需求须为1至600字符，每批1至30件专利，公开号唯一；标题最多2000字符、摘要最多30000字符。',
            '/api/patents/evidence': '请提供有效的专利来源位置、正文校验值和1至600字符的匹配需求，不含额外字段。',
            '/api/patents/comparison': '请提供有效的专利来源位置、正文校验值、1至2000码点需求背景和1至8条已确认条件；每条条件1至300码点、编号唯一且不含额外字段。',
            '/api/patents/routes': '请核对当前证据矩阵、1至8条共同条件及本次纳入和排除材料，不含额外字段。未调用模型。',
            '/api/technical/analyze': '请确认论文或专利原文、取得范围、需求背景及1至8条完整条件；不含额外字段。未调用模型。',
            '/api/technical/routes': '请核对已采用材料、相同需求及完整条件后生成联合路线。未调用模型。',
        }
        return JSONResponse(status_code=422, content={"error": {
            "code": "invalid_input", "message": messages.get(request.url.path, "请输入非空需求描述，最多 6,000 字符。")}})

    @app.exception_handler(GenerationError)
    async def generation_error(request, error: GenerationError):
        return JSONResponse(status_code=error.status_code, content={"error": {
            "code": error.code, "message": error.message}})

    @app.post("/api/demand-cards", response_model=ModelRun)
    async def demand_cards(body: DemandInput):
        return await generate_card(body.text, settings, transport)

    @app.exception_handler(RetrievalError)
    async def retrieval_error(request, error: RetrievalError):
        detail = {'code': error.code, 'message': error.message}
        if error.diagnostics is not None:
            detail['diagnostics'] = error.diagnostics
        return JSONResponse(status_code=error.status_code, content={'error': detail})

    @app.get('/api/retrieval-status')
    async def status_retrieval():
        return await retrieval_status(settings, reranker_transport)

    @app.post('/api/search-plans')
    async def search_plan(body: SearchNeed):
        return await generate_search_plan(body, settings, transport)

    @app.post('/api/papers/rerank')
    async def papers_rerank(body: PaperRerankInput):
        return await rerank_paper_batch(body, settings, reranker_transport)

    @app.post('/api/papers/search')
    async def papers_search(body: PaperSearchInput, request: Request):
        if 'application/x-ndjson' in request.headers.get('accept', ''):
            from app.paper_workflow import search_events
            async def lines():
                async for event in search_events(body, settings, openalex_transport, reranker_transport,
                                               page_fetcher=paper_source.fetch_page):
                    yield json.dumps(event, ensure_ascii=False, allow_nan=False) + '\n'
            return StreamingResponse(lines(), media_type='application/x-ndjson',
                                     headers={'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no'})
        return await search_papers(body, settings, openalex_transport, reranker_transport,
                                   page_fetcher=paper_source.fetch_page)

    @app.post('/api/patents/search')
    async def patents_search(body: PatentSearchInput):
        return await search_patents(body, cnipa_transport)

    @app.post('/api/patents/fulltext')
    async def patents_fulltext(body: PatentFulltextInput):
        return await patent_sources.refresh(body)

    @app.post('/api/patents/plan')
    async def patents_plan(body: PatentPlanInput):
        return await generate_patent_plan(body, settings, transport)

    @app.post('/api/patents/rerank')
    async def patents_rerank(body: PatentRerankInput):
        return await rerank_patents(body, settings, reranker_transport)

    @app.post('/api/patents/evidence')
    async def patents_evidence(body: PatentEvidenceInput):
        return await generate_patent_evidence(body, settings, transport, cnipa_transport,
                                             source_resolver=patent_sources.resolve)

    @app.post('/api/patents/comparison')
    async def patents_comparison(body: PatentComparisonInput):
        return await generate_patent_comparison(body, settings, transport, cnipa_transport,
                                               source_resolver=patent_sources.resolve)

    @app.post('/api/patents/routes')
    async def candidate_routes(body: CandidateRoutesInput):
        return await generate_candidate_routes(body, settings, transport)

    @app.post('/api/technical/analyze')
    async def technical_analysis(body: TechnicalAnalysisRequest):
        return await analyze_technical_source(body, settings, transport)

    @app.post('/api/technical/routes')
    async def technical_routes(body: TechnicalRoutesRequest):
        return await build_technical_routes(body, settings, transport)

    return app
