from http.cookiejar import CookieJar, DefaultCookiePolicy

import httpx

from app.core.config import HttpSettings
from app.core.context import get_request_id

REQUEST_ID_HEADER = "X-Request-ID"


def request_id_headers() -> dict[str, str]:
    """调用可信服务时按次传入 headers=request_id_headers()，不修改共享客户端。"""
    request_id = get_request_id()
    return {REQUEST_ID_HEADER: request_id} if request_id else {}


def create_http_client(settings: HttpSettings) -> httpx.AsyncClient:
    """应用内复用连接池，拒绝保存上游 Cookie，避免跨请求共享会话。"""
    return httpx.AsyncClient(
        timeout=settings.timeout_seconds,
        # 避免自动跟随跨域重定向时将自定义请求头带给其他服务。
        follow_redirects=False,
        cookies=CookieJar(policy=DefaultCookiePolicy(allowed_domains=())),
    )
