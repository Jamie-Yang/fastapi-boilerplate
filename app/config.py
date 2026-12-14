import os
from pathlib import Path
from typing import Literal

from pydantic import ByteSize, Field, PositiveInt, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """应用配置，进程环境变量优先于所选环境的配置文件。"""

    model_config = SettingsConfigDict(env_prefix="APP_", env_file_encoding="utf-8")

    title: str = "FastAPI Boilerplate"
    docs_enabled: bool = True
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "DEBUG"
    log_format: Literal["text", "json"] = "text"
    log_file_enabled: bool = False
    log_dir: Path = Path("logs")
    log_max_size: ByteSize = Field(default=ByteSize(100_000_000), gt=0)
    log_retention_days: PositiveInt = 30
    log_compress: bool = True
    database_url: SecretStr | None = None
    redis_url: SecretStr | None = None
    redis_key_prefix: str = Field(default="fastapi-boilerplate:local", min_length=1)
    redis_default_ttl_seconds: PositiveInt = 300


def load_settings() -> Settings:
    """按 APP_ENV 只加载一份配置，避免本地配置混入测试或生产环境。"""
    env = os.getenv("APP_ENV", "local")
    if env not in ("local", "test", "prod"):
        raise ValueError("APP_ENV 必须为 local、test 或 prod")

    filename = ".env" if env == "local" else f".env.{env}"
    env_file = Path(__file__).resolve().parents[1] / filename
    if env != "local" and not env_file.is_file():
        raise FileNotFoundError(f"缺少配置文件 {env_file}")
    return Settings(_env_file=env_file)
