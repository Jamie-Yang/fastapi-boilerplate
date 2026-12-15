from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.config import Settings
from app.core.logging import configure_logging
from app.core.resources import Resources, open_resources
from app.core.scheduler import TaskScheduler


@asynccontextmanager
async def lifespan(
    settings: Settings,
    register_tasks: Callable[[TaskScheduler, Resources], None],
    app: FastAPI,
) -> AsyncGenerator[dict[str, Resources]]:
    """先启动日志和共享资源，停机时等待调度器退出后再释放资源。"""
    async with configure_logging(settings.log), open_resources(settings) as resources:
        scheduler = TaskScheduler(settings.scheduler)
        if settings.scheduler.mode != "off":
            register_tasks(scheduler, resources)
        async with scheduler.lifespan(resources.lock):
            yield {"resources": resources}
