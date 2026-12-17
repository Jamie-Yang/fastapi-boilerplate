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
COPY pyproject.toml ./
COPY migrations/ ./migrations/
COPY app/ ./app/
COPY scripts/healthcheck.py ./scripts/healthcheck.py

USER 10001:10001
EXPOSE 8000

# 使用应用配置的服务前缀探测存活状态，独立于 MySQL 和 Redis。
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-m", "scripts.healthcheck"]

CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
