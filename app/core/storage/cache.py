from dataclasses import dataclass
from typing import Annotated, cast

from fastapi import Depends, Request
from redis.asyncio import Redis
from redis.asyncio.lock import Lock


@dataclass(frozen=True)
class RedisCache:
    """共享 Redis 客户端，分别管理文本缓存和分布式锁的键名。"""

    client: Redis
    prefix: str
    default_ttl_seconds: int

    def key(self, name: str) -> str:
        """生成完整缓存键，业务只需传入 user:123 等相对名称。"""
        return f"{self.prefix}:cache:{name}"

    async def get(self, name: str) -> str | None:
        """读取文本缓存，未命中时返回 None。"""
        # open_redis 已开启 decode_responses。
        return cast(str | None, await self.client.get(self.key(name)))

    async def set(self, name: str, value: str, *, ttl_seconds: int | None = None) -> None:
        """写入时同时设置过期时间，省略时使用环境配置。"""
        ttl = self.default_ttl_seconds if ttl_seconds is None else ttl_seconds
        if ttl <= 0:
            raise ValueError("缓存过期时间必须大于 0 秒")
        await self.client.set(self.key(name), value, ex=ttl)

    async def delete(self, name: str) -> bool:
        """返回是否删除了已有缓存。"""
        return bool(await self.client.delete(self.key(name)))

    def lock(self, name: str, *, lease_seconds: int, wait_seconds: int = 0) -> Lock:
        """创建独立的锁对象，默认只尝试一次。租约到期前可调用 reacquire() 续期。"""
        if lease_seconds <= 0 or wait_seconds < 0:
            raise ValueError("锁租约必须大于 0 秒，等待时间不能为负数")
        return self.client.lock(
            f"{self.prefix}:lock:{name}",
            timeout=lease_seconds,
            blocking=wait_seconds > 0,
            blocking_timeout=wait_seconds,
        )


async def get_cache(request: Request) -> RedisCache:
    """从应用生命周期中取得缓存实例。"""
    cache: RedisCache | None = request.state.cache
    if cache is None:
        raise RuntimeError("使用缓存前请配置 APP_REDIS_URL")
    return cache


# 路由通过 CacheDep 注入带命名空间的缓存。
CacheDep = Annotated[RedisCache, Depends(get_cache)]
