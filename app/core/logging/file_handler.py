import logging
import os
import re
import sys
from datetime import UTC, date, datetime
from pathlib import Path

from concurrent_log_handler import ConcurrentTimedRotatingFileHandler

from app.core.config import LogSettings
from app.core.logging.alerts import console_alert

_LOG_FILE = "app.log"
_ARCHIVE = re.compile(re.escape(_LOG_FILE) + r"\.(\d{4}-\d{2}-\d{2})(?:\.\d+)?")

type _ErrorFields = dict[str, str | int]


def _archive_date(name: str) -> date | None:
    """从 app.log.YYYY-MM-DD 及其编号分卷的文件名中解析归档日期。"""
    match = _ARCHIVE.fullmatch(name)
    if not match:
        return None
    try:
        return date.fromisoformat(match[1])
    except ValueError:
        return None


def _error_fields(error: BaseException | None) -> _ErrorFields:
    """文件告警只记录异常类型和系统错误码，不输出路径或原始日志。"""
    fields: _ErrorFields = {"error_type": type(error).__name__}
    if isinstance(error, OSError) and error.errno is not None:
        fields["errno"] = error.errno
    return fields


class AppLogFile(ConcurrentTimedRotatingFileHandler):
    """按 UTC 日期和大小轮转，同一目录的多个进程通过文件锁协调写入。"""

    def __init__(self, settings: LogSettings, console: logging.Handler) -> None:
        settings.dir.mkdir(parents=True, exist_ok=True)
        self._retention_days = settings.retention_days
        self._console = console
        self._errors: dict[str, _ErrorFields] = {}
        self._reported_errors: dict[str, _ErrorFields] = {}
        super().__init__(
            settings.dir / _LOG_FILE,
            when="midnight",
            utc=True,
            encoding="utf-8",
            maxBytes=settings.max_size,
            # 禁用按数量删除，等父类写回下次轮转时间后再按日期清理。
            backupCount=0,
        )
        # 父类初始化时可能补做跨日轮转，此时文件锁已经释放。
        self._report_errors()

    def emit(self, record: logging.LogRecord) -> None:
        """每次写入独立判断结果，轮转相关故障由各自阶段确认恢复。"""
        self._errors.pop("write", None)
        super().emit(record)
        self._report_errors()

    def _report_errors(self) -> None:
        """释放文件锁后按阶段去重，故障恢复后再次发生时重新告警。"""
        if self._errors == self._reported_errors:
            return
        for stage, fields in self._errors.items():
            if self._reported_errors.get(stage) == fields:
                continue
            if stage == "write":
                console_alert(self._console, logging.ERROR, "log.file_write_failed", **fields)
            elif stage == "cleanup":
                console_alert(self._console, logging.ERROR, "log.file_cleanup_failed", **fields)
            else:
                console_alert(
                    self._console, logging.ERROR, "log.file_rollover_failed", stage=stage, **fields
                )
        self._reported_errors = self._errors.copy()

    def handleError(self, record: logging.LogRecord) -> None:
        """父类在加锁、写入或解锁失败时通过此入口报告异常。"""
        self._errors["write"] = _error_fields(sys.exception())

    def shouldRollover(self, record: logging.LogRecord) -> bool:
        """记录轮转检查异常。普通写入成功不代表上次轮转故障已经恢复。"""
        try:
            due = super().shouldRollover(record)
        except Exception as exc:
            self._errors["check"] = _error_fields(exc)
            raise
        self._errors.pop("check", None)
        return due

    def doRollover(self) -> None:
        """在同一把进程间文件锁内，先完成轮转，再清理过期归档。"""
        try:
            super().doRollover()
        except Exception as exc:
            self._errors["rotate"] = _error_fields(exc)
            raise
        self._errors.pop("rotate", None)

        self._errors.pop("cleanup", None)
        try:
            self._clean_archives()
        except OSError as exc:
            self._errors["cleanup"] = _error_fields(exc)

    def _clean_archives(self) -> None:
        """按 UTC 自然日清理，单个文件删除失败时继续处理其余分卷。"""
        today = datetime.now(UTC).date()
        with os.scandir(Path(self.baseFilename).parent) as entries:
            for entry in entries:
                day = _archive_date(entry.name)
                if day is None or (today - day).days < self._retention_days:
                    continue
                try:
                    if entry.is_file(follow_symlinks=False):
                        os.unlink(entry.path)
                except FileNotFoundError:
                    continue
                except OSError as exc:
                    self._errors.setdefault("cleanup", _error_fields(exc))
