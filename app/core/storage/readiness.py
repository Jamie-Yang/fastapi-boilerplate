import asyncio
import logging
from collections.abc import Awaitable, Callable
from functools import partial

from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.logging import event

_PROBE_TIMEOUT_SECONDS = 2


async def _ping_mysql(factory: async_sessionmaker[AsyncSession]) -> bool:
    """从应用连接池借用连接，执行不依赖业务表的 SELECT 1。"""
    async with factory() as session:
        return await session.scalar(select(1)) == 1


async def _probe(name: str, ping: Callable[[], Awaitable[bool]]) -> bool:
    """限制单次探测的总耗时，日志只记录依赖名称和失败原因。"""
    try:
        async with asyncio.timeout(_PROBE_TIMEOUT_SECONDS):
            if await ping():
                return True
        reason = "unexpected_response"
    except (OSError, RedisError, SQLAlchemyError) as exc:
        # asyncio.timeout 抛出的 TimeoutError 也属于 OSError。
        reason = type(exc).__name__
    event("readiness.failed", level=logging.WARNING, dependency=name, reason=reason)
    return False


async def storage_ready(
    session_factory: async_sessionmaker[AsyncSession] | None, redis: Redis | None
) -> bool:
    """并发检查已配置的存储，未配置任何存储时默认就绪。"""
    probes: dict[str, Callable[[], Awaitable[bool]]] = {}
    if session_factory is not None:
        probes["mysql"] = partial(_ping_mysql, session_factory)
    if redis is not None:
        probes["redis"] = redis.ping

    async with asyncio.TaskGroup() as group:
        checks = [group.create_task(_probe(name, ping)) for name, ping in probes.items()]
    return all(check.result() for check in checks)
