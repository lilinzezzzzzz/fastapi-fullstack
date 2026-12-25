"""同一 PostgreSQL 数据库内按业务资源互斥，事务由调用方管理。"""

from hashlib import sha256

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession
from sqlalchemy.orm import SessionTransactionOrigin

# PostgreSQL 允许在只读事务中获取本机咨询锁。先过滤掉只读事务，避免等待或持有错误的锁。
_WRITABLE = " WHERE NOT CAST(current_setting('transaction_read_only') AS BOOLEAN)"
_WAIT = text("SELECT pg_advisory_xact_lock(CAST(:key AS BIGINT))" + _WRITABLE)
_TRY = text("SELECT pg_try_advisory_xact_lock(CAST(:key AS BIGINT))" + _WRITABLE)


def _lock_key(scope: str, resource_key: str) -> int:
    for name, value, limit in (
        ("scope", scope, 64),
        ("resource_key", resource_key, 128),
    ):
        if not isinstance(value, str) or not value.strip() or len(value) > limit:
            raise ValueError(f"{name} 必须为非空白字符串，长度不能超过 {limit} 个字符")

    # 键编码是所有进程共享的协议。按字节标明边界，避免分隔符造成歧义。
    prefix = scope.encode("utf-8")
    identity = len(prefix).to_bytes(2, "big") + prefix + resource_key.encode("utf-8")
    return int.from_bytes(sha256(identity).digest()[:8], "big", signed=True)


async def _transaction_connection(session: AsyncSession) -> AsyncConnection:
    transaction = session.sync_session.get_transaction()
    if transaction is None or transaction.origin is not SessionTransactionOrigin.BEGIN:
        raise RuntimeError("事务级咨询锁需要调用方显式开启事务")
    if session.get_bind().dialect.name != "postgresql":
        raise RuntimeError("事务级咨询锁仅支持 PostgreSQL")
    # 即使 session.begin() 成功，驱动自动提交也会让锁在本条语句结束时失效。
    connection = await session.connection()
    dbapi = (await connection.get_raw_connection()).dbapi_connection
    if dbapi is None or connection.dialect.detect_autocommit_setting(dbapi):
        raise RuntimeError("事务级咨询锁需要关闭数据库自动提交")
    return connection


async def _acquire(session: AsyncSession, key: int, *, wait: bool) -> bool:
    connection = await _transaction_connection(session)
    result = await connection.execute(_WAIT if wait else _TRY, {"key": key})
    # WAIT 成功返回一行 void，只有只读事务才没有结果行。
    row = result.one_or_none()
    if row is None:
        raise RuntimeError("只读事务不能获取事务级咨询锁")
    if wait:
        return True
    acquired = row[0]
    if not isinstance(acquired, bool):
        raise RuntimeError("PostgreSQL 咨询锁返回值必须为布尔值")
    return acquired


async def acquire_transaction_lock(
    session: AsyncSession,
    *,
    scope: str,
    resource_key: str,
) -> None:
    """等待事务级排他锁，等待上限由调用方的 PostgreSQL 超时配置决定。

    在主库显式开启可写事务，先加锁，再用同一个 session 执行业务读写。
    键无效抛出 ValueError，事务或方言不符抛出 RuntimeError，数据库错误原样传播。
    """
    await _acquire(session, _lock_key(scope, resource_key), wait=True)


async def try_acquire_transaction_lock(
    session: AsyncSession,
    *,
    scope: str,
    resource_key: str,
) -> bool:
    """立即尝试获取同一事务级排他锁，仅锁竞争返回 False，调用方可继续使用事务。

    参数、事务要求和异常约定与 acquire_transaction_lock 相同。
    """
    return await _acquire(session, _lock_key(scope, resource_key), wait=False)
