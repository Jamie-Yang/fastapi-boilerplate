from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, Request
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """所有 ORM 模型共享的基类，表定义集中在 Base.metadata。"""


@asynccontextmanager
async def open_database(
    url: SecretStr | None,
) -> AsyncGenerator[async_sessionmaker[AsyncSession] | None]:
    """应用内复用连接池，关闭时释放连接。"""
    if url is None:
        yield None
        return

    engine = create_async_engine(
        url.get_secret_value(),
        pool_pre_ping=True,
        pool_recycle=1800,
        hide_parameters=True,
    )
    try:
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()


async def get_session(request: Request) -> AsyncGenerator[AsyncSession]:
    """按请求创建会话，写入事务由业务代码显式提交。"""
    factory: async_sessionmaker[AsyncSession] | None = request.state.session_factory
    if factory is None:
        raise RuntimeError("使用数据库前请配置 APP_DATABASE_URL")
    async with factory() as session:
        yield session


# 路由通过参数声明数据库依赖，同一请求默认复用同一个会话。
SessionDep = Annotated[AsyncSession, Depends(get_session)]
