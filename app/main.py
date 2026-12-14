from fastapi import FastAPI

from app.api.health import router as health_router
from app.config import load_settings


def create_app() -> FastAPI:
    """创建应用实例并注册路由。"""
    settings = load_settings()
    app = FastAPI(
        title=settings.title,
        openapi_url="/openapi.json" if settings.docs_enabled else None,
    )
    app.include_router(health_router)
    return app
