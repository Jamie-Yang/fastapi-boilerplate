import json
import logging
from datetime import UTC, datetime

from .masking import mask_sensitive


class AppFormatter(logging.Formatter):
    """控制台和文件共享字段及脱敏规则，每条 JSON 日志占一行。"""

    def __init__(self, output_format: str) -> None:
        super().__init__()
        self.output_format = output_format

    def format(self, record: logging.LogRecord) -> str:
        """将请求耗时和状态码保留为可检索的数值字段。"""
        timestamp = datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds")
        message = mask_sensitive(super().format(record))
        fields: dict[str, object] = {
            "time": timestamp,
            "level": record.levelname,
            "logger": record.name,
            "request_id": mask_sensitive(getattr(record, "request_id", "-")),
            "message": message,
        }
        for key in ("method", "route", "status", "duration_ms"):
            if key in vars(record):
                value = vars(record)[key]
                fields[key] = mask_sensitive(value) if isinstance(value, str) else value
        event_fields = getattr(record, "event_fields", None)
        if event_fields:
            # 文本模式也使用 JSON 转义字段中的换行和引号。
            fields["fields"] = (
                event_fields
                if self.output_format == "json"
                else json.dumps(event_fields, ensure_ascii=False)
            )
        if self.output_format == "json":
            return json.dumps(fields, ensure_ascii=False)
        return " ".join(f"{key}={value}" for key, value in fields.items())
