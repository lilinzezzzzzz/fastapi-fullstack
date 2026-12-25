"""事务级咨询锁的键协议和调用边界。真实竞争由 PostgreSQL 集成测试覆盖。"""

from unittest.mock import AsyncMock

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker

from libs.database import acquire_transaction_lock, try_acquire_transaction_lock
from libs.database.advisory_lock import _lock_key


def test_lock_keys_use_stable_signed_bigints() -> None:
    # 固定跨版本结果，避免滚动期间新旧进程对同一资源取不同的锁。
    assert _lock_key("qa_publish", "组织:123") == -5953120379574927473
    assert _lock_key("a:b", "c") == 2180985374633404801
    assert _lock_key("a", "b:c") == -8201351087315266546
    assert _lock_key("a", "b") != _lock_key("a ", "b")
    assert -(2**63) <= _lock_key("组" * 64, "键" * 128) < 2**63


@pytest.mark.parametrize(
    ("scope", "resource_key", "field"),
    [
        ("", "key", "scope"),
        ("  ", "key", "scope"),
        ("a" * 65, "key", "scope"),
        ("scope", "", "resource_key"),
        ("scope", "\t", "resource_key"),
        ("scope", "b" * 129, "resource_key"),
    ],
)
def test_lock_keys_validate_both_parts(
    scope: str,
    resource_key: str,
    field: str,
) -> None:
    with pytest.raises(ValueError, match=field):
        _lock_key(scope, resource_key)


@pytest.mark.asyncio
async def test_requires_explicit_transaction_and_rejects_sqlite(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        for lock in (acquire_transaction_lock, try_acquire_transaction_lock):
            with pytest.raises(RuntimeError, match="显式开启事务"):
                await lock(session, scope="a", resource_key="b")
            assert not session.in_transaction()
            await session.execute(text("SELECT 1"))
            with pytest.raises(RuntimeError, match="显式开启事务"):
                await lock(session, scope="a", resource_key="b")
            await session.rollback()
            async with session.begin():
                with pytest.raises(RuntimeError, match="仅支持 PostgreSQL"):
                    await lock(session, scope="a", resource_key="b")


@pytest.mark.asyncio
async def test_sql_errors_propagate_without_ending_caller_transaction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    error = OperationalError("SELECT", {}, RuntimeError("database unavailable"))
    connection = AsyncMock(spec=AsyncConnection)
    connection.execute.side_effect = error
    monkeypatch.setattr(
        "libs.database.advisory_lock._transaction_connection",
        AsyncMock(return_value=connection),
    )
    async with AsyncSession() as session, session.begin():
        for lock in (acquire_transaction_lock, try_acquire_transaction_lock):
            with pytest.raises(OperationalError) as raised:
                await lock(session, scope="a", resource_key="b")
            assert raised.value is error
            assert session.in_transaction()
