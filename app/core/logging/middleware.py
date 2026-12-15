import logging
import re
from contextvars import ContextVar
from time import perf_counter
from uuid import uuid4

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

request_id = ContextVar("request_id", default="-")
logger = logging.getLogger("app.logging")


def add_request_id(record: logging.LogRecord) -> bool:
    """为 app 下的业务日志补充当前异步请求的 ID。"""
    record.request_id = request_id.get()
    return True


class RequestLogMiddleware:
    """为每次 HTTP 请求关联响应头、访问日志和异常堆栈。"""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = Headers(scope=scope).get("x-request-id", "")
        current_id = incoming if re.fullmatch(r"[A-Za-z0-9._-]{1,64}", incoming) else uuid4().hex
        scope.setdefault("state", {})["request_id"] = current_id
        start = perf_counter()
        status = 500

        async def send_with_id(message: Message) -> None:
            """在响应开始时记录状态码并写入请求 ID，保留流式响应。"""
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)["X-Request-ID"] = current_id
            await send(message)

        with request_id.set(current_id):
            try:
                await self.app(scope, receive, send_with_id)
            except Exception as exc:
                # Uvicorn 负责打印堆栈，附上请求 ID 方便关联访问日志。
                exc.add_note(f"request_id={current_id}")
                raise
            finally:
                route = getattr(scope.get("route"), "path", "unmatched")
                logger.log(
                    logging.ERROR if status >= 500 else logging.INFO,
                    "http.request",
                    extra={
                        "method": scope["method"],
                        "route": route,
                        "status": status,
                        "duration_ms": round((perf_counter() - start) * 1000, 1),
                    },
                )
