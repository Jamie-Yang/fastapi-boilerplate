from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from redis.asyncio import BlockingConnectionPool, Redis

from app.core.config import RedisSettings


@asynccontextmanager
async def open_redis(settings: RedisSettings) -> AsyncGenerator[Redis | None]:
    """每个应用实例共享一个异步客户端，退出时由客户端关闭连接池。"""
    if settings.url is None:
        yield None
        return

    pool = BlockingConnectionPool.from_url(
        settings.url.get_secret_value(),
        decode_responses=True,
        max_connections=settings.max_connections,
        timeout=settings.pool_timeout_seconds,
        socket_connect_timeout=settings.connect_timeout_seconds,
        socket_timeout=settings.socket_timeout_seconds,
    )
    async with Redis.from_pool(pool) as client:
        yield client
