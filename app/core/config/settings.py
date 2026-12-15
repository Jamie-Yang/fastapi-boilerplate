import os
import re
import tomllib
from pathlib import Path
from typing import Any, Literal, Self
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ByteSize, Field, PositiveFloat, PositiveInt
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict

from .storage import (
    MySQLPoolSettings,
    MySQLSettings,
    OSSPolicy,
    OSSSettings,
    RedisPolicy,
    RedisSettings,
)

_ROOT = Path(__file__).resolve().parents[3]


class AppSettings(BaseModel, extra="forbid", hide_input_in_errors=True):
    """应用公开配置，缺省时关闭接口文档。"""

    title: str = "FastAPI Boilerplate"
    # 服务基础路径可留空，非空时每段以 / 开头，末尾不加 /。
    api_prefix: str = Field(default="", pattern=r"^(?:/[\w-][\w.-]*)*$")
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


class HttpSettings(BaseModel, extra="forbid", allow_inf_nan=False):
    """出站 HTTP 请求各阶段的默认超时时间。"""

    timeout_seconds: PositiveFloat = 5.0


class SchedulerSettings(BaseModel, extra="forbid"):
    """单进程调度无需 Redis，多进程由共享 Redis 协调。"""

    mode: Literal["off", "local", "distributed"] = "off"
    timezone: ZoneInfo = ZoneInfo("Asia/Shanghai")


class TomlSettings(BaseModel, extra="forbid", hide_input_in_errors=True):
    """限定 TOML 的公开配置分组，避免连接地址写入版本库。"""

    app: AppSettings = Field(default_factory=AppSettings)
    log: LogSettings = Field(default_factory=LogSettings)
    http: HttpSettings = Field(default_factory=HttpSettings)
    scheduler: SchedulerSettings = Field(default_factory=SchedulerSettings)
    mysql: MySQLPoolSettings = Field(default_factory=MySQLPoolSettings)
    redis: RedisPolicy
    oss: OSSPolicy

    @classmethod
    def with_storage_defaults(cls, data: dict[str, Any], *, project: str, env: str) -> Self:
        """校验公开配置，Redis 和 OSS 显式声明的前缀优先于项目默认值。"""
        values = data.copy()
        for group, prefix in (("redis", f"{project}:{env}"), ("oss", f"{project}/{env}")):
            options = data.get(group)
            if isinstance(options, dict):
                values[group] = {"key_prefix": prefix, **options}
        return cls.model_validate(values)


class _RuntimeSettings(BaseSettings):
    """应用、迁移命令和存活探针共用的环境变量解析规则。"""

    model_config = SettingsConfigDict(
        env_prefix="APP_",
        # 只拆分一次，保留 file_enabled、default_ttl_seconds 等字段名。
        env_nested_delimiter="_",
        env_nested_max_split=1,
        env_file_encoding="utf-8",
        dotenv_filtering="only_existing",
        hide_input_in_errors=True,
    )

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


class _MigrationSettings(_RuntimeSettings):
    """只接受 MySQL 分组，保持 APP_MYSQL_URL 等变量的读取方式。"""

    mysql: MySQLSettings


class _AppEnvironment(_RuntimeSettings, AppSettings):
    """应用公共字段可由 APP_API_PREFIX 等环境变量覆盖。"""


class Settings(_AppEnvironment):
    """服务启动时校验所有配置分组。"""

    mysql: MySQLSettings = Field(default_factory=MySQLSettings)
    log: LogSettings = Field(default_factory=LogSettings)
    http: HttpSettings = Field(default_factory=HttpSettings)
    scheduler: SchedulerSettings = Field(default_factory=SchedulerSettings)
    redis: RedisSettings
    oss: OSSSettings


def _read_project_name() -> str:
    """读取 pyproject.toml 中的项目名，统一为小写并用连字符分隔。"""
    with (_ROOT / "pyproject.toml").open("rb") as file:
        name = tomllib.load(file)["project"]["name"]
    return re.sub(r"[-_.]+", "-", name).lower()


def _read_environment() -> tuple[str, Path | None, dict[str, Any]]:
    """按 APP_ENV 选择 TOML，仅本地开发加载项目根目录的 .env。"""
    env = os.getenv("APP_ENV", "local")
    if env not in ("local", "test", "prod"):
        raise ValueError("APP_ENV 必须为 local、test 或 prod")

    path = Path(__file__).with_name(f"env_{env}.toml")
    env_file = _ROOT / ".env" if env == "local" else None
    with path.open("rb") as file:
        return env, env_file, tomllib.load(file)


def load_mysql_settings() -> MySQLSettings:
    """迁移只校验 MySQL 公开参数和运行时连接信息。"""
    _, env_file, data = _read_environment()
    pool = MySQLPoolSettings.model_validate(data.get("mysql", {}))
    return _MigrationSettings(_env_file=env_file, mysql=pool.model_dump()).mysql


def load_api_prefix() -> str:
    """存活探针只读取应用分组，无需加载存储和调度配置。"""
    _, env_file, data = _read_environment()
    app = AppSettings.model_validate(data.get("app", {}))
    return _AppEnvironment(_env_file=env_file, **app.model_dump()).api_prefix


def load_settings() -> Settings:
    """合并完整应用配置，允许逐项覆盖 TOML 中的公开参数。"""
    env, env_file, data = _read_environment()
    config = TomlSettings.with_storage_defaults(data, project=_read_project_name(), env=env)

    # 保留嵌套字典，允许环境变量逐项覆盖 TOML 配置。
    groups = config.model_dump(exclude={"app"})
    return Settings(_env_file=env_file, **config.app.model_dump(), **groups)
