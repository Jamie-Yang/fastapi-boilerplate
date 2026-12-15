from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, Request
from redis.asyncio import BlockingConnectionPool, Redis

from app.config.settings import RedisSettings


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


async def get_redis(request: Request) -> Redis:
    """仅在路由声明 Redis 依赖时检查配置。"""
    client: Redis | None = request.state.redis
    if client is None:
        raise RuntimeError("使用 Redis 前请配置 APP_REDIS_URL")
    return client


# 路由通过参数注入共享客户端，连接由客户端按命令借用和归还。
RedisDep = Annotated[Redis, Depends(get_redis)]
