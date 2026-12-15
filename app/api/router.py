from fastapi import APIRouter

from app.api.routes.health import router as health_router

# 在此汇总公共路由和各业务模块公开的路由，应用入口只挂载一次。
api_router = APIRouter()
api_router.include_router(health_router)
