from collections.abc import Mapping

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.utils import is_body_allowed_for_status_code
from starlette.exceptions import HTTPException

from app.responses import ApiResponse


def error_response(
    status: int, message: str, headers: Mapping[str, str] | None = None
) -> JSONResponse:
    """错误码与 HTTP 状态码一致，保留认证等响应头。"""
    body = ApiResponse[None](code=status, message=message, data=None)
    return JSONResponse(content=body.model_dump(), status_code=status, headers=headers)


def register_exception_handlers(app: FastAPI) -> None:
    """统一处理框架异常、请求校验失败和未预期的服务错误。"""

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> Response:
        """保留原状态码和响应头，例如 405 响应通过 Allow 告知客户端可用的请求方法。"""
        if not is_body_allowed_for_status_code(exc.status_code):
            return Response(status_code=exc.status_code, headers=exc.headers)
        message = exc.detail if isinstance(exc.detail, str) else "请求失败"
        return error_response(exc.status_code, message, exc.headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        """参数校验失败时返回 422，避免回显密码等敏感输入。"""
        return error_response(422, "请求参数无效")

    @app.exception_handler(Exception)
    async def server_error(request: Request, exc: Exception) -> JSONResponse:
        """对未预期的异常返回通用 500 提示，避免泄露内部错误详情。"""
        # 未捕获异常由外层框架生成响应，无法经过请求日志中间件。
        request_id = getattr(request.state, "request_id", None)
        headers = {"X-Request-ID": request_id} if request_id else None
        return error_response(500, "服务器内部错误", headers)
