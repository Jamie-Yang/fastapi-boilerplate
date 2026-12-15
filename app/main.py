import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.openapi.utils import validation_error_response_definition

from app.api.health import router as health_router
from app.cache import RedisCache
from app.config import load_settings
from app.database import open_database
from app.errors import register_exception_handlers
from app.log_format import mask_uvicorn_error
from app.logging import RequestLogMiddleware, configure_logging
from app.redis import open_redis
from app.responses import ValidationErrorResponse


class Application(FastAPI):
    """沿用 FastAPI 的路由参数判断和 OpenAPI 缓存。"""

    def openapi(self) -> dict[str, Any]:
        """只替换框架生成的默认校验模型，保留路由显式声明的响应。"""
        schema = super().openapi()
        models = schema.get("components", {}).get("schemas", {})
        if models.get("HTTPValidationError") == validation_error_response_definition:
            response = ValidationErrorResponse.model_json_schema(
                mode="serialization",
                ref_template="#/components/schemas/HTTPValidationError_{model}",
            )
            # 将 Pydantic 嵌套模型注册到 OpenAPI，避免与业务模型重名。
            for name, model in response.pop("$defs", {}).items():
                models[f"HTTPValidationError_{name}"] = model
            models["HTTPValidationError"] = response
        return schema


def create_app() -> FastAPI:
    """创建应用实例并注册路由。"""
    # Uvicorn 可能在 lifespan 退出后才记录启动或关闭异常。
    logging.getLogger("uvicorn.error").addFilter(mask_uvicorn_error)
    settings = load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[dict[str, object]]:
        """按配置初始化共享资源，通过请求状态提供给路由。"""
        async with (
            configure_logging(settings.log),
            open_database(settings.database_url) as factory,
            open_redis(settings.redis.url) as redis,
        ):
            cache = None
            if redis is not None:
                cache = RedisCache(
                    client=redis,
                    prefix=settings.redis.key_prefix,
                    default_ttl_seconds=settings.redis.default_ttl_seconds,
                )
            yield {"session_factory": factory, "redis": redis, "cache": cache}

    app = Application(
        title=settings.title,
        lifespan=lifespan,
        openapi_url="/openapi.json" if settings.api_docs_enabled else None,
    )
    app.add_middleware(RequestLogMiddleware)
    register_exception_handlers(app)
    app.include_router(health_router)
    return app
