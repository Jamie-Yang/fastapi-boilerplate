from typing import Self
from urllib.parse import parse_qs, urlsplit

from pydantic import (
    BaseModel,
    Field,
    HttpUrl,
    NonNegativeInt,
    PositiveInt,
    SecretStr,
    field_validator,
    model_validator,
)
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

# SDK 计算剩余秒数时向下取整，传入 1 秒可能得到无效的 0 秒签名。
MIN_OSS_URL_TTL_SECONDS = 2
MAX_OSS_URL_TTL_SECONDS = 7 * 24 * 60 * 60


class MySQLPoolSettings(BaseModel, extra="forbid", hide_input_in_errors=True):
    """每个进程的 MySQL 连接上限为 pool_size 加 max_overflow。"""

    pool_size: PositiveInt = 5
    max_overflow: NonNegativeInt = 0
    pool_timeout_seconds: PositiveInt = 3
    connect_timeout_seconds: PositiveInt = 3
    pool_recycle_seconds: PositiveInt = 1800


class MySQLSettings(MySQLPoolSettings):
    """MySQL 连接地址仅从运行时环境变量或本地 .env 读取。"""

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
        # SQLAlchemy 的 MySQL 方言会转发这些参数，但 aiomysql 不接受它们。
        if {"read_timeout", "write_timeout", "compress"} & url.query.keys():
            raise ValueError("aiomysql 不支持 read_timeout、write_timeout 或 compress 参数")
        return value


class RedisPolicy(BaseModel, extra="forbid"):
    """Redis 连接池和缓存策略，环境前缀用于隔离缓存和锁。"""

    key_prefix: str = Field(min_length=1, pattern=r"\S")
    default_ttl_seconds: PositiveInt = 300
    max_connections: PositiveInt = 10
    pool_timeout_seconds: PositiveInt = 2
    connect_timeout_seconds: PositiveInt = 2
    socket_timeout_seconds: PositiveInt = 2
    health_check_interval_seconds: NonNegativeInt = 30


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
        query = parse_qs(url.query, keep_blank_values=True)
        if "ssl" in query:
            raise ValueError("Redis 通过 rediss:// 启用 TLS，请移除 ssl 查询参数")
        if not db.isdecimal() or not all(v.isdecimal() for v in query.get("db", [])):
            raise ValueError("Redis 库编号必须为非负整数")
        return value


class OSSPolicy(BaseModel, extra="forbid"):
    """各环境使用独立的对象前缀，上传并发数按应用进程计算。"""

    key_prefix: str = Field(pattern=r"^[\w-]+(?:/[\w-]+)*$")
    max_concurrent_uploads: PositiveInt = 5
    signed_url_ttl_seconds: int = Field(
        default=900, ge=MIN_OSS_URL_TTL_SECONDS, le=MAX_OSS_URL_TTL_SECONDS
    )


class OSSSettings(OSSPolicy):
    """不配置连接信息时关闭 OSS，启用后由地域推导默认公网地址。"""

    region: str | None = Field(default=None, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    bucket: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$")
    access_key_id: SecretStr | None = Field(default=None, min_length=1)
    access_key_secret: SecretStr | None = Field(default=None, min_length=1)
    security_token: SecretStr | None = Field(default=None, min_length=1)
    custom_domain: HttpUrl | None = None

    @field_validator("access_key_id", "access_key_secret", "security_token")
    @classmethod
    def validate_credential(cls, value: SecretStr | None) -> SecretStr | None:
        """拒绝复制凭据时误带的空格和换行，不在错误中显示原值。"""
        if value is not None and any(c.isspace() for c in value.get_secret_value()):
            raise ValueError("OSS 凭据不能包含空白字符")
        return value

    @field_validator("custom_domain")
    @classmethod
    def validate_custom_domain(cls, value: HttpUrl | None) -> HttpUrl | None:
        """自定义域名直接用于上传和下载签名，须为已绑定 Bucket 的 HTTPS 地址。"""
        if value is not None and (
            value.scheme != "https"
            or value.path != "/"
            or any((value.username, value.password, value.query, value.fragment))
        ):
            raise ValueError("OSS 自定义域名应为不含路径、凭据和参数的 HTTPS 地址")
        return value

    @model_validator(mode="after")
    def validate_connection(self) -> Self:
        """配置不完整时在启动阶段报错，避免第一次上传才发现缺少凭据。"""
        required = (self.region, self.bucket, self.access_key_id, self.access_key_secret)
        if any((*required, self.security_token, self.custom_domain)) and not all(required):
            raise ValueError("OSS 需要同时配置 region、bucket、access_key_id 和 access_key_secret")
        return self
