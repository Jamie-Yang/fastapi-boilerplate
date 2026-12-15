from dataclasses import dataclass
from typing import cast

from redis.asyncio import Redis


@dataclass(frozen=True)
class RedisCache:
    """管理带环境前缀和默认过期时间的 Redis 文本缓存。"""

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
