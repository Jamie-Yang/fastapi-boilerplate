import logging
import math
import re
from collections.abc import Mapping
from copy import copy
from itertools import islice

# 文本按键值对匹配，结构化字段直接检查键名，两者共用凭据名称。
_HEADER_KEYS = r"authorization|cookie|set-cookie"
_SECRET_KEYS = (
    r"password|passwd|secret|(?:access[_-]?|refresh[_-]?)?token|api[_-]?key"
    r"|(?:app_oss_)?(?:access[_-]?key[_-]?(?:id|secret)|security[_-]?token)"
    r"|x-oss-(?:credential|signature|security-token)"
)
_HEADER = re.compile(rf"""(?i)(\b(?:{_HEADER_KEYS})["']?\s*[:=]\s*)[^\r\n]+""")
_SECRET = re.compile(
    rf"""(?ix)(\b(?:{_SECRET_KEYS})"""
    r"""["']?\s*[:=]\s*)(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[^\s,;&}]+)"""
)
_CREDENTIALS = re.compile(r"(://[^/\s:@]*:)[^/\s@]+@")
_PHONE = re.compile(r"(?<!\d)(1[3-9]\d)\d{4}(\d{4})(?!\d)")
_TRACE_FORMATTER = logging.Formatter()


_EVENT_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}")
_FIELD_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")
_SENSITIVE = re.compile(rf"{_HEADER_KEYS}|{_SECRET_KEYS}|phone", re.IGNORECASE)
_MAX_FIELDS = 32
_MAX_TEXT = 512

type EventValue = str | int | float | bool | None


def mask_sensitive(text: str) -> str:
    """在序列化前隐藏常见凭据和手机号，保留 JSON 的转义结构。"""
    text = _HEADER.sub(r"\1***", text)
    text = _CREDENTIALS.sub(r"\1***@", text)
    text = _SECRET.sub(r"\1***", text)
    return _PHONE.sub(r"\1****\2", text)


def mask_error_record(record: logging.LogRecord) -> logging.LogRecord:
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


def _safe_value(key: str, value: EventValue) -> EventValue:
    """只记录有界标量，避免将请求体、复杂对象或非有限数写入日志。"""
    if _SENSITIVE.search(key):
        return "***"
    if isinstance(value, str):
        return mask_sensitive(value) if len(value) <= _MAX_TEXT else "[omitted]"
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int) and value.bit_length() <= 64:
        return value
    if isinstance(value, float) and math.isfinite(value):
        return value
    return "[omitted]"


def mask_event(name: str, fields: Mapping[str, EventValue]) -> tuple[str, dict[str, EventValue]]:
    """在写入日志前校验事件名，限制字段数量并脱敏。"""
    if not _EVENT_NAME.fullmatch(name):
        name = "event.invalid_name"

    # 单独存放业务字段，避免覆盖日志级别、请求 ID 等公共字段。
    data = {
        key: _safe_value(key, value)
        for key, value in islice(fields.items(), _MAX_FIELDS)
        if _FIELD_NAME.fullmatch(key) and key != "_omitted_fields"
    }
    if len(data) != len(fields):
        data["_omitted_fields"] = len(fields) - len(data)
    return name, data
