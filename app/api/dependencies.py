"""公共路由依赖，按需注入数据库会话、缓存、分布式锁和共享客户端。"""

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
    """按请求创建会话，写入事务由业务代码显式提交。"""
    factory = get_resources(request).session_factory
    if factory is None:
        raise RuntimeError("使用 MySQL 前请配置 APP_MYSQL_URL")
    async with factory() as session:
        yield session


# 路由通过参数声明数据库依赖，同一请求默认复用同一个会话。
SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def get_redis(request: Request) -> Redis:
    """为声明 Redis 依赖的路由提供共享客户端。"""
    client = get_resources(request).redis
    if client is None:
        raise RuntimeError("使用 Redis 前请配置 APP_REDIS_URL")
    return client


# 路由通过参数注入共享客户端，连接由客户端按命令借用和归还。
RedisDep = Annotated[Redis, Depends(get_redis)]


async def get_cache(request: Request) -> RedisCache:
    """从应用生命周期中取得缓存实例。"""
    cache = get_resources(request).cache
    if cache is None:
        raise RuntimeError("使用缓存前请配置 APP_REDIS_URL")
    return cache


# 路由通过 CacheDep 注入带命名空间的缓存。
CacheDep = Annotated[RedisCache, Depends(get_cache)]


async def get_lock(request: Request) -> DistributedLock:
    """注入分布式锁服务，具体锁由业务代码按需获取。"""
    lock = get_resources(request).lock
    if lock is None:
        raise RuntimeError("使用分布式锁前请配置 APP_REDIS_URL")
    return lock


LockDep = Annotated[DistributedLock, Depends(get_lock)]


async def get_http_client(request: Request) -> AsyncClient:
    """借用应用共享的 HTTP 客户端，路由无需关闭或修改其全局配置。"""
    return get_resources(request).http


HttpClientDep = Annotated[AsyncClient, Depends(get_http_client)]


async def get_object_storage(request: Request) -> ObjectStorage:
    """为声明对象存储依赖的路由提供共享的 OSS 服务。"""
    storage = get_resources(request).object_storage
    if storage is None:
        raise RuntimeError("使用对象存储前请配置 APP_OSS_*")
    return storage


ObjectStorageDep = Annotated[ObjectStorage, Depends(get_object_storage)]
