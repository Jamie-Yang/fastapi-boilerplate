import re
from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar
from uuid import uuid4

REQUEST_ID_HEADER = "X-Request-ID"

_request_id = ContextVar[str | None]("request_id", default=None)


def get_request_id() -> str | None:
    """读取当前请求 ID，未绑定时返回 None。"""
    return _request_id.get()


@contextmanager
def request_context(candidate: str = "") -> Generator[str]:
    """沿用合法的上游 ID，否则生成新 ID。退出时恢复原有上下文。"""
    request_id = candidate if re.fullmatch(r"[A-Za-z0-9._-]{1,64}", candidate) else uuid4().hex
    with _request_id.set(request_id):
        try:
            yield request_id
        except Exception as exc:
            # Uvicorn 和 APScheduler 在上下文退出后记录堆栈，提前附上本次执行的 ID。
            exc.add_note(f"request_id={request_id}")
            raise
