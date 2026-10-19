import mimetypes
from pathlib import Path

import httpx
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import Settings, load_settings
from app.deepseek import GenerationError, generate_card
from app.models import DemandInput, ModelRun

STATIC = Path(__file__).resolve().parent / "static"
mimetypes.add_type("text/javascript", ".mjs")


def create_app(
    settings: Settings | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    settings = settings if settings is not None else load_settings()
    app = FastAPI(title="企业技术需求助手", docs_url=None, redoc_url=None)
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

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, error):
        return JSONResponse(status_code=422, content={"error": {
            "code": "invalid_input", "message": "请输入非空需求描述，最多 6,000 字符。"}})

    @app.exception_handler(GenerationError)
    async def generation_error(request, error: GenerationError):
        return JSONResponse(status_code=error.status_code, content={"error": {
            "code": error.code, "message": error.message}})

    @app.post("/api/demand-cards", response_model=ModelRun)
    async def demand_cards(body: DemandInput):
        return await generate_card(body.text, settings, transport)

    return app
