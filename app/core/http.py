from http.cookiejar import CookieJar, DefaultCookiePolicy

import httpx

from app.core.config import HttpSettings


def create_http_client(settings: HttpSettings) -> httpx.AsyncClient:
    """应用内复用连接池，拒绝保存上游 Cookie，避免跨请求共享会话。"""
    return httpx.AsyncClient(
        timeout=settings.timeout_seconds,
        cookies=CookieJar(policy=DefaultCookiePolicy(allowed_domains=())),
    )
