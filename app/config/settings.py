import os
import tomllib
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qs, urlsplit

from pydantic import (
    BaseModel,
    ByteSize,
    Field,
    NonNegativeInt,
    PositiveInt,
    SecretStr,
    field_validator,
)
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


class AppSettings(BaseModel, extra="forbid"):
    """应用公开配置，缺省时关闭接口文档。"""

    title: str = "FastAPI Boilerplate"
    api_docs_enabled: bool = False


class LogSettings(BaseModel, extra="forbid"):
    """日志输出与文件轮转配置。"""

    level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    format: Literal["text", "json"] = "text"
    file_enabled: bool = False
    dir: Path = Path("logs")
    max_size: ByteSize = Field(default=ByteSize(100_000_000), gt=0)
    retention_days: PositiveInt = 30
    compress: bool = True


class DatabasePoolSettings(BaseModel, extra="forbid"):
    """每个进程的 MySQL 连接上限为 pool_size 加 max_overflow。"""

    pool_size: PositiveInt = 5
    max_overflow: NonNegativeInt = 0
    pool_timeout_seconds: PositiveInt = 3
    connect_timeout_seconds: PositiveInt = 3
    pool_recycle_seconds: PositiveInt = 1800


class DatabaseSettings(DatabasePoolSettings):
    """数据库连接地址仅从运行时环境变量或本地 .env 读取。"""

    url: SecretStr | None = None

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: SecretStr | None) -> SecretStr | None:
        """按 SQLAlchemy 的规则解析地址，错误提示不包含凭据。"""
        if value is None:
            return None
        try:
            url = make_url(value.get_secret_value())
        except ArgumentError, ValueError:
            raise ValueError("MySQL 连接地址格式无效") from None
        if url.drivername != "mysql+aiomysql" or not url.host or not url.database:
            raise ValueError("请使用 mysql+aiomysql:// 并指定主机和数据库名")
        if url.port is not None and not 1 <= url.port <= 65535:
            raise ValueError("MySQL 端口应在 1 到 65535 之间")
        return value


class RedisPolicy(BaseModel, extra="forbid"):
    """Redis 连接池和缓存策略，环境前缀用于隔离缓存和锁。"""

    key_prefix: str = Field(min_length=1, pattern=r"\S")
    default_ttl_seconds: PositiveInt = 300
    max_connections: PositiveInt = 10
    pool_timeout_seconds: PositiveInt = 2
    connect_timeout_seconds: PositiveInt = 2
    socket_timeout_seconds: PositiveInt = 2


class RedisSettings(RedisPolicy):
    """仅在合并运行时配置时接收 Redis 连接地址。"""

    url: SecretStr | None = None

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: SecretStr | None) -> SecretStr | None:
        """校验 Redis 地址，避免错误的库编号被客户端静默忽略。"""
        if value is None:
            return None
        raw = value.get_secret_value()
        try:
            url = urlsplit(raw)
            port = url.port
        except ValueError:
            raise ValueError("Redis 连接地址格式无效") from None
        if url.scheme == "unix" and raw.lower().startswith("unix:///") and url.path != "/":
            db = "0"
        elif url.scheme in {"redis", "rediss"} and url.hostname and port != 0:
            db = url.path.removeprefix("/") or "0"
        else:
            raise ValueError("请指定有效的 Redis 主机或 Unix 套接字路径")
        if not db.isdecimal() or not all(
            v.isdecimal() for v in parse_qs(url.query, keep_blank_values=True).get("db", [])
        ):
            raise ValueError("Redis 库编号必须为非负整数")
        return value


class TomlSettings(BaseModel, extra="forbid", hide_input_in_errors=True):
    """限定 TOML 的公开配置分组，避免连接地址写入版本库。"""

    app: AppSettings = Field(default_factory=AppSettings)
    log: LogSettings = Field(default_factory=LogSettings)
    database: DatabasePoolSettings = Field(default_factory=DatabasePoolSettings)
    redis: RedisPolicy


class Settings(BaseSettings, AppSettings):
    """应用配置，分组字段对应 APP_LOG_*、APP_DATABASE_* 和 APP_REDIS_*。"""

    model_config = SettingsConfigDict(
        env_prefix="APP_",
        # 只拆分一次，保留 file_enabled、default_ttl_seconds 等字段名。
        env_nested_delimiter="_",
        env_nested_max_split=1,
        env_file_encoding="utf-8",
        dotenv_filtering="only_existing",
        hide_input_in_errors=True,
    )

    database: DatabaseSettings = Field(default_factory=DatabaseSettings)
    log: LogSettings = Field(default_factory=LogSettings)
    redis: RedisSettings

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """依次优先使用进程环境变量、本地 .env 和 TOML。"""
        return env_settings, dotenv_settings, init_settings


def load_settings() -> Settings:
    """按 APP_ENV 选择 TOML，仅本地开发加载项目根目录的 .env。"""
    env = os.getenv("APP_ENV", "local")
    if env not in ("local", "test", "prod"):
        raise ValueError("APP_ENV 必须为 local、test 或 prod")

    path = Path(__file__).with_name(f"env_{env}.toml")
    with path.open("rb") as file:
        config = TomlSettings.model_validate(tomllib.load(file))

    env_file = path.parents[2] / ".env" if env == "local" else None
    # 保留嵌套字典，允许环境变量逐项覆盖 TOML 配置。
    groups = config.model_dump(exclude={"app"})
    return Settings(_env_file=env_file, **config.app.model_dump(), **groups)
