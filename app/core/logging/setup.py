import asyncio
import logging
import re
from collections.abc import AsyncGenerator
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

from concurrent_log_handler import ConcurrentTimedRotatingFileHandler

from app.core.config import LogSettings
from app.core.context import get_request_id
from app.core.logging.file_queue import FileQueueHandler, FileQueueListener
from app.core.logging.formatter import AppFormatter


def add_request_id(record: logging.LogRecord) -> bool:
    """为 app 下的业务日志补充当前异步请求的 ID。"""
    record.request_id = get_request_id() or "-"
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
