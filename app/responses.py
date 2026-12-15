from pydantic import BaseModel


class ApiResponse[T](BaseModel):
    """统一 JSON 响应，T 描述当前接口的 data 类型。"""

    code: int = 0
    message: str = "ok"
    data: T


class FieldError(BaseModel):
    """字段路径包含参数来源和数组下标，例如 body.items.0.quantity。"""

    field: str
    message: str


class ValidationErrorResponse(ApiResponse[list[FieldError]]):
    """请求参数校验失败时的响应，供异常处理和 OpenAPI 共用。"""

    code: int = 422
    message: str = "请求参数无效"
