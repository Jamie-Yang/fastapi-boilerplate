from fastapi import APIRouter, HTTPException, Request, Response

from app.api.dependencies import get_resources
from app.core.storage.readiness import storage_ready
from app.schemas.common import ApiResponse

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> ApiResponse[dict[str, str]]:
    """检查服务能否响应 HTTP 请求，不访问外部依赖。"""
    return ApiResponse(data={"status": "ok"})


@router.get(
    "/ready",
    responses={503: {"model": ApiResponse[None], "description": "服务暂未就绪"}},
)
async def ready(request: Request, response: Response) -> ApiResponse[dict[str, str]]:
    """检查已配置的 MySQL 和 Redis 是否可用，供部署平台判断能否接收流量。"""
    resources = get_resources(request)
    headers = {"Cache-Control": "no-store"}
    if not await storage_ready(resources.session_factory, resources.redis):
        raise HTTPException(status_code=503, detail="服务暂未就绪", headers=headers)
    response.headers.update(headers)
    return ApiResponse(data={"status": "ready"})
