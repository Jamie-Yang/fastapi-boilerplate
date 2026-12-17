import logging
import math
import re
from collections.abc import Mapping
from copy import copy
from dataclasses import dataclass
from itertools import islice
from types import TracebackType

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

_FIELD_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_-]{0,63}")
_MAX_FIELDS = 32
_MAX_TEXT = 512

type FieldValue = str | int | float | bool | None
# sys.exc_info() 在异常处理范围外返回三个 None。
type _ExcInfo = (
    tuple[type[BaseException], BaseException, TracebackType | None] | tuple[None, None, None]
)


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


def _safe_value(key: str, value: FieldValue) -> FieldValue:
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


def _mask_fields(fields: Mapping[str, FieldValue]) -> dict[str, FieldValue]:
    """过滤无效字段，限制数量并逐项脱敏。"""
    data: dict[str, FieldValue] = {}
    for key, value in islice(fields.items(), _MAX_FIELDS):
        if isinstance(key, str) and _FIELD_NAME.fullmatch(key) and key != "_omitted_fields":
            data[key] = _safe_value(key, value)
    if len(data) != len(fields):
        data["_omitted_fields"] = len(fields) - len(data)
    return data


@dataclass(frozen=True, slots=True)
class MaskedLog:
    """只保存脱敏后的消息、字段和堆栈，不持有异常对象或调用帧。"""

    message: str
    fields: dict[str, FieldValue]
    exception: str | None

    @classmethod
    def from_record(cls, record: logging.LogRecord) -> MaskedLog:
        """复用应用入口的结果，直接使用标准库的日志在格式化前补做脱敏。"""
        if isinstance(record.msg, cls):
            return record.msg
        fields = getattr(record, "event_fields", None)
        return mask_log(
            record.getMessage(),
            fields if isinstance(fields, Mapping) else {},
            record.exc_info or None,
        )

    def __str__(self) -> str:
        """应用格式化器未启用时，标准库仍能输出脱敏后的异常链。"""
        return f"{self.message}\n{self.exception}" if self.exception else self.message


def mask_log(
    message: str, fields: Mapping[str, FieldValue], exc_info: _ExcInfo | None = None
) -> MaskedLog:
    """在写入日志前分别处理消息、结构化字段和当前异常链。"""
    trace = None
    if exc_info and exc_info[0] is not None:
        trace = mask_sensitive(_TRACE_FORMATTER.formatException(exc_info))
    return MaskedLog(mask_sensitive(message), _mask_fields(fields), trace)
