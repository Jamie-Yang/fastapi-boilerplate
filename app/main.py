from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.health import router as health_router
from app.config import load_settings
from app.database import open_database
from app.errors import register_exception_handlers
from app.logging import RequestLogMiddleware, configure_logging
from app.redis import open_redis


def create_app() -> FastAPI:
    """创建应用实例并注册路由。"""
    settings = load_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[dict[str, object]]:
        """按配置初始化共享资源，通过请求状态提供给路由。"""
        async with (
            open_database(settings.database_url) as factory,
            open_redis(settings.redis_url) as redis,
        ):
            yield {"session_factory": factory, "redis": redis}

    app = FastAPI(
        title=settings.title,
        lifespan=lifespan,
        openapi_url="/openapi.json" if settings.docs_enabled else None,
    )
    app.add_middleware(RequestLogMiddleware)
    register_exception_handlers(app)
    app.include_router(health_router)
    return app
