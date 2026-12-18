import asyncio
from collections.abc import AsyncGenerator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass

from redis.asyncio import Redis
from redis.asyncio.lock import Lock
from redis.exceptions import LockError, RedisError


class LockBusyError(LockError):
    """等待时间内未获得锁，调用方可据此跳过本次任务。"""


class LockRenewalError(LockError):
    """续期失败，无法继续确认锁的所有权。"""


@dataclass(frozen=True)
class DistributedLock:
    """复用 Redis 客户端，每次获取锁都创建独立的持有者令牌。"""

    client: Redis
    prefix: str

    def acquire(
        self,
        name: str,
        *,
        lease_seconds: int = 30,
        wait_seconds: int = 0,
        auto_renew: bool = True,
    ) -> AbstractAsyncContextManager[None]:
        """默认不等待锁，获取成功后自动续期。未取得锁时抛出 LockBusyError。

        续期失败时会请求取消持锁任务，并在退出上下文时抛出 LockRenewalError。
        """
        if lease_seconds <= 0 or wait_seconds < 0:
            raise ValueError("锁租约必须大于 0 秒，等待时间不能为负数")
        lock = self.client.lock(
            f"{self.prefix}:lock:{name}",
            timeout=lease_seconds,
            blocking=wait_seconds > 0,
            blocking_timeout=wait_seconds,
        )
        return _hold_renewing(lock, lease_seconds) if auto_renew else _hold(lock)


async def _renew(lock: Lock, lease_seconds: int) -> None:
    """每隔三分之一租期续约，限制单次等待时间，给任务取消留出余量。"""
    interval = lease_seconds / 3
    while True:
        await asyncio.sleep(interval)
        try:
            async with asyncio.timeout(interval):
                await lock.reacquire()
        except (RedisError, TimeoutError) as exc:
            raise LockRenewalError("分布式锁续期失败", lock_name=str(lock.name)) from exc


@asynccontextmanager
async def _hold(lock: Lock) -> AsyncGenerator[None]:
    """取得锁后才允许进入业务代码，退出时按持有者令牌释放。"""
    if not await lock.acquire():
        raise LockBusyError("未能获取分布式锁", lock_name=str(lock.name))

    try:
        yield
    except BaseException as exc:
        # 解锁失败不能掩盖业务异常、续期失败或外部取消。
        try:
            await lock.release()
        except RedisError as error:
            exc.add_note(f"释放分布式锁失败：{type(error).__name__}")
        raise
    else:
        await lock.release()


@asynccontextmanager
async def _hold_renewing(lock: Lock, lease_seconds: int) -> AsyncGenerator[None]:
    """仅在持锁期间运行续期任务，续期失败时通知持锁协程取消。"""
    async with _hold(lock):
        try:
            async with asyncio.TaskGroup() as group:
                renewal = group.create_task(_renew(lock, lease_seconds))
                try:
                    yield
                finally:
                    renewal.cancel()
        except ExceptionGroup as errors:
            # 展开单个异常时保留显式原因，便于追查续期失败的根因。
            if len(errors.exceptions) == 1:
                error = errors.exceptions[0]
                raise error from error.__cause__
            raise
