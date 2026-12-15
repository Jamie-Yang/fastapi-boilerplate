import logging

_logger = logging.getLogger(__name__)


def console_alert(console: logging.Handler, level: int, message: str, **fields: str | int) -> None:
    """将文件告警直接交给控制台，避免再次入队，停机排空时仍可输出。"""
    path, line, function, _ = _logger.findCaller(stacklevel=2)
    record = logging.LogRecord(_logger.name, level, path, line, message, (), None, function)
    record.event_fields = fields
    console.handle(record)
