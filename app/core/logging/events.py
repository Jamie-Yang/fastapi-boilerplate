import logging

from .masking import EventValue, mask_event

_logger = logging.getLogger("app.events")


def event(name: str, /, *, level: int = logging.INFO, **fields: EventValue) -> None:
    """使用固定事件名和简单字段记录业务事件，禁止传入原始凭据或请求体。"""
    if not _logger.isEnabledFor(level):
        return

    name, data = mask_event(name, fields)
    # 跳过 event() 这一层，让日志定位到实际调用处。
    _logger.log(level, name, extra={"event_fields": data}, stacklevel=2)
