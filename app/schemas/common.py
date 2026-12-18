from pydantic import BaseModel


class ApiResponse[T](BaseModel):
    """统一接口响应。成功时 `code` 为 0，失败时与 HTTP 状态码一致。"""

    code: int = 0
    message: str = "ok"
    data: T


class FieldError(BaseModel):
    """参数路径以点分隔，数组下标从 0 开始，例如 `body.items.0.quantity`。"""

    field: str
    message: str


class ValidationErrorResponse(ApiResponse[list[FieldError]]):
    """请求参数校验失败时，`data` 包含字段路径和错误提示。"""

    code: int = 422
    message: str = "请求参数无效"
