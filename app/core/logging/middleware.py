import logging
from ipaddress import ip_address
from time import perf_counter

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.context import request_context
from app.core.http import REQUEST_ID_HEADER

logger = logging.getLogger("app.logging")


def _client_ip(scope: Scope) -> str:
    """只记录 ASGI 提供的 IP，代理头由服务器按可信代理配置解析。"""
    client = scope.get("client")
    if not client:
        return "-"
    try:
        # 去掉 IPv6 地址可能携带的网卡标识。
        return str(ip_address(client[0].partition("%")[0]))
    except ValueError:
        return "-"


class RequestLogMiddleware:
    """为每次 HTTP 请求关联响应头、访问日志和异常堆栈。"""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = Headers(scope=scope).get(REQUEST_ID_HEADER, "")
        with request_context(incoming) as current_id:
            scope.setdefault("state", {})["request_id"] = current_id
            start = perf_counter()
            status = 500

            async def send_with_id(message: Message) -> None:
                """在响应开始时记录状态码并写入请求 ID，保留流式响应。"""
                nonlocal status
                if message["type"] == "http.response.start":
                    status = message["status"]
                    MutableHeaders(scope=message)[REQUEST_ID_HEADER] = current_id
                await send(message)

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
                        "client_ip": _client_ip(scope),
                        "method": scope["method"],
                        "route": route,
                        "status": status,
                        "duration_ms": round((perf_counter() - start) * 1000, 1),
                    },
                )
