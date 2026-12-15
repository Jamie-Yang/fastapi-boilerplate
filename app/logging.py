import asyncio
import logging
import re
from collections.abc import AsyncGenerator
from contextlib import AsyncExitStack, asynccontextmanager
from contextvars import ContextVar
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from concurrent_log_handler import ConcurrentTimedRotatingFileHandler
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import LogSettings
from app.log_format import AppFormatter
from app.log_queue import FileQueueHandler, FileQueueListener

request_id = ContextVar("request_id", default="-")
logger = logging.getLogger(__name__)


def add_request_id(record: logging.LogRecord) -> bool:
    """为 app 下的业务日志补充当前异步请求的 ID。"""
    record.request_id = request_id.get()
    return True


class AppLogFile(ConcurrentTimedRotatingFileHandler):
    """按 UTC 日期和大小轮转，同一目录的多个进程通过文件锁协调写入。"""

    def __init__(self, settings: LogSettings) -> None:
        settings.dir.mkdir(parents=True, exist_ok=True)
        self.retention_days = settings.retention_days
        super().__init__(
            settings.dir / "app.log",
            when="midnight",
            utc=True,
            encoding="utf-8",
            maxBytes=settings.max_size,
            use_gzip=settings.compress,
            backupCount=settings.retention_days,
        )

    def getFilesToDelete(self) -> list[str]:
        """按日期清理归档，同一天的多个分卷共享保留期限。"""
        cutoff = datetime.now(UTC).date() - timedelta(days=self.retention_days)
        expired = []
        for path in Path(self.baseFilename).parent.glob("app.log.*"):
            match = re.fullmatch(r"app\.log\.(\d{4}-\d{2}-\d{2})(?:\.\d+)?(?:\.gz)?", path.name)
            if match and match[1] <= cutoff.isoformat() and path.is_file():
                expired.append(str(path))
        return expired


@asynccontextmanager
async def configure_logging(settings: LogSettings) -> AsyncGenerator[None]:
    """在请求线程完成脱敏和格式化，文件写入与压缩交给后台线程。"""
    app_logger = logging.getLogger("app")
    formatter = AppFormatter(settings.format)
    async with AsyncExitStack() as stack:
        console = logging.StreamHandler()
        stack.callback(console.close)
        handlers: list[logging.Handler] = [console]

        if settings.file_enabled:
            file_handler = await asyncio.to_thread(AppLogFile, settings)
            stack.callback(file_handler.close)
            queue_handler = FileQueueHandler()
            stack.callback(queue_handler.close)
            listener = FileQueueListener(queue_handler, file_handler, console)
            listener.start()
            # 逆序清理：移除处理器、排空队列，再关闭文件和控制台。
            stack.push_async_callback(asyncio.to_thread, listener.stop)
            handlers.append(queue_handler)

        stack.callback(app_logger.setLevel, app_logger.level)
        stack.callback(setattr, app_logger, "propagate", app_logger.propagate)
        app_logger.setLevel(settings.level)
        app_logger.propagate = False
        for handler in handlers:
            handler.addFilter(add_request_id)
            handler.setFormatter(formatter)
            app_logger.addHandler(handler)
            stack.callback(app_logger.removeHandler, handler)
        yield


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
