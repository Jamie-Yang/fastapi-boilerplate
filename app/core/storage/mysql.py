from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import DatabaseSettings


@asynccontextmanager
async def open_database(
    settings: DatabaseSettings,
) -> AsyncGenerator[async_sessionmaker[AsyncSession] | None]:
    """应用内复用连接池，关闭时释放连接。"""
    if settings.url is None:
        yield None
        return

    engine = create_async_engine(
        settings.url.get_secret_value(),
        connect_args={"connect_timeout": settings.connect_timeout_seconds},
        pool_pre_ping=True,
        pool_size=settings.pool_size,
        max_overflow=settings.max_overflow,
        pool_timeout=settings.pool_timeout_seconds,
        pool_recycle=settings.pool_recycle_seconds,
        hide_parameters=True,
    )
    try:
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()
