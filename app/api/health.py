from fastapi import APIRouter

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> dict[str, str]:
    """检查服务能否响应 HTTP 请求，不访问外部依赖。"""
    return {"status": "ok"}
