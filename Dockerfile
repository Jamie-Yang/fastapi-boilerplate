# syntax=docker/dockerfile:1
FROM python:3.14-slim AS base
WORKDIR /app

# 只在依赖阶段使用 uv，源码变化时复用已安装的生产依赖。
FROM base AS dependencies
COPY --from=ghcr.io/astral-sh/uv:0.11.31 /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project

FROM base AS runtime
ENV APP_ENV=prod \
    PATH="/app/.venv/bin:${PATH}" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

RUN groupadd --gid 10001 app \
    && useradd --uid 10001 --gid app --create-home app \
    && install -d -o app -g app /app/logs

COPY --from=dependencies /app/.venv /app/.venv
COPY pyproject.toml .env.prod .env.test ./
COPY migrations/ ./migrations/
COPY app/ ./app/

USER 10001:10001
EXPOSE 8000

# 存活检查只验证 HTTP 服务，独立于 MySQL 和 Redis。
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "from http.client import HTTPConnection; c = HTTPConnection('127.0.0.1', 8000, timeout=3); c.request('GET', '/health'); raise SystemExit(c.getresponse().status != 200)"]

CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
