from fastapi import FastAPI

from app.api.health import router as health_router
from app.config import load_settings
from app.errors import register_exception_handlers
from app.logging import RequestLogMiddleware, configure_logging


def create_app() -> FastAPI:
    """创建应用实例并注册路由。"""
    settings = load_settings()
    configure_logging(settings.log_level)
    app = FastAPI(
        title=settings.title,
        openapi_url="/openapi.json" if settings.docs_enabled else None,
    )
    app.add_middleware(RequestLogMiddleware)
    register_exception_handlers(app)
    app.include_router(health_router)
    return app
