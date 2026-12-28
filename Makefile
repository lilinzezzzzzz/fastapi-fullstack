BACKEND := ./scripts/backend
DEV_DEPS := --locked --all-extras --group dev
RUN := $(BACKEND) run $(DEV_DEPS)
API := $(RUN) uvicorn entrypoints.api:app --lifespan on --host 127.0.0.1 --port 8000 --log-config entrypoints/uvicorn_logging.json --no-access-log
CORE_TESTS := tests/api tests/config tests/infra tests/lifecycle tests/logger tests/middlewares \
              tests/orm tests/security tests/services tests/tracing $(patsubst backend/%,%,$(wildcard backend/tests/test*.py)) tests/architecture

.PHONY: help install dev run test test-core lint lint-fix format format-check typecheck check db-current db-check db-upgrade

help: ## 显示开发命令
	@awk -F ':.*## ' '/^[a-z-]+:.*## / {printf "  %-16s %s\n", $$1, $$2}' Makefile

install: ## 同步完整开发依赖
	$(BACKEND) sync $(DEV_DEPS)

dev: ## 启动 API（热重载）
	$(API) --reload

run: ## 启动 API（无热重载）
	$(API)

test: ## 非集成测试，可传 ARGS="tests/api -x"
	$(RUN) python -m pytest -m "not integration" $(ARGS)

test-core: ## 核心非集成测试，仅需 dev 组
	$(BACKEND) run --locked --group dev python -m pytest -m "not integration" $(CORE_TESTS)

lint: ## 检查 Ruff 规则
	$(RUN) ruff check .

lint-fix: ## 用 Ruff 修复可自动处理的问题（写入文件）
	$(RUN) ruff check --fix .

format: ## 用 Ruff 格式化（写入文件）
	$(RUN) ruff format .

format-check: ## 检查 Ruff 格式
	$(RUN) ruff format --check .

typecheck: ## 使用 Pyright 检查后端类型
	$(RUN) pyright

check: lint format-check typecheck ## 静态检查，不修改源码

db-current: ## 查看当前数据库版本
	$(RUN) alembic current

db-check: ## 检查数据库与模型的差异
	$(RUN) alembic check

db-upgrade: ## 将配置指向的数据库升级到 head（写库）
	$(RUN) alembic upgrade head
