class ServiceError(Exception):
    """可预期的业务失败。提示会直接返回客户端，不能包含底层异常或敏感数据。"""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class NotFoundError(ServiceError):
    """请求的业务资源不存在。"""


class ConflictError(ServiceError):
    """操作与资源当前状态冲突，例如创建时编码重复。"""
