from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import text

from app.api.v1 import auth, chat, docs, eval
from app.core.config import get_settings
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging, log
from app.core.redis import close_redis, get_redis
from app.db.session import engine
from app.middleware import RateLimitMiddleware, RequestIdMiddleware


@asynccontextmanager
async def lifespan(_: FastAPI):
    configure_logging(get_settings().log_level)
    log.info("startup", provider=get_settings().llm_provider, chat_model=get_settings().chat_model)
    yield
    await close_redis()
    await engine.dispose()


def create_app() -> FastAPI:
    app = FastAPI(
        title="enterprise-rag",
        version="1.0.0",
        lifespan=lifespan,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
    )
    register_error_handlers(app)
    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(RequestIdMiddleware)
    for r in (auth.router, docs.router, chat.router, eval.router):
        app.include_router(r, prefix="/api/v1")

    @app.get("/healthz", include_in_schema=False)
    async def healthz():
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        await get_redis().ping()
        return {"status": "ok"}

    return app


app = create_app()
