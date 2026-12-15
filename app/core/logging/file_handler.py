import logging
import re
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from concurrent_log_handler import ConcurrentTimedRotatingFileHandler

from app.core.config import LogSettings
from app.core.logging.file_queue import console_alert


def _error_fields(error: BaseException | None) -> dict[str, str | int]:
    """文件告警只记录异常类型和系统错误码，不输出路径或原始日志。"""
    fields: dict[str, str | int] = {"error_type": type(error).__name__}
    if isinstance(error, OSError) and error.errno is not None:
        fields["errno"] = error.errno
    return fields


class AppLogFile(ConcurrentTimedRotatingFileHandler):
    """按 UTC 日期和大小轮转，同一目录的多个进程通过文件锁协调写入。"""

    def __init__(self, settings: LogSettings, console: logging.Handler) -> None:
        settings.dir.mkdir(parents=True, exist_ok=True)
        self.retention_days = settings.retention_days
        self._console = console
        self._write_error: dict[str, str | int] | None = None
        self._rollover_error: dict[str, str | int] | None = None
        self._archive: Path | None = None
        super().__init__(
            settings.dir / "app.log",
            when="midnight",
            utc=True,
            encoding="utf-8",
            maxBytes=settings.max_size,
            use_gzip=settings.compress,
            backupCount=settings.retention_days,
        )

    def emit(self, record: logging.LogRecord) -> None:
        """释放文件锁后分别报告写入和轮转故障，同一故障持续期间只报告一次。"""
        last_write, last_rollover = self._write_error, self._rollover_error
        self._write_error = None
        super().emit(record)
        if self._write_error is not None and self._write_error != last_write:
            console_alert(
                self._console, logging.ERROR, "log.file_write_failed", **self._write_error
            )
        if self._rollover_error is not None and self._rollover_error != last_rollover:
            console_alert(
                self._console, logging.ERROR, "log.file_rollover_failed", **self._rollover_error
            )

    def handleError(self, record: logging.LogRecord) -> None:
        """父类仅在写入失败时调用，轮转异常需要单独记录。"""
        self._write_error = _error_fields(sys.exception())

    def shouldRollover(self, record: logging.LogRecord) -> bool:
        """记录轮转检查异常。普通写入成功不代表上次轮转故障已经恢复。"""
        try:
            due = super().shouldRollover(record)
        except Exception as exc:
            self._rollover_error = {"stage": "check", **_error_fields(exc)}
            raise
        if self._rollover_error and self._rollover_error["stage"] == "check":
            self._rollover_error = None
        return due

    def rotate(self, source: str, dest: str) -> None:
        """记录父类实际选取的分卷名，避免自行推算日期和编号。"""
        super().rotate(source, dest)
        self._archive = Path(dest)

    def doRollover(self) -> None:
        """保留父类的轮转和写入恢复逻辑，同时检查压缩后是否遗留原文件。"""
        self._archive = None
        try:
            super().doRollover()
            # 压缩失败时依赖库会保留原文件并在内部处理异常。
            if self.clh.use_gzip and self._archive is not None and self._archive.exists():
                self._rollover_error = {"stage": "compress", "error_type": "ArchiveNotRemoved"}
            else:
                self._rollover_error = None
        except Exception as exc:
            self._rollover_error = {"stage": "rotate", **_error_fields(exc)}
            raise

    def getFilesToDelete(self) -> list[str]:
        """按日期清理归档，同一天的多个分卷共享保留期限。"""
        cutoff = datetime.now(UTC).date() - timedelta(days=self.retention_days)
        expired = []
        for path in Path(self.baseFilename).parent.glob("app.log.*"):
            match = re.fullmatch(r"app\.log\.(\d{4}-\d{2}-\d{2})(?:\.\d+)?(?:\.gz)?", path.name)
            if match and match[1] <= cutoff.isoformat() and path.is_file():
                expired.append(str(path))
        return expired
