"""应用日志入口。消息可以是普通文本或事件名，业务字段通过关键字参数传入。"""

import logging
import sys
from functools import partial

from .masking import FieldValue, mask_log

__all__ = ["critical", "debug", "error", "exception", "info", "log", "warning"]

_logger = logging.getLogger("app")


def log(level: int, message: str, /, *, exc_info: bool = False, **fields: FieldValue) -> None:
    """按运行时确定的等级记录日志，exc_info 控制是否附带当前异常堆栈。"""
    if not _logger.isEnabledFor(level):
        return

    # 不向任何处理器传递原始异常，避免默认处理器重新展开未脱敏的堆栈。
    entry = mask_log(message, fields, sys.exc_info() if exc_info else None)
    _logger.log(level, entry, stacklevel=2)


# 预绑定等级，不增加 Python 调用栈层级，所有入口都定位到业务调用行。
debug = partial(log, logging.DEBUG)
info = partial(log, logging.INFO)
warning = partial(log, logging.WARNING)
error = partial(log, logging.ERROR)
critical = partial(log, logging.CRITICAL)
exception = partial(log, logging.ERROR, exc_info=True)
