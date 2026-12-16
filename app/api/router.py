from fastapi import APIRouter

from app.modules.health.router import router as health_router

# 在此汇总各模块的路由，应用入口统一添加服务前缀。
api_router = APIRouter()
api_router.include_router(health_router)
