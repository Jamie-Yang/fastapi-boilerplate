import logging
from functools import partial

from fastapi import FastAPI

from app.api.routes.health import router as health_router
from app.core.config import load_settings
from app.core.errors import register_exception_handlers
from app.core.lifespan import lifespan
from app.core.logging import RequestLogMiddleware, mask_uvicorn_error
from app.core.openapi import Application


def create_app() -> FastAPI:
    """创建应用实例并注册路由。"""
    # Uvicorn 可能在 lifespan 退出后才记录启动或关闭异常。
    logging.getLogger("uvicorn.error").addFilter(mask_uvicorn_error)
    settings = load_settings()

    app = Application(
        title=settings.title,
        lifespan=partial(lifespan, settings),
        openapi_url="/openapi.json" if settings.api_docs_enabled else None,
    )
    app.add_middleware(RequestLogMiddleware)
    register_exception_handlers(app)
    app.include_router(health_router)
    return app
