import json
import logging
import re
from datetime import UTC, datetime

# 匹配常见的键值对、请求头及连接字符串中的凭据。
_HEADER = re.compile(r"""(?i)(\b(?:authorization|cookie|set-cookie)["']?\s*[:=]\s*)[^\r\n]+""")
_SECRET = re.compile(
    r"""(?ix)(\b(?:password|passwd|secret|(?:access[_-]?|refresh[_-]?)?token|api[_-]?key)"""
    r"""["']?\s*[:=]\s*)(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[^\s,;&}]+)"""
)
_CREDENTIALS = re.compile(r"(://[^/\s:@]*:)[^/\s@]+@")
_PHONE = re.compile(r"(?<!\d)(1[3-9]\d)\d{4}(\d{4})(?!\d)")


def mask_sensitive(text: str) -> str:
    """在序列化前隐藏常见凭据和手机号，保留 JSON 的转义结构。"""
    text = _HEADER.sub(r"\1***", text)
    text = _CREDENTIALS.sub(r"\1***@", text)
    text = _SECRET.sub(r"\1***", text)
    return _PHONE.sub(r"\1****\2", text)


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
        if self.output_format == "json":
            return json.dumps(fields, ensure_ascii=False)
        return " ".join(f"{key}={value}" for key, value in fields.items())
