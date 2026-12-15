import os
import tomllib
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ByteSize, Field, PositiveFloat, PositiveInt
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict

from .storage import (
    DatabasePoolSettings,
    DatabaseSettings,
    OSSPolicy,
    OSSSettings,
    RedisPolicy,
    RedisSettings,
)


class AppSettings(BaseModel, extra="forbid"):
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
    database: DatabasePoolSettings = Field(default_factory=DatabasePoolSettings)
    redis: RedisPolicy
    oss: OSSPolicy


class Settings(BaseSettings, AppSettings):
    """应用配置，按分组覆盖字段，例如 APP_SCHEDULER_MODE。"""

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
    http: HttpSettings = Field(default_factory=HttpSettings)
    scheduler: SchedulerSettings = Field(default_factory=SchedulerSettings)
    redis: RedisSettings
    oss: OSSSettings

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

    # 配置位于 app/core/config，.env 始终从项目根目录读取。
    env_file = path.parents[3] / ".env" if env == "local" else None
    # 保留嵌套字典，允许环境变量逐项覆盖 TOML 配置。
    groups = config.model_dump(exclude={"app"})
    return Settings(_env_file=env_file, **config.app.model_dump(), **groups)
