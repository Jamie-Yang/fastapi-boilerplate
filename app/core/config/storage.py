from urllib.parse import parse_qs, urlsplit

from pydantic import BaseModel, Field, NonNegativeInt, PositiveInt, SecretStr, field_validator
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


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
