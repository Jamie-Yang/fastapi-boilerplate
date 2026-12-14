.PHONY: check lint fmt-check type-check fix fmt sync setup dev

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

dev:
	uv run --locked uvicorn app.main:create_app --factory --reload --reload-dir app --no-access-log
