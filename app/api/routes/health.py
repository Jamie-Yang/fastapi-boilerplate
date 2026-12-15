from fastapi import APIRouter

from app.schemas.common import ApiResponse

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> ApiResponse[dict[str, str]]:
    """检查服务能否响应 HTTP 请求，不访问外部依赖。"""
    return ApiResponse(data={"status": "ok"})
