import json
import logging
import os
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

from .masking import mask_fields, mask_sensitive

# 用项目相对路径区分不同模块的同名文件，不暴露部署目录。
_PROJECT_PREFIX = str(Path(__file__).parents[3]) + os.sep


class _FormattedLine(NamedTuple):
    """将脱敏后的文本和生成它的格式化器一起保存在当前日志记录中。"""

    formatter: logging.Formatter
    text: str


class AppFormatter(logging.Formatter):
    """控制台和文件共享字段及脱敏规则，每条 JSON 日志占一行。"""

    def __init__(self, output_format: str, *, reuse_output: bool = False) -> None:
        super().__init__()
        self.output_format = output_format
        self._reuse_output = reuse_output

    def format(self, record: logging.LogRecord) -> str:
        """控制台与文件队列处理同一条记录时，复用已脱敏的最终文本。"""
        if self._reuse_output:
            cached = getattr(record, "_app_line", None)
            if isinstance(cached, _FormattedLine) and cached.formatter is self:
                return cached.text

        fields = self._build_fields(record)
        if self.output_format == "json":
            line = json.dumps(fields, ensure_ascii=False)
        else:
            line = self._format_text(fields)

        if self._reuse_output:
            record._app_line = _FormattedLine(self, line)
        return line

    def _build_fields(self, record: logging.LogRecord) -> dict[str, object]:
        """组装并脱敏日志字段，保留请求耗时和状态码的数值类型。"""
        timestamp = datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds")
        message = mask_sensitive(super().format(record))
        source = record.pathname.removeprefix(_PROJECT_PREFIX)
        fields: dict[str, object] = {
            "time": timestamp,
            "level": record.levelname,
            "logger": record.name,
            "file": record.filename if os.path.isabs(source) else source,
            "function": record.funcName,
            "line": record.lineno,
            "request_id": mask_sensitive(getattr(record, "request_id", "-")),
            "message": message,
        }
        attributes = vars(record)
        for key in ("method", "route", "status", "duration_ms", "client_ip"):
            if key in attributes:
                value = attributes[key]
                fields[key] = mask_sensitive(value) if isinstance(value, str) else value
        raw_fields = getattr(record, "event_fields", None)
        if isinstance(raw_fields, Mapping) and raw_fields:
            fields["fields"] = mask_fields(raw_fields)
        return fields

    @staticmethod
    def _format_text(fields: Mapping[str, object]) -> str:
        """按 key=value 拼接文本，用 JSON 转义事件字段中的换行和引号。"""
        parts = []
        for key, value in fields.items():
            if key == "fields":
                value = json.dumps(value, ensure_ascii=False)
            parts.append(f"{key}={value}")
        return " ".join(parts)
