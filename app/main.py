from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.health import router as health_router
from app.cache import RedisCache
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
            cache = None
            if redis is not None:
                cache = RedisCache(
                    client=redis,
                    prefix=settings.redis_key_prefix,
                    default_ttl_seconds=settings.redis_default_ttl_seconds,
                )
            yield {"session_factory": factory, "redis": redis, "cache": cache}

    app = FastAPI(
        title=settings.title,
        lifespan=lifespan,
        openapi_url="/openapi.json" if settings.docs_enabled else None,
    )
    app.add_middleware(RequestLogMiddleware)
    register_exception_handlers(app)
    app.include_router(health_router)
    return app
