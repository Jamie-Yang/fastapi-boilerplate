from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.config import Settings
from app.core.distributed_lock import DistributedLock
from app.core.http import create_http_client
from app.core.logging import configure_logging
from app.core.storage.cache import RedisCache
from app.core.storage.mysql import open_database
from app.core.storage.redis import open_redis


@asynccontextmanager
async def lifespan(settings: Settings, app: FastAPI) -> AsyncGenerator[dict[str, object]]:
    """按配置初始化共享资源，通过请求状态提供给路由。"""
    async with (
        configure_logging(settings.log),
        create_http_client(settings.http) as http,
        open_database(settings.database) as factory,
        open_redis(settings.redis) as redis,
    ):
        cache = None
        lock = None
        if redis is not None:
            lock = DistributedLock(client=redis, prefix=settings.redis.key_prefix)
            cache = RedisCache(
                client=redis,
                prefix=settings.redis.key_prefix,
                default_ttl_seconds=settings.redis.default_ttl_seconds,
            )
        yield {
            "http": http,
            "session_factory": factory,
            "redis": redis,
            "cache": cache,
            "lock": lock,
        }
