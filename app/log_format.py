import json
import logging
import re
from copy import copy
from datetime import UTC, datetime

# 匹配常见的键值对、请求头及连接字符串中的凭据。
_HEADER = re.compile(r"""(?i)(\b(?:authorization|cookie|set-cookie)["']?\s*[:=]\s*)[^\r\n]+""")
_SECRET = re.compile(
    r"""(?ix)(\b(?:password|passwd|secret|(?:access[_-]?|refresh[_-]?)?token|api[_-]?key)"""
    r"""["']?\s*[:=]\s*)(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[^\s,;&}]+)"""
)
_CREDENTIALS = re.compile(r"(://[^/\s:@]*:)[^/\s@]+@")
_PHONE = re.compile(r"(?<!\d)(1[3-9]\d)\d{4}(\d{4})(?!\d)")
_TRACE_FORMATTER = logging.Formatter()


def mask_sensitive(text: str) -> str:
    """在序列化前隐藏常见凭据和手机号，保留 JSON 的转义结构。"""
    text = _HEADER.sub(r"\1***", text)
    text = _CREDENTIALS.sub(r"\1***@", text)
    text = _SECRET.sub(r"\1***", text)
    return _PHONE.sub(r"\1****\2", text)


def mask_uvicorn_error(record: logging.LogRecord) -> logging.LogRecord:
    """先展开异常链和请求 ID，再脱敏，避免输出端重新拼接原始堆栈。"""
    if record.levelno < logging.WARNING and not record.exc_info:
        return record

    safe = copy(record)
    safe.message = mask_sensitive(_TRACE_FORMATTER.format(safe))
    safe.msg = safe.message
    safe.args = ()
    safe.exc_info = None
    safe.exc_text = None
    safe.stack_info = None
    # Uvicorn 的彩色输出会优先使用 color_message。
    vars(safe).pop("color_message", None)
    return safe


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
