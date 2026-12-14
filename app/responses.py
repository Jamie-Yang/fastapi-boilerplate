from pydantic import BaseModel


class ApiResponse[T](BaseModel):
    """统一 JSON 响应，T 描述当前接口的 data 类型。"""

    code: int = 0
    message: str = "ok"
    data: T
