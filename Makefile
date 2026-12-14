.PHONY: check lint fmt-check type-check fix fmt sync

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
