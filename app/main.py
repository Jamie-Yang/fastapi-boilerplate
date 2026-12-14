from fastapi import FastAPI

from app.api.health import router as health_router


def create_app() -> FastAPI:
    """创建应用实例并注册路由。"""
    app = FastAPI(title="FastAPI Boilerplate")
    app.include_router(health_router)
    return app
