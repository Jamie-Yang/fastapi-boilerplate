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

    # 缓存、分布式锁和业务命令共用连接池，保留默认的零重试，避免超时后重复写入。
    pool = BlockingConnectionPool.from_url(
        settings.url.get_secret_value(),
        decode_responses=True,
        max_connections=settings.max_connections,
        timeout=settings.pool_timeout_seconds,
        socket_connect_timeout=settings.connect_timeout_seconds,
        socket_timeout=settings.socket_timeout_seconds,
        health_check_interval=settings.health_check_interval_seconds,
    )
    async with Redis.from_pool(pool) as client:
        yield client
