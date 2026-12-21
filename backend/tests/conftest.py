"""核心应用测试夹具。跨应用的日志、上下文与内存库隔离见上级 conftest.py。"""

import os
import subprocess
import sys
from collections.abc import AsyncGenerator, Generator
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
from pydantic import SecretStr
from redis.asyncio import ConnectionPool, Redis
from sqlalchemy import Table
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def isolate_settings_cache() -> Generator[None, None, None]:
    """只重置已加载的应用配置，不触发其他业务模块导入。"""
    config_module = sys.modules.get("app.config")
    if config_module is not None:
        config_module.reset_settings()
    try:
        yield
    finally:
        # 配置也可能是在当前测试中首次导入的。
        config_module = sys.modules.get("app.config")
        if config_module is not None:
            config_module.reset_settings()


@pytest.fixture(scope="session")
def postgresql_migration_sql() -> str:
    return _migration_sql(PROJECT_ROOT)


def _migration_sql(root: Path) -> str:
    """从迁移历史按需生成 SQL，不读取应用配置或连接数据库。"""
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "alembic",
            "-c",
            str(root / "alembic.ini"),
            "upgrade",
            "head",
            "--sql",
        ],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    return result.stdout


@pytest.fixture
def db_tables() -> list[Table]:
    """默认只安装核心表。需要额外表的测试在局部显式选择。"""
    from app.models import core_tables

    return list(core_tables())


@pytest_asyncio.fixture
async def db_session(
    db_engine: AsyncEngine,
    db_tables: list[Table],
    session_factory: async_sessionmaker[AsyncSession],
) -> async_sessionmaker[AsyncSession]:
    """按测试范围创建表，内存库由 db_engine 在测试结束时统一释放。"""
    from libs.database.base import Base

    async with db_engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all, tables=db_tables)
    return session_factory


@pytest_asyncio.fixture
async def db_session_with_rollback(
    db_engine: AsyncEngine,
    db_session: async_sessionmaker[AsyncSession],
) -> AsyncGenerator[AsyncSession, None]:
    """独立的外层事务在测试结束时回滚，异常退出时也会释放连接。"""
    async with db_engine.connect() as connection:
        await connection.begin()
        try:
            async with db_session(bind=connection) as session:
                yield session
        finally:
            await connection.rollback()


# ==========================================
# 7. Redis Fixtures
# ==========================================


@pytest_asyncio.fixture(scope="function")
async def redis_client() -> AsyncGenerator[Redis, None]:
    """仅使用显式提供的隔离测试目标，不清空调用方的数据库。"""
    url = os.getenv("TEST_REDIS_URL")
    if not url:
        pytest.skip("需要独立 TEST_REDIS_URL")
    pool = ConnectionPool.from_url(url, encoding="utf-8", decode_responses=True)
    try:
        async with Redis(connection_pool=pool) as client:
            await client.ping()
            yield client
    finally:
        await pool.disconnect()


@pytest_asyncio.fixture(scope="function")
async def mock_redis() -> AsyncGenerator[MagicMock, None]:
    """
    提供 Mock Redis 客户端。

    适用于不需要真实 Redis 的单元测试。
    """
    mock = MagicMock(spec=Redis)
    mock.get = AsyncMock(return_value=None)
    mock.set = AsyncMock(return_value=True)
    mock.delete = AsyncMock(return_value=1)
    mock.exists = AsyncMock(return_value=False)
    mock.expire = AsyncMock(return_value=True)
    mock.ttl = AsyncMock(return_value=-1)
    mock.incr = AsyncMock(return_value=1)
    mock.decr = AsyncMock(return_value=1)
    mock.keys = AsyncMock(return_value=[])
    mock.flushdb = AsyncMock()
    mock.ping = AsyncMock(return_value=True)
    mock.aclose = AsyncMock()

    yield mock


# ==========================================
# 9. 通用测试数据 Fixtures
# ==========================================


@pytest.fixture
def sample_user_data() -> dict[str, Any]:
    """提供测试用的用户数据"""
    return {
        "username": "testuser",
        "email": "test@example.com",
        "password": "TestPassword123!",
    }


@pytest.fixture
def sample_users_data() -> list[dict[str, Any]]:
    """提供批量测试用户数据"""
    return [
        {"username": f"user_{i}", "email": f"user_{i}@example.com"} for i in range(5)
    ]


# ==========================================
# 10. 工具函数 Fixtures
# ==========================================


@pytest.fixture
def freeze_time():
    """
    冻结时间的 fixture。

    用于测试时间相关的功能。
    """
    frozen_time = datetime(2024, 1, 1, 12, 0, 0, tzinfo=UTC)

    with patch("datetime.datetime") as mock_dt:
        mock_dt.utcnow.return_value = frozen_time.replace(tzinfo=None)
        mock_dt.now.return_value = frozen_time
        mock_dt.side_effect = lambda *args, **kwargs: (
            datetime(*args, **kwargs) if args else frozen_time
        )
        yield frozen_time


# ==========================================
# 11. 模块导入 Helper
# ==========================================


@pytest.fixture(scope="session")
def import_modules():
    """
    预加载常用模块的 fixture。

    在 session 开始时预加载，加速后续测试。
    """
    # 预加载常用的包
    import orjson

    return {
        "orjson": orjson,
    }


# ==========================================
# 12. 日志 Mock Fixture
# ==========================================


@pytest.fixture
def logger_mock(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """按需替换 logger 的实际目标，不替换模块或已导入的代理。"""
    import libs.logger as logger_module

    logger = MagicMock()
    monkeypatch.setattr(logger_module, "_logger", logger)
    return logger


# ==========================================
# 13. 配置 Mock Fixture
# ==========================================


@pytest.fixture
def mock_config():
    """
    提供 Mock 配置对象的 fixture。

    可以自定义配置值进行测试。
    """
    config = MagicMock()
    config.debug = True
    config.app = SimpleNamespace(name="sample", environment="test")
    config.secrets = SimpleNamespace(jwt_secret=SecretStr("test-secret"))
    config.auth = SimpleNamespace(
        jwt=SimpleNamespace(algorithm="HS256"),
        access_token=SimpleNamespace(expire_seconds=3600),
    )
    config.db = SimpleNamespace(echo=False)

    return config


# ==========================================
# 14. Clean Up
# ==========================================


@pytest.fixture(autouse=True)
def cleanup_after_test() -> Generator[None, None, None]:
    """
    自动清理 fixture，在每个测试后执行。

    用于清理测试过程中可能产生的全局状态。
    """
    yield

    # 仅清理当前进程已使用的资源，不为清理而导入业务模块。
    for module_name, reset_name in (
        ("app.infra.database", "reset_async_db"),
        ("app.infra.redis", "reset_async_redis"),
    ):
        module = sys.modules.get(module_name)
        if module is not None:
            getattr(module, reset_name)()
