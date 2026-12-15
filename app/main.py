import logging
from functools import partial

from fastapi import FastAPI

from app.api.exception_handlers import register_exception_handlers
from app.api.openapi import Application
from app.api.request_log_middleware import RequestLogMiddleware
from app.api.router import api_router
from app.core.config import load_settings
from app.core.lifespan import lifespan
from app.core.logging import mask_error_record
from app.tasks import register_tasks


def create_app() -> FastAPI:
    """创建应用实例并注册路由。"""
    # 框架有独立的日志出口，且 Uvicorn 可能在 lifespan 退出后才记录异常。
    for name in ("uvicorn.error", "apscheduler.executors.default"):
        logging.getLogger(name).addFilter(mask_error_record)
    settings = load_settings()
    prefix = settings.api_prefix

    # FastAPI 独立注册文档路由，需显式使用与服务接口相同的前缀。
    app = Application(
        title=settings.title,
        lifespan=partial(lifespan, settings, register_tasks),
        openapi_url=f"{prefix}/openapi.json" if settings.api_docs_enabled else None,
        docs_url=f"{prefix}/docs",
        redoc_url=f"{prefix}/redoc",
        swagger_ui_oauth2_redirect_url=f"{prefix}/docs/oauth2-redirect",
    )
    app.add_middleware(RequestLogMiddleware)
    register_exception_handlers(app)
    app.include_router(api_router, prefix=prefix)
    return app
