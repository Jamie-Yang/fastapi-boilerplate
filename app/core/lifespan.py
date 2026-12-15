from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from typing import TypedDict

from fastapi import FastAPI
from httpx import AsyncClient
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.distributed_lock import DistributedLock
from app.core.http import create_http_client
from app.core.logging import configure_logging
from app.core.scheduler import TaskScheduler
from app.core.storage.cache import RedisCache
from app.core.storage.mysql import open_database
from app.core.storage.oss import ObjectStorage, open_oss
from app.core.storage.redis import open_redis


class Resources(TypedDict):
    """路由与定时任务共享客户端和会话工厂，每次执行独立创建数据库会话。"""

    http: AsyncClient
    session_factory: async_sessionmaker[AsyncSession] | None
    redis: Redis | None
    cache: RedisCache | None
    lock: DistributedLock | None
    object_storage: ObjectStorage | None


@asynccontextmanager
async def lifespan(
    settings: Settings,
    register_tasks: Callable[[TaskScheduler, Resources], None],
    app: FastAPI,
) -> AsyncGenerator[Resources]:
    """先初始化共享资源，再启动调度器，关闭时按相反顺序释放。"""
    async with (
        configure_logging(settings.log),
        create_http_client(settings.http) as http,
        open_database(settings.database) as factory,
        open_redis(settings.redis) as redis,
        open_oss(settings.oss) as object_storage,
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
        resources: Resources = {
            "http": http,
            "session_factory": factory,
            "redis": redis,
            "cache": cache,
            "lock": lock,
            "object_storage": object_storage,
        }
        scheduler = TaskScheduler(settings.scheduler)
        if settings.scheduler.mode != "off":
            register_tasks(scheduler, resources)
        async with scheduler.lifespan(lock):
            yield resources
