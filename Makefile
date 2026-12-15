.PHONY: check lint fmt-check type-check fix fmt sync setup dev db-revision db-upgrade db-current

# 默认执行全部检查，供本地开发和 Git hooks 复用。
check: lint fmt-check type-check

lint:
	uv run --locked ruff check

fmt-check:
	uv run --locked ruff format --check

type-check:
	uv run --locked ty check

# 先修复 lint 问题，再统一格式。
fix:
	uv run --locked ruff check --fix
	uv run --locked ruff format

fmt:
	uv run --locked ruff format

sync:
	uv sync --locked

# 首次克隆后安装开发依赖和本地 Git 钩子。
setup: sync
	uv run --locked prek install

# 除 Python 源码外，只监听当前环境的 TOML 配置。
# 模拟网关移除前缀时使用 UVICORN_ROOT_PATH=/api make dev，Uvicorn 不读取应用的 .env。
dev:
	uv run --locked uvicorn app.main:create_app --factory --reload --reload-dir app \
		--reload-include "env_$${APP_ENV:-local}.toml" --no-access-log

# 用法：make db-revision message="create users"
db-revision:
	@test -n "$$message" || { echo '请通过 message 指定迁移说明'; exit 1; }
	uv run --locked alembic revision --autogenerate -m "$$message"

db-upgrade:
	uv run --locked alembic upgrade head

db-current:
	uv run --locked alembic current
