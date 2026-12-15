import asyncio
import logging
import math
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from inspect import iscoroutinefunction

from apscheduler.events import EVENT_SCHEDULER_SHUTDOWN
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.schedulers.base import STATE_RUNNING
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from redis.exceptions import RedisError

from app.core.config import SchedulerSettings
from app.core.context import request_context
from app.core.distributed_lock import DistributedLock, LockBusyError
from app.core.logging import event

_LOCK_RETRY_SECONDS = 5
_SHUTDOWN_GRACE_SECONDS = 10
_MISFIRE_GRACE_SECONDS = 60

type Job = Callable[[], Awaitable[None]]


@dataclass(frozen=True)
class _ScheduledJob:
    """保存任务定义，每次接管调度权时复用。"""

    id: str
    func: Job
    trigger: CronTrigger | IntervalTrigger
    timeout_seconds: float | None

    async def run(self) -> None:
        """限制单次执行时长，异常继续交给 APScheduler 记录脱敏堆栈。"""
        event("scheduler.job_started", job_id=self.id)
        deadline = asyncio.timeout(self.timeout_seconds)
        try:
            async with deadline:
                await self.func()
            # 业务代码若吞掉了取消信号，也不能把已经超时的执行记为成功。
            if deadline.expired():
                raise TimeoutError("任务超时后未传播取消信号")
        except asyncio.CancelledError:
            event("scheduler.job_cancelled", job_id=self.id)
            raise
        except Exception as exc:
            # 业务内部也可能抛出 TimeoutError，只有本层期限到达才算任务超时。
            event(
                "scheduler.job_timeout" if deadline.expired() else "scheduler.job_failed",
                level=logging.ERROR,
                job_id=self.id,
                error_type=type(exc).__name__,
                timeout_seconds=self.timeout_seconds,
            )
            raise
        else:
            event("scheduler.job_completed", job_id=self.id)


class TaskScheduler:
    """启动时显式注册异步任务，只在取得调度权的进程中运行。"""

    def __init__(self, settings: SchedulerSettings) -> None:
        self._settings = settings
        self._jobs: dict[str, _ScheduledJob] = {}
        self._running: dict[asyncio.Task, str] = {}

    def add_job(
        self,
        job_id: str,
        func: Job,
        *,
        cron: str | None = None,
        interval_seconds: int | None = None,
        timeout_seconds: float | None = None,
    ) -> None:
        """五段式 cron 与固定间隔二选一。timeout_seconds 仅限制单次执行，默认不限时。"""
        if not job_id.strip() or job_id in self._jobs:
            raise ValueError(f"任务 ID 不能为空或重复：{job_id!r}")
        if not (iscoroutinefunction(func) or iscoroutinefunction(type(func).__call__)):
            raise TypeError("定时任务必须是异步函数")
        if timeout_seconds is not None and not 0 < timeout_seconds < math.inf:
            raise ValueError("timeout_seconds 必须是有限正数")

        timezone = self._settings.timezone
        if cron is not None and interval_seconds is None:
            # 星期建议用 mon 至 sun，避免不同 cron 实现的数字歧义。
            trigger = CronTrigger.from_crontab(cron, timezone=timezone)
        elif cron is None and interval_seconds is not None and interval_seconds > 0:
            trigger = IntervalTrigger(seconds=interval_seconds, timezone=timezone)
        else:
            raise ValueError("请指定 cron 或正数 interval_seconds，且只能选择一种")
        self._jobs[job_id] = _ScheduledJob(job_id, func, trigger, timeout_seconds)

    @asynccontextmanager
    async def lifespan(self, lock: DistributedLock | None) -> AsyncGenerator[None]:
        """无任务时不启动后台协程，分布式模式禁止降级为各进程独立执行。"""
        mode = self._settings.mode
        if mode == "distributed" and lock is None:
            raise RuntimeError("分布式定时任务需要配置 APP_REDIS_URL")
        if mode == "off" or not self._jobs:
            yield
        elif mode == "local":
            async with self._active():
                yield
        else:
            assert lock is not None
            async with asyncio.TaskGroup() as group:
                contender = group.create_task(self._run_distributed(lock))
                try:
                    yield
                finally:
                    contender.cancel()

    async def _run_distributed(self, lock: DistributedLock) -> None:
        """隔离调度器故障，避免后台任务失败时 TaskGroup 取消应用的 lifespan。"""
        try:
            await self._compete(lock)
        except Exception:
            # Redis 暂时不可用由竞争循环重试。其他故障停止本进程调度，停机取消仍向外传播。
            logging.getLogger(__name__).critical("scheduler.disabled", exc_info=True)

    async def _compete(self, lock: DistributedLock) -> None:
        """持锁期间自动续期。续期失败会取消调度，进程崩溃后其他实例需等租约到期。"""
        while True:
            # 上一轮仍有任务未退出时，让其他进程接管。应用停机可以直接取消此等待。
            if self._running:
                await asyncio.wait(self._running)
            try:
                async with lock.acquire("scheduler:leader"), self._active():
                    await asyncio.Future()
            except LockBusyError:
                pass
            except RedisError as exc:
                event("scheduler.lock_failed", level=logging.ERROR, error_type=type(exc).__name__)
            await asyncio.sleep(_LOCK_RETRY_SECONDS)

    @asynccontextmanager
    async def _active(self) -> AsyncGenerator[None]:
        """接管时从当前时间重新调度，切换期间错过的任务不会补跑。"""
        scheduler = AsyncIOScheduler(timezone=self._settings.timezone)

        async def run(job: _ScheduledJob) -> None:
            """暂停后跳过已排队的任务，只跟踪已进入业务代码的协程。"""
            if scheduler.state != STATE_RUNNING:
                return
            task = asyncio.current_task()
            assert task is not None
            self._running[task] = job.id
            try:
                with request_context():
                    await job.run()
            except asyncio.CancelledError:
                # 停机时由调度器主动取消，避免执行器将正常清理记作任务故障。
                if scheduler.state == STATE_RUNNING:
                    raise
            finally:
                del self._running[task]

        for job in self._jobs.values():
            scheduler.add_job(
                run,
                job.trigger,
                id=job.id,
                name=job.id,
                args=(job,),
                max_instances=1,
                coalesce=True,
                misfire_grace_time=_MISFIRE_GRACE_SECONDS,
            )
        scheduler.start()
        try:
            event("scheduler.started", mode=self._settings.mode, jobs=len(self._jobs))
            yield
        finally:
            await self._shutdown(scheduler)

    async def _shutdown(self, scheduler: AsyncIOScheduler) -> None:
        """停机和失去调度权时，先停止派发，给运行中的任务留出清理时间。"""
        scheduler.pause()
        try:
            await self._cancel_jobs()
        finally:
            # AsyncIOScheduler 将关闭操作投递到事件循环，收到事件才算关闭完成。
            stopped = asyncio.Event()
            scheduler.add_listener(lambda _: stopped.set(), EVENT_SCHEDULER_SHUTDOWN)
            scheduler.shutdown(wait=False)
            await stopped.wait()
            event("scheduler.stopped")

    async def _cancel_jobs(self) -> None:
        """同时请求取消，所有任务共用一段清理时间，避免逐个等待拖慢停机。"""
        if not self._running:
            return
        for task in self._running:
            task.cancel()
        # asyncio.wait 到期就返回，无法强制终止忽略取消的协程。
        _, pending = await asyncio.wait(self._running, timeout=_SHUTDOWN_GRACE_SECONDS)
        for task in pending:
            event(
                "scheduler.job_shutdown_timeout",
                level=logging.ERROR,
                job_id=self._running[task],
                timeout_seconds=_SHUTDOWN_GRACE_SECONDS,
            )
