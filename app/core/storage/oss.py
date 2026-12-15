import asyncio
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import TYPE_CHECKING, cast

from app.core.config.storage import (
    MAX_OSS_URL_TTL_SECONDS,
    MIN_OSS_URL_TTL_SECONDS,
    OSSPolicy,
    OSSSettings,
)
from app.core.storage.object_key import validate_object_key

if TYPE_CHECKING:
    from alibabacloud_oss_v2 import PutObjectResult
    from alibabacloud_oss_v2.aio import AsyncClient


class ObjectStorage:
    """业务只保存相对对象键，上传和签名共用当前环境的 Bucket 与前缀。"""

    def __init__(self, client: AsyncClient, bucket: str, policy: OSSPolicy) -> None:
        self._client = client
        self._bucket = bucket
        self._prefix = policy.key_prefix
        self._ttl = policy.signed_url_ttl_seconds
        self._uploads = asyncio.Semaphore(policy.max_concurrent_uploads)

    def _object_key(self, key: str) -> str:
        """添加环境前缀后，按 OSS 的 UTF-8 字节限制校验完整键。"""
        validate_object_key(key)
        full_key = f"{self._prefix}/{key}"
        if len(full_key.encode()) > 1023:
            raise ValueError("包含环境前缀的 OSS 对象键不能超过 1023 字节")
        return full_key

    async def put_object(
        self, key: str, data: bytes | AsyncIterator[bytes], *, content_type: str | None = None
    ) -> PutObjectResult:
        """以私有权限上传并返回 SDK 原始结果，异步数据流的生命周期由调用方管理。"""
        import alibabacloud_oss_v2 as oss

        request = oss.PutObjectRequest(
            bucket=self._bucket,
            key=self._object_key(key),
            acl=oss.ObjectACLType.PRIVATE.value,
            content_type=content_type,
            # V2 异步客户端支持异步迭代器，共用的 BodyType 注解只覆盖了同步类型。
            body=cast(oss.BodyType, data),
        )
        async with self._uploads:
            return await self._client.put_object(request)

    async def signed_get_url(self, key: str, *, expires_seconds: int | None = None) -> str:
        """业务完成权限校验后生成临时下载链接，签名不会检查对象是否存在。"""
        import alibabacloud_oss_v2 as oss

        ttl = self._ttl if expires_seconds is None else expires_seconds
        if type(ttl) is not int or not MIN_OSS_URL_TTL_SECONDS <= ttl <= MAX_OSS_URL_TTL_SECONDS:
            raise ValueError(
                f"下载链接有效期须为 {MIN_OSS_URL_TTL_SECONDS} 至 {MAX_OSS_URL_TTL_SECONDS} 的整数秒"
            )
        result = await self._client.presign(
            oss.GetObjectRequest(bucket=self._bucket, key=self._object_key(key)),
            expires=timedelta(seconds=ttl),
        )
        if not result.url:
            raise RuntimeError("OSS 未返回签名下载链接")
        return result.url


@asynccontextmanager
async def open_oss(settings: OSSSettings) -> AsyncGenerator[ObjectStorage | None]:
    """启用时才加载 SDK，每个进程复用一个异步客户端，退出时释放连接。"""
    if settings.bucket is None:
        yield None
        return

    import alibabacloud_oss_v2 as oss
    from alibabacloud_oss_v2.aio import AsyncClient

    # OSSSettings 已校验启用时的必填项。
    assert settings.region and settings.access_key_id and settings.access_key_secret
    token = settings.security_token
    credentials = oss.credentials.StaticCredentialsProvider(
        access_key_id=settings.access_key_id.get_secret_value(),
        access_key_secret=settings.access_key_secret.get_secret_value(),
        security_token=token.get_secret_value() if token else None,
    )
    domain = settings.custom_domain
    config = oss.Config(
        region=settings.region,
        credentials_provider=credentials,
        signature_version="v4",
        endpoint=str(domain).rstrip("/") if domain else None,
        use_cname=domain is not None,
    )
    async with AsyncClient(config) as client:
        yield ObjectStorage(client, settings.bucket, settings)
