import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import AsyncExitStack, asynccontextmanager

from app.core.config import LogSettings
from app.core.context import get_request_id
from app.core.logging.file_handler import AppLogFile
from app.core.logging.file_queue import FileQueueHandler, FileQueueListener
from app.core.logging.formatter import AppFormatter


def add_request_id(record: logging.LogRecord) -> bool:
    """为 app 下的业务日志补充当前异步请求的 ID。"""
    record.request_id = get_request_id() or "-"
    return True


@asynccontextmanager
async def configure_logging(settings: LogSettings) -> AsyncGenerator[None]:
    """在请求线程完成脱敏和格式化，文件写入、轮转与清理交给后台线程。"""
    app_logger = logging.getLogger("app")
    formatter = AppFormatter(settings.format, reuse_output=settings.file_enabled)
    async with AsyncExitStack() as stack:
        console = logging.StreamHandler()
        queue_handler = FileQueueHandler() if settings.file_enabled else None
        handlers = (console, queue_handler) if queue_handler is not None else (console,)

        # 文件处理器初始化时可能触发轮转告警，提前配置好控制台输出。
        for handler in handlers:
            stack.callback(handler.close)
            handler.addFilter(add_request_id)
            handler.setFormatter(formatter)

        if queue_handler is not None:
            file_handler = await asyncio.to_thread(AppLogFile, settings, console)
            listener = FileQueueListener(queue_handler, file_handler, console)
            try:
                listener.start()
            except RuntimeError:
                file_handler.close()
                raise
            # 逆序清理：先卸载日志入口，再通知消费线程排空队列并关闭文件。
            stack.push_async_callback(asyncio.to_thread, listener.stop)

        stack.callback(app_logger.setLevel, app_logger.level)
        stack.callback(setattr, app_logger, "propagate", app_logger.propagate)
        app_logger.setLevel(settings.level)
        app_logger.propagate = False
        for handler in handlers:
            app_logger.addHandler(handler)
            stack.callback(app_logger.removeHandler, handler)
        yield
