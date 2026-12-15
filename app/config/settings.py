import os
import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ByteSize, Field, PositiveInt, SecretStr
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict


class LogSettings(BaseModel, extra="forbid"):
    """日志输出与文件轮转配置。"""

    level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "DEBUG"
    format: Literal["text", "json"] = "text"
    file_enabled: bool = False
    dir: Path = Path("logs")
    max_size: ByteSize = Field(default=ByteSize(100_000_000), gt=0)
    retention_days: PositiveInt = 30
    compress: bool = True


class RedisSettings(BaseModel, extra="forbid"):
    """Redis 连接地址和缓存策略。"""

    url: SecretStr | None = None
    key_prefix: str = Field(default="fastapi-boilerplate:local", min_length=1)
    default_ttl_seconds: PositiveInt = 300


class Settings(BaseSettings):
    """应用配置，分组字段对应 APP_LOG_* 和 APP_REDIS_*。"""

    model_config = SettingsConfigDict(
        env_prefix="APP_",
        # 只拆分一次，保留 file_enabled、default_ttl_seconds 等字段名。
        env_nested_delimiter="_",
        env_nested_max_split=1,
        env_file_encoding="utf-8",
        dotenv_filtering="only_existing",
        hide_input_in_errors=True,
    )

    title: str = "FastAPI Boilerplate"
    docs_enabled: bool = True
    database_url: SecretStr | None = None
    log: LogSettings = Field(default_factory=LogSettings)
    redis: RedisSettings = Field(default_factory=RedisSettings)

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
        config = tomllib.load(file)

    if config.keys() - {"app", "log", "redis"}:
        raise ValueError(f"{path.name} 仅支持 [app]、[log] 和 [redis] 分组")
    app = config.pop("app", {})
    if app.keys() - {"title", "docs_enabled"}:
        raise ValueError("[app] 仅支持 title 和 docs_enabled")
    if "url" in config.get("redis", {}):
        raise ValueError("请通过 APP_REDIS_URL 配置 Redis 连接地址")
    env_file = path.parents[2] / ".env" if env == "local" else None
    return Settings(_env_file=env_file, **app, **config)
