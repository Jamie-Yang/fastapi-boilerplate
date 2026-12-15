from collections.abc import Mapping
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.utils import is_body_allowed_for_status_code
from starlette.exceptions import HTTPException

from app.core.context import REQUEST_ID_HEADER
from app.core.errors import ConflictError, NotFoundError, ServiceError
from app.schemas.common import ApiResponse, FieldError, ValidationErrorResponse

# 只返回预定义的提示，校验器的原始错误消息可能包含用户输入。
_VALIDATION_MESSAGES = {
    "missing": "缺少必填参数",
    "json_invalid": "JSON 格式错误",
    "extra_forbidden": "包含未定义的字段",
    "int_parsing": "请输入整数",
    "float_parsing": "请输入数字",
    "bool_parsing": "请输入布尔值",
    "string_type": "请输入字符串",
    "string_too_short": "字符串过短",
    "string_too_long": "字符串过长",
    "list_type": "请输入数组",
}


def field_error(error: Mapping[str, object]) -> FieldError:
    """将校验位置转为字段路径，忽略 JSON 偏移量和用户提交的未知字段名。"""
    kind = str(error.get("type"))
    location = error.get("loc")
    parts = list(location) if isinstance(location, (tuple, list)) else []
    if kind in {"json_invalid", "extra_forbidden"}:
        parts = parts[:-1]
    return FieldError(
        field=".".join(map(str, parts)) or "request",
        message=_VALIDATION_MESSAGES.get(kind, "参数值无效"),
    )


def error_response(
    status: int, message: str, headers: Mapping[str, str] | None = None
) -> JSONResponse:
    """错误码与 HTTP 状态码一致，保留认证等响应头。"""
    body = ApiResponse[None](code=status, message=message, data=None)
    return JSONResponse(content=body.model_dump(), status_code=status, headers=headers)


def register_exception_handlers(app: FastAPI) -> None:
    """统一处理业务异常、HTTP 异常、请求校验失败和未预期的服务错误。"""

    @app.exception_handler(ServiceError)
    async def service_error(request: Request, exc: ServiceError) -> JSONResponse:
        """接口层按业务异常类型选择状态码，模块可继承对应异常。"""
        if isinstance(exc, NotFoundError):
            return error_response(HTTPStatus.NOT_FOUND, exc.message)
        if isinstance(exc, ConflictError):
            return error_response(HTTPStatus.CONFLICT, exc.message)
        return error_response(HTTPStatus.BAD_REQUEST, exc.message)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> Response:
        """保留原状态码和响应头，例如 405 响应通过 Allow 告知客户端可用的请求方法。"""
        if not is_body_allowed_for_status_code(exc.status_code):
            return Response(status_code=exc.status_code, headers=exc.headers)
        message = exc.detail if isinstance(exc.detail, str) else "请求失败"
        return error_response(exc.status_code, message, exc.headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        """返回全部字段错误，方便前端一次标出多个问题。"""
        body = ValidationErrorResponse(data=[field_error(error) for error in exc.errors()])
        return JSONResponse(status_code=422, content=body.model_dump())

    @app.exception_handler(Exception)
    async def server_error(request: Request, exc: Exception) -> JSONResponse:
        """对未预期的异常返回通用 500 提示，避免泄露内部错误详情。"""
        # 外层框架处理 500 时已退出请求上下文，从请求状态取回原 ID。
        request_id = getattr(request.state, "request_id", None)
        headers = {REQUEST_ID_HEADER: request_id} if request_id else None
        return error_response(500, "服务器内部错误", headers)
