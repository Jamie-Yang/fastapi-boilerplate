from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass

from httpx import AsyncClient
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.distributed_lock import DistributedLock
from app.core.http import create_http_client
from app.core.storage.cache import RedisCache
from app.core.storage.mysql import open_mysql
from app.core.storage.oss import ObjectStorage, open_oss
from app.core.storage.redis import open_redis


@dataclass(frozen=True, slots=True)
class Resources:
    """请求和定时任务共享客户端与会话工厂，各自创建数据库会话。"""

    http: AsyncClient
    session_factory: async_sessionmaker[AsyncSession] | None
    redis: Redis | None
    cache: RedisCache | None
    lock: DistributedLock | None
    object_storage: ObjectStorage | None


@asynccontextmanager
async def open_resources(settings: Settings) -> AsyncGenerator[Resources]:
    """按配置初始化共享资源，退出时按相反顺序释放。"""
    async with (
        create_http_client(settings.http) as http,
        open_mysql(settings.mysql) as session_factory,
        open_redis(settings.redis) as redis,
        open_oss(settings.oss) as object_storage,
    ):
        cache = None
        lock = None
        if redis is not None:
            cache = RedisCache(
                client=redis,
                prefix=settings.redis.key_prefix,
                default_ttl_seconds=settings.redis.default_ttl_seconds,
            )
            lock = DistributedLock(client=redis, prefix=settings.redis.key_prefix)

        yield Resources(
            http=http,
            session_factory=session_factory,
            redis=redis,
            cache=cache,
            lock=lock,
            object_storage=object_storage,
        )
