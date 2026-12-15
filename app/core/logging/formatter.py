import json
import logging
import os
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

from .masking import mask_fields, mask_sensitive

# 用项目相对路径区分不同模块的同名文件，不暴露部署目录。
_PROJECT_PREFIX = str(Path(__file__).parents[3]) + os.sep


class AppFormatter(logging.Formatter):
    """控制台和文件共享字段及脱敏规则，每条 JSON 日志占一行。"""

    def __init__(self, output_format: str) -> None:
        super().__init__()
        self.output_format = output_format

    def format(self, record: logging.LogRecord) -> str:
        """将请求耗时和状态码保留为可检索的数值字段。"""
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
        for key in ("method", "route", "status", "duration_ms", "client_ip"):
            if key in vars(record):
                value = vars(record)[key]
                fields[key] = mask_sensitive(value) if isinstance(value, str) else value
        raw_fields = getattr(record, "event_fields", None)
        if isinstance(raw_fields, Mapping) and raw_fields:
            event_fields = mask_fields(raw_fields)
            # 文本模式也使用 JSON 转义字段中的换行和引号。
            fields["fields"] = (
                event_fields
                if self.output_format == "json"
                else json.dumps(event_fields, ensure_ascii=False)
            )
        if self.output_format == "json":
            return json.dumps(fields, ensure_ascii=False)
        return " ".join(f"{key}={value}" for key, value in fields.items())
