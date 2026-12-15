"""Docker 存活探针，与应用共用配置，不启动 FastAPI 或初始化连接池。"""

from contextlib import closing
from http.client import HTTPConnection
from urllib.parse import quote

from app.core.config import load_settings

if __name__ == "__main__":
    path = f"{load_settings().api_prefix}/health"
    with closing(HTTPConnection("127.0.0.1", 8000, timeout=3)) as connection:
        connection.request("GET", quote(path))
        raise SystemExit(connection.getresponse().status != 200)
