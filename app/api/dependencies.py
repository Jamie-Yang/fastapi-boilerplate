"""公共路由依赖。共享客户端由应用统一关闭。"""

from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import Depends, Request
from httpx import AsyncClient
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.distributed_lock import DistributedLock
from app.core.resources import Resources
from app.core.storage.cache import RedisCache
from app.core.storage.oss import ObjectStorage


def get_resources(request: Request) -> Resources:
    """从请求状态读取 lifespan 提供的共享资源。"""
    return request.state.resources


async def get_session(request: Request) -> AsyncGenerator[AsyncSession]:
    """同一请求默认复用一个会话，写入事务由业务代码显式提交。"""
    factory = get_resources(request).session_factory
    if factory is None:
        raise RuntimeError("使用 MySQL 前请配置 APP_MYSQL_URL")
    async with factory() as session:
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def get_redis(request: Request) -> Redis:
    """直接操作 Redis 时需指定完整键名。"""
    client = get_resources(request).redis
    if client is None:
        raise RuntimeError("使用 Redis 前请配置 APP_REDIS_URL")
    return client


RedisDep = Annotated[Redis, Depends(get_redis)]


async def get_cache(request: Request) -> RedisCache:
    """缓存自动添加前缀，调用方只需提供相对键名。"""
    cache = get_resources(request).cache
    if cache is None:
        raise RuntimeError("使用缓存前请配置 APP_REDIS_URL")
    return cache


CacheDep = Annotated[RedisCache, Depends(get_cache)]


async def get_lock(request: Request) -> DistributedLock:
    """注入分布式锁服务，具体锁由业务代码按需获取。"""
    lock = get_resources(request).lock
    if lock is None:
        raise RuntimeError("使用分布式锁前请配置 APP_REDIS_URL")
    return lock


LockDep = Annotated[DistributedLock, Depends(get_lock)]


async def get_http_client(request: Request) -> AsyncClient:
    """各请求共用 HTTP 客户端，避免修改其默认配置。"""
    return get_resources(request).http


HttpClientDep = Annotated[AsyncClient, Depends(get_http_client)]


async def get_object_storage(request: Request) -> ObjectStorage:
    """提供应用共享的 OSS 服务。"""
    storage = get_resources(request).object_storage
    if storage is None:
        raise RuntimeError("使用对象存储前请配置 APP_OSS_*")
    return storage


ObjectStorageDep = Annotated[ObjectStorage, Depends(get_object_storage)]
