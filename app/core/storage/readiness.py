import asyncio
import logging
from collections.abc import Awaitable, Callable
from functools import partial

from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.logging import event

_PROBE_TIMEOUT_SECONDS = 2


async def _ping_mysql(factory: async_sessionmaker[AsyncSession]) -> bool:
    """从应用连接池借用连接，执行不依赖业务表的 SELECT 1。"""
    async with factory() as session:
        return await session.scalar(select(1)) == 1


async def _probe(ping: Callable[[], Awaitable[bool]]) -> bool:
    """连接池等待和命令执行共用一次探测的超时预算。"""
    async with asyncio.timeout(_PROBE_TIMEOUT_SECONDS):
        return await ping()


async def storage_ready(
    session_factory: async_sessionmaker[AsyncSession] | None, redis: Redis | None
) -> bool:
    """并发检查已配置的存储，未配置任何存储时默认就绪。"""
    probes: dict[str, Callable[[], Awaitable[bool]]] = {}
    if session_factory is not None:
        probes["mysql"] = partial(_ping_mysql, session_factory)
    if redis is not None:
        probes["redis"] = redis.ping

    # 单个驱动报错不取消其他探测。只记录异常类型，避免日志带出连接信息。
    results = await asyncio.gather(*map(_probe, probes.values()), return_exceptions=True)
    ready = True
    for name, result in zip(probes, results, strict=True):
        if isinstance(result, asyncio.CancelledError):
            raise result
        if result is True:
            continue
        ready = False
        reason = type(result).__name__ if isinstance(result, Exception) else "unexpected_response"
        event("readiness.failed", level=logging.WARNING, dependency=name, reason=reason)
    return ready
