import logging
from logging.handlers import QueueHandler, QueueListener
from queue import Full, Queue

_logger = logging.getLogger(__name__)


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
        self._accepting = True

    def enqueue(self, record: logging.LogRecord) -> None:
        """Handler.handle 已持有处理器锁，入队时不等待空位。"""
        if not self._accepting:
            return
        try:
            self.buffer.put_nowait(record)
        except Full:
            self._dropped += 1

    def take_dropped(self) -> int:
        """与生产线程互斥，读取计数后开始下一轮统计。"""
        self.acquire()
        try:
            count = self._dropped
            self._dropped = 0
            return count
        finally:
            self.release()

    def drain(self) -> None:
        """等正在写入的生产线程退出后停止入队，释放锁再等待消费完成。"""
        self.acquire()
        try:
            self._accepting = False
        finally:
            self.release()
        self.buffer.join()


class FileQueueListener(QueueListener):
    """文件积压清空后直接向控制台汇总告警，避免告警再次进入队列。"""

    def __init__(
        self, source: FileQueueHandler, file: logging.Handler, console: logging.Handler
    ) -> None:
        super().__init__(source.buffer, file)
        self.source = source
        self.console = console

    def handle(self, record: logging.LogRecord) -> None:
        """消费完一轮积压后汇总，避免逐条告警。"""
        super().handle(record)
        if not self.source.buffer.empty():
            return

        count = self.source.take_dropped()
        if count:
            console_alert(self.console, logging.WARNING, f"log.dropped count={count}")

    def stop(self) -> None:
        """先排空队列，确保标准库可以立即插入停止信号。"""
        self.source.drain()
        super().stop()
