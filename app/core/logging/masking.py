import logging
import math
import re
from collections.abc import Mapping
from copy import copy
from itertools import islice

# 文本与结构化日志共用完整字段名。新增字段时使用小写，省略下划线和短横线。
_HEADER_FIELDS = frozenset({"authorization", "proxyauthorization", "cookie", "setcookie"})
_SENSITIVE_FIELDS = _HEADER_FIELDS.union(
    {"password", "passwd", "secret", "clientsecret", "apikey", "xapikey"},
    {"token", "accesstoken", "refreshtoken", "idtoken", "authtoken", "xauthtoken"},
    {"accesskeyid", "accesskeysecret", "securitytoken"},
    {"appmysqlurl", "appredisurl"},
    {"appossaccesskeyid", "appossaccesskeysecret", "apposssecuritytoken"},
    {"xosscredential", "xosssignature", "xosssecuritytoken"},
    {"phone", "phoneno", "phonenumber", "mobile", "mobileno", "mobilenumber"},
    {"realname", "fullname", "username", "contactname", "recipientname"},
    {"idcard", "idcardno", "idcardnumber", "identityno", "identitynumber"},
    {"bankcard", "bankcardno", "bankcardnumber", "cardno", "cardnumber"},
    {"creditcard", "creditcardno", "creditcardnumber"},
    {"debitcard", "debitcardno", "debitcardnumber"},
    {"姓名", "手机号", "手机号码", "身份证", "身份证号", "身份证号码", "银行卡号"},
)

_KEY = re.compile(r"""(?<![\w-])([\w-]{1,64})["']?[ \t]*[:=：][ \t]*""")
_HEADER_VALUE = re.compile(r"[^\r\n]+")
# 无引号的值允许包含空格（如姓名、分组卡号），到下一个字段或分隔符为止。
_VALUE = re.compile(
    r"""(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')"""
    r"|[^\r\n,;&}]+?(?=[\r\n,;&}]|[ \t][\w-]{1,64}[:=：]|\Z)"
)
_CREDENTIALS = re.compile(r"(://[^/\s:@]*:)[^/\s@]+@")
_ID_CARD = re.compile(r"(?<!\d)[1-9]\d{5}[ -]?(?:19|20)\d{6}[ -]?\d{3}[\dXx](?!\d)")
_PHONE = re.compile(r"(?<!\d)(?:\+?86[ ._-]?)?(1[3-9]\d)[ ._-]?\d{4}[ ._-]?(\d{4})(?!\d)")
_TRACE_FORMATTER = logging.Formatter()

_EVENT_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}")
_FIELD_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_-]{0,63}")
_MAX_FIELDS = 32
_MAX_TEXT = 512

type EventValue = str | int | float | bool | None


def _normalize_key(key: str) -> str:
    """让 accessToken、access_token 和 access-token 共用同一条规则。"""
    return key.lower().replace("_", "").replace("-", "")


def mask_sensitive(text: str) -> str:
    """处理连接串和常见号码，再按完整字段名遮盖文本中的敏感值。"""
    text = _CREDENTIALS.sub(r"\1***@", text)
    text = _ID_CARD.sub("***", text)
    text = _PHONE.sub(r"\1****\2", text)
    if not any(separator in text for separator in ("=", ":", "：")):
        return text

    # 只匹配键，避免 url=... 等普通字段吞掉其中的签名参数。
    parts: list[str] = []
    start = 0
    for match in _KEY.finditer(text):
        if match.start() < start:
            continue
        key = _normalize_key(match[1])
        if key not in _SENSITIVE_FIELDS:
            continue
        pattern = _HEADER_VALUE if key in _HEADER_FIELDS else _VALUE
        if value := pattern.match(text, match.end()):
            parts.extend((text[start : match.end()], "***"))
            start = value.end()
    parts.append(text[start:])
    return "".join(parts)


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
    if _normalize_key(key) in _SENSITIVE_FIELDS:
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


class _MaskedFields(dict[str, EventValue]):
    """标记已脱敏的字段，控制台与文件格式化时可以复用同一份结果。"""


def mask_fields(fields: Mapping[str, EventValue]) -> dict[str, EventValue]:
    """逐项处理结构化字段，直接通过 logging.extra 传入的字典也遵循相同规则。"""
    if isinstance(fields, _MaskedFields):
        return fields
    data = _MaskedFields()
    for key, value in islice(fields.items(), _MAX_FIELDS):
        if isinstance(key, str) and _FIELD_NAME.fullmatch(key) and key != "_omitted_fields":
            data[key] = _safe_value(key, value)
    if len(data) != len(fields):
        data["_omitted_fields"] = len(fields) - len(data)
    return data


def mask_event(name: str, fields: Mapping[str, EventValue]) -> tuple[str, dict[str, EventValue]]:
    """业务事件在进入日志系统前完成事件名校验和字段脱敏。"""
    if not _EVENT_NAME.fullmatch(name):
        name = "event.invalid_name"
    return name, mask_fields(fields)
