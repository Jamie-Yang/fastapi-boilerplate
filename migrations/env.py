import asyncio
import logging
from collections.abc import Iterable

from alembic import context
from alembic.operations.ops import MigrationScript
from alembic.runtime.environment import NameFilterParentNames
from alembic.runtime.migration import MigrationContext
from alembic.util import CommandError
from sqlalchemy import Connection
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import load_settings
from app.models.registry import target_metadata

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def include_name(name: str | None, type_: str, parent_names: NameFilterParentNames) -> bool:
    """只比较已注册模型对应的表。删除整表需显式编写迁移。"""
    if type_ != "table":
        return True
    table = parent_names["schema_qualified_table_name"]
    return table in target_metadata.tables


def skip_empty_revision(
    migration_context: MigrationContext,
    revision: Iterable[str | None],
    directives: list[MigrationScript],
) -> None:
    """仅跳过命令行自动生成的空迁移，保留手写迁移和 alembic check 的行为。"""
    if not getattr(context.config.cmd_opts, "autogenerate", False):
        return
    if all(ops.is_empty() for script in directives for ops in script.upgrade_ops_list):
        directives.clear()
        logger.info("已注册模型没有结构变更，跳过生成迁移文件")


def run_migrations(connection: Connection | None = None) -> None:
    """在线执行迁移，或在离线模式下生成 MySQL SQL 脚本。"""
    context.configure(
        connection=connection,
        dialect_name="mysql",
        target_metadata=target_metadata,
        include_name=include_name,
        process_revision_directives=skip_empty_revision,
        literal_binds=context.is_offline_mode(),
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_online() -> None:
    """迁移命令使用独立的短连接，复用应用的环境配置。"""
    database = load_settings().database
    if database.url is None:
        raise CommandError("执行数据库迁移前请配置 APP_DATABASE_URL")

    engine = create_async_engine(
        database.url.get_secret_value(),
        connect_args={"connect_timeout": database.connect_timeout_seconds},
        poolclass=NullPool,
        hide_parameters=True,
    )
    try:
        async with engine.connect() as connection:
            await connection.run_sync(run_migrations)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    run_migrations()
else:
    asyncio.run(run_online())
