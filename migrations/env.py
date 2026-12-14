import asyncio
import logging

from alembic import context
from alembic.util import CommandError
from sqlalchemy import Connection
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.config import load_settings
from app.models import Base

logging.basicConfig(level=logging.INFO)


def run_migrations(connection: Connection | None = None) -> None:
    """在线执行迁移，或在离线模式下生成 MySQL SQL 脚本。"""
    context.configure(
        connection=connection,
        dialect_name="mysql",
        target_metadata=Base.metadata,
        literal_binds=context.is_offline_mode(),
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_online() -> None:
    """迁移命令使用独立的短连接，复用应用的环境配置。"""
    url = load_settings().database_url
    if not url:
        raise CommandError("执行数据库迁移前请配置 APP_DATABASE_URL")

    engine = create_async_engine(url.get_secret_value(), poolclass=NullPool, hide_parameters=True)
    try:
        async with engine.connect() as connection:
            await connection.run_sync(run_migrations)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    run_migrations()
else:
    asyncio.run(run_online())
