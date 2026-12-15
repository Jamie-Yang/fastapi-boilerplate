import logging
from logging.handlers import QueueHandler
from queue import Full, Queue, ShutDown
from threading import Thread

_logger = logging.getLogger(__name__)
_DRAIN_TIMEOUT_SECONDS = 5


def console_alert(console: logging.Handler, level: int, message: str, **fields: str | int) -> None:
    """直接交给控制台格式化，避免文件告警再次入队，停机排空时仍可输出。"""
    path, line, function, _ = _logger.findCaller(stacklevel=2)
    record = logging.LogRecord(__name__, level, path, line, message, (), None, function)
    record.event_fields = fields
    console.handle(record)


class FileQueueHandler(QueueHandler):
    """只缓存文件副本，队列满时跳过新记录并累计丢弃数量。"""

    def __init__(self) -> None:
        self.buffer = Queue[logging.LogRecord](maxsize=1024)
        super().__init__(self.buffer)
        self._dropped = 0

    def enqueue(self, record: logging.LogRecord) -> None:
        """Handler.handle 已持有处理器锁，入队时不等待空位。"""
        try:
            self.buffer.put_nowait(record)
        except Full:
            self._dropped += 1
        except ShutDown:
            # 卸载处理器前已经开始的日志调用，可能在关闭队列后才完成格式化。
            return

    def take_dropped(self) -> int:
        """与生产线程互斥，读取计数后开始下一轮统计。"""
        self.acquire()
        try:
            count = self._dropped
            self._dropped = 0
            return count
        finally:
            self.release()


class FileQueueListener(Thread):
    """文件处理器归消费线程所有，停机等待超时也不会从另一线程关闭它。"""

    def __init__(
        self, source: FileQueueHandler, file: logging.Handler, console: logging.Handler
    ) -> None:
        super().__init__(name="app-log-writer", daemon=True)
        self.source = source
        self.file = file
        self.console = console

    def run(self) -> None:
        """队列关闭后继续消费已有记录，直到 get() 报告队列排空。"""
        queue = self.source.buffer
        try:
            while True:
                record = queue.get()
                try:
                    self.file.handle(record)
                finally:
                    queue.task_done()
                if queue.empty() and (count := self.source.take_dropped()):
                    console_alert(self.console, logging.WARNING, "log.dropped", count=count)
        except ShutDown:
            pass
        finally:
            # 消费线程异常退出时也停止入队，防止继续积压无人处理的日志。
            queue.shutdown(immediate=True)
            self.file.close()

    def stop(self) -> None:
        """停止入队并限时等待，超时后由后台线程继续处理剩余记录。"""
        self.source.buffer.shutdown()
        self.join(timeout=_DRAIN_TIMEOUT_SECONDS)
        if self.is_alive():
            console_alert(
                self.console,
                logging.WARNING,
                "log.file_drain_timeout",
                timeout_seconds=_DRAIN_TIMEOUT_SECONDS,
                queued=self.source.buffer.qsize(),
            )
