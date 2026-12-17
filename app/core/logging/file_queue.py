import logging
from contextlib import closing
from queue import Full, Queue, ShutDown
from threading import Thread
from time import monotonic

from app.core.logging.alerts import console_alert

_DRAIN_TIMEOUT_SECONDS = 5
_DROP_REPORT_INTERVAL_SECONDS = 60


class FileQueueHandler(logging.Handler):
    """队列只保存已脱敏的最终文本，避免保留原始记录的附加属性。"""

    def __init__(self, console: logging.Handler) -> None:
        super().__init__()
        self.buffer = Queue[str](maxsize=1024)
        self.console = console
        self._dropped = 0
        self._next_report_at: float | None = None

    def emit(self, record: logging.LogRecord) -> None:
        """复用控制台的格式化结果，入队时不等待空位。"""
        try:
            self.buffer.put_nowait(self.format(record))
        except Full:
            # 即使文件线程卡在写入中，入队端仍能及时报告丢弃。
            self._dropped += 1
            now = monotonic()
            if self._next_report_at is None or now >= self._next_report_at:
                self._next_report_at = now + _DROP_REPORT_INTERVAL_SECONDS
                self._report_dropped()
        except ShutDown:
            # 卸载处理器前已经开始的日志调用，可能在关闭队列后才完成格式化。
            return
        except Exception as exc:  # noqa: BLE001 - 日志故障不能中断业务或输出原始记录。
            console_alert(
                self.console,
                logging.ERROR,
                "log.file_enqueue_failed",
                error_type=type(exc).__name__,
            )

    def _report_dropped(self) -> None:
        """持有处理器锁时汇总本轮新增的丢弃数，告警只发往控制台。"""
        count, self._dropped = self._dropped, 0
        if count:
            console_alert(self.console, logging.WARNING, "log.dropped", count=count)

    def flush_dropped(self, *, stopping: bool = False) -> None:
        """排空或停机时补报余数，让下一次积压的首次丢弃立即可见。"""
        self.acquire()
        try:
            # 等待处理器锁期间可能有新日志入队，重置计数前再次确认。
            if self._next_report_at is not None and (stopping or self.buffer.empty()):
                self._next_report_at = None
                self._report_dropped()
        finally:
            self.release()

    def shutdown(self, *, immediate: bool = False) -> None:
        """停止接收文件副本后，即使写入线程卡住也能汇总已丢弃的数量。"""
        self.buffer.shutdown(immediate=immediate)
        self.flush_dropped(stopping=True)


class FileQueueListener(Thread):
    """文件处理器归消费线程所有，停机等待超时也不会从另一线程关闭它。"""

    def __init__(self, source: FileQueueHandler, file: logging.Handler) -> None:
        super().__init__(name="app-log-writer", daemon=True)
        self.source = source
        self.file = file

    def run(self) -> None:
        """写入线程异常退出时只报告异常类型，避免泄露日志内容或文件路径。"""
        try:
            with closing(self.file):
                self._consume()
        except Exception as exc:  # noqa: BLE001 - 在线程出口统一处理未预期异常。
            console_alert(
                self.source.console,
                logging.ERROR,
                "log.file_writer_failed",
                error_type=type(exc).__name__,
            )

    def _consume(self) -> None:
        """队列关闭后继续消费已有记录，直到 get() 报告队列排空。"""
        queue = self.source.buffer
        try:
            while True:
                try:
                    line = queue.get()
                except ShutDown:
                    return
                try:
                    # 文件处理器需要 LogRecord。时间、级别和调用位置已包含在文本中。
                    self.file.handle(
                        logging.LogRecord("app", logging.NOTSET, "", 0, line, (), None)
                    )
                finally:
                    queue.task_done()
                if queue.empty():
                    self.source.flush_dropped()
        finally:
            # 消费线程异常退出时也停止入队，防止继续积压无人处理的日志。
            self.source.shutdown(immediate=True)

    def stop(self) -> None:
        """停止入队并限时等待，超时后由后台线程继续处理剩余记录。"""
        self.source.shutdown()
        self.join(timeout=_DRAIN_TIMEOUT_SECONDS)
        if self.is_alive():
            console_alert(
                self.source.console,
                logging.WARNING,
                "log.file_drain_timeout",
                timeout_seconds=_DRAIN_TIMEOUT_SECONDS,
                queued=self.source.buffer.qsize(),
            )
