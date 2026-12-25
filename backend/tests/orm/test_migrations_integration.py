"""只操作测试自身创建的 PostgreSQL 容器，永不使用工作区的数据库配置。"""

import asyncio
import os
import shutil
import subprocess
import sys
import tomllib
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import (
    Column,
    Connection,
    MetaData,
    String,
    event,
    inspect,
    select,
    text,
)
from sqlalchemy.engine import URL
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from app import models
from app.dao.user import UserDao
from app.infra.database import connection as database_module
from app.models import User
from libs.database import acquire_transaction_lock, try_acquire_transaction_lock
from libs.database.audit import AuditActor
from tests.orm.json_cache import assert_json_cache_isolation

pytestmark = pytest.mark.integration
PROJECT_ROOT = Path(__file__).resolve().parents[2]
COLUMN_REVISION = "test_add_column"
COLUMN_NAME = "migration_test_note"


def run_alembic(
    project: Path,
    *args: str,
    config_path: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env.pop("APP_ENV", None)
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "alembic",
            "-c",
            str(config_path or project / "alembic.ini"),
            *args,
        ],
        cwd=PROJECT_ROOT,
        env=env,
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )


@pytest_asyncio.fixture
async def postgres_engine(
    postgres_project: Path, postgres_endpoint: tuple[int, str]
) -> AsyncGenerator[AsyncEngine]:
    config = tomllib.loads(
        (postgres_project / "configs/app.toml").read_text(encoding="utf-8"),
    )["db"]
    engine = create_async_engine(
        URL.create(
            "postgresql+asyncpg",
            username=config["username"],
            password=postgres_endpoint[1],
            host=config["host"],
            port=config["port"],
            database=config["database"],
        ),
    )
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.fixture
def model_metadata() -> MetaData:
    """只复制应用注册模型，避免其他测试在共享 Base 上注册的表混入期望结构。"""
    return models.core_metadata()


@pytest_asyncio.fixture
async def orm_engine(
    postgres_engine: AsyncEngine,
) -> AsyncGenerator[AsyncEngine]:
    """在同一个一次性容器中另建数据库，独立构造 ORM 的期望结构。"""
    async with postgres_engine.connect() as connection:
        await connection.execution_options(isolation_level="AUTOCOMMIT")
        await connection.execute(text("CREATE DATABASE orm_expected"))
    engine = create_async_engine(postgres_engine.url.set(database="orm_expected"))
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.fixture
def column_migration(postgres_project: Path) -> tuple[Path, str]:
    """在当前 head 后追加测试专用增量，不修改仓库的实际迁移历史。"""
    migration_dir = postgres_project / "migrations"
    config_path = postgres_project / "alembic.ini"
    config_path.write_text(
        "[alembic]\nscript_location = %(here)s/migrations\n"
        f"prepend_sys_path = {PROJECT_ROOT}\npath_separator = os\n",
        encoding="utf-8",
    )
    scripts = ScriptDirectory.from_config(Config(str(config_path)))
    parent_revision = scripts.get_current_head()
    assert parent_revision is not None
    (migration_dir / "versions" / "test_add_column.py").write_text(
        "import sqlalchemy as sa\n"
        "from alembic import context, op\n\n"
        f"revision = {COLUMN_REVISION!r}\n"
        f"down_revision = {parent_revision!r}\n\n"
        "def upgrade():\n"
        "    op.add_column(\n"
        "        'user',\n"
        f"        sa.Column({COLUMN_NAME!r}, sa.String(50), nullable=True),\n"
        "    )\n"
        "    failure = context.get_x_argument(as_dictionary=True).get('fail')\n"
        "    if failure == 'upgrade':\n"
        "        raise RuntimeError('injected upgrade failure')\n\n"
        "def downgrade():\n"
        f"    op.drop_column('user', {COLUMN_NAME!r})\n"
        "    failure = context.get_x_argument(as_dictionary=True).get('fail')\n"
        "    if failure == 'downgrade':\n"
        "        raise RuntimeError('injected downgrade failure')\n",
        encoding="utf-8",
    )
    return config_path, parent_revision


def assert_current_head(project: Path, config_path: Path | None = None) -> None:
    scripts = ScriptDirectory.from_config(
        Config(str(config_path or PROJECT_ROOT / "alembic.ini")),
    )
    head = scripts.get_current_head()
    assert head is not None
    result = run_alembic(project, "current", config_path=config_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"{head} (head)" in result.stdout


def schema_snapshot(connection: Connection) -> dict[str, Any]:
    """反射数据库中的最终结构；列的物理顺序不影响 ORM contract。"""
    inspector = inspect(connection)
    result = {}
    for table_name in inspector.get_table_names():
        if table_name == "alembic_version":
            continue
        columns = {}
        for column in inspector.get_columns(table_name):
            definition = dict(column)
            name = definition.pop("name")
            definition["type"] = str(column["type"].compile(dialect=connection.dialect))
            columns[name] = definition
        result[table_name] = {
            "columns": columns,
            "primary_key": inspector.get_pk_constraint(table_name),
            "unique_constraints": sorted(
                inspector.get_unique_constraints(table_name),
                key=lambda item: item["name"] or "",
            ),
            "check_constraints": sorted(
                inspector.get_check_constraints(table_name),
                key=lambda item: (item["name"] or "", item["sqltext"]),
            ),
            "foreign_keys": sorted(
                inspector.get_foreign_keys(table_name),
                key=lambda item: item["name"] or "",
            ),
            "indexes": sorted(
                inspector.get_indexes(table_name),
                key=lambda item: item["name"] or "",
            ),
            "comment": inspector.get_table_comment(table_name),
        }
    return result


async def read_schema(engine: AsyncEngine) -> dict[str, Any]:
    async with engine.connect() as connection:
        return await connection.run_sync(schema_snapshot)


async def assert_schema_matches_orm(
    migrated_engine: AsyncEngine,
    expected_engine: AsyncEngine,
    metadata: MetaData,
) -> None:
    async with expected_engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
    expected = await read_schema(expected_engine)
    actual = await read_schema(migrated_engine)
    assert actual.keys() == expected.keys()
    for table_name in expected:
        assert actual[table_name] == expected[table_name], table_name


async def insert_test_user(engine: AsyncEngine) -> None:
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    dao = UserDao(session_provider=sessions)
    user = User.create(
        username="migration-test",
        account="migration-test",
        phone="13800000000",
        audit_actor=AuditActor.system(),
    )
    await dao.insert(user, audit_actor=AuditActor.system())


async def read_users(engine: AsyncEngine) -> list[dict[str, Any]]:
    async with engine.connect() as connection:
        result = await connection.execute(select(User.__table__).order_by(User.id))
        return [dict(row) for row in result.mappings()]


async def current_revision(engine: AsyncEngine) -> str | None:
    async with engine.connect() as connection:
        return await connection.scalar(text("SELECT version_num FROM alembic_version"))


async def execute_offline_sql(engine: AsyncEngine, sql: str) -> None:
    """使用当前连接的 asyncpg 驱动执行包含多语句事务的离线 SQL。"""
    async with engine.connect() as connection:
        raw = await connection.get_raw_connection()
        driver = raw.driver_connection
        assert driver is not None
        await driver.execute(sql)


@pytest.mark.asyncio
async def test_upgrade_preserves_data_and_detects_drift(
    postgres_project: Path,
    postgres_engine: AsyncEngine,
    orm_engine: AsyncEngine,
    model_metadata: MetaData,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(database_module, "_engine", postgres_engine)
    with pytest.raises(RuntimeError, match="alembic upgrade head"):
        await database_module.check_database_revision()
    result = run_alembic(postgres_project, "upgrade", "head")
    assert result.returncode == 0, result.stdout + result.stderr
    await database_module.check_database_revision()
    result = run_alembic(postgres_project, "check")
    assert result.returncode == 0, result.stdout + result.stderr
    assert_current_head(postgres_project)
    await assert_schema_matches_orm(postgres_engine, orm_engine, model_metadata)

    sessions = async_sessionmaker(postgres_engine, expire_on_commit=False)
    dao = UserDao(session_provider=sessions)
    user = User.create(
        username="migration-test",
        account="migration-test",
        phone="13800000000",
        audit_actor=AuditActor.system(),
    )
    await dao.insert(user, audit_actor=AuditActor.system())
    result = run_alembic(postgres_project, "upgrade", "head")
    assert result.returncode == 0, result.stdout + result.stderr
    saved = await dao.fetch_one(dao.select_stmt().where(User.id == user.id))
    assert saved is not None
    assert saved.username == "migration-test"

    async with postgres_engine.begin() as connection:
        await connection.execute(
            text('CREATE INDEX unexpected_user_idx ON "user" (phone)')
        )
    result = run_alembic(postgres_project, "check")
    assert result.returncode != 0
    assert "unexpected_user_idx" in result.stdout + result.stderr
    async with postgres_engine.begin() as connection:
        await connection.execute(
            text("DROP INDEX unexpected_user_idx"),
        )

    result = run_alembic(postgres_project, "downgrade", "base")
    assert result.returncode == 0, result.stdout + result.stderr
    async with postgres_engine.connect() as connection:
        tables = await connection.run_sync(lambda conn: inspect(conn).get_table_names())
        assert tables == ["alembic_version"]
        assert (
            await connection.execute(text("SELECT * FROM alembic_version"))
        ).all() == []
    result = run_alembic(postgres_project, "upgrade", "head")
    assert result.returncode == 0, result.stdout + result.stderr
    result = run_alembic(postgres_project, "check")
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.asyncio
async def test_offline_sql_builds_a_database_at_head(
    postgres_project: Path,
    postgres_engine: AsyncEngine,
    orm_engine: AsyncEngine,
    model_metadata: MetaData,
) -> None:
    result = run_alembic(postgres_project, "upgrade", "head", "--sql")
    assert result.returncode == 0, result.stdout + result.stderr
    await execute_offline_sql(postgres_engine, result.stdout)
    result = run_alembic(postgres_project, "check")
    assert result.returncode == 0, result.stdout + result.stderr
    assert_current_head(postgres_project)
    await assert_schema_matches_orm(postgres_engine, orm_engine, model_metadata)


@pytest.mark.asyncio
async def test_cross_revision_upgrade_and_downgrade_preserve_existing_data(
    postgres_project: Path,
    postgres_engine: AsyncEngine,
    orm_engine: AsyncEngine,
    model_metadata: MetaData,
    column_migration: tuple[Path, str],
) -> None:
    config_path, parent_revision = column_migration
    result = run_alembic(
        postgres_project,
        "upgrade",
        parent_revision,
        config_path=config_path,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    await insert_test_user(postgres_engine)
    original_rows = await read_users(postgres_engine)
    original_schema = await read_schema(postgres_engine)
    assert len(original_rows) == 1

    result = run_alembic(postgres_project, "upgrade", "head", config_path=config_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert_current_head(postgres_project, config_path)
    assert await read_users(postgres_engine) == original_rows
    model_metadata.tables["user"].append_column(Column(COLUMN_NAME, String(50)))
    await assert_schema_matches_orm(postgres_engine, orm_engine, model_metadata)

    result = run_alembic(
        postgres_project,
        "downgrade",
        parent_revision,
        config_path=config_path,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert await current_revision(postgres_engine) == parent_revision
    assert await read_schema(postgres_engine) == original_schema
    assert await read_users(postgres_engine) == original_rows

    result = run_alembic(postgres_project, "upgrade", "head", config_path=config_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert_current_head(postgres_project, config_path)
    assert await read_users(postgres_engine) == original_rows
    await assert_schema_matches_orm(postgres_engine, orm_engine, model_metadata)


@pytest.mark.asyncio
async def test_incremental_sql_export_matches_final_orm_schema(
    postgres_project: Path,
    postgres_engine: AsyncEngine,
    orm_engine: AsyncEngine,
    model_metadata: MetaData,
    column_migration: tuple[Path, str],
) -> None:
    config_path, _ = column_migration
    result = run_alembic(
        postgres_project,
        "upgrade",
        "head",
        "--sql",
        config_path=config_path,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert f'ALTER TABLE "user" ADD COLUMN {COLUMN_NAME}' in result.stdout
    await execute_offline_sql(postgres_engine, result.stdout)

    assert_current_head(postgres_project, config_path)
    model_metadata.tables["user"].append_column(Column(COLUMN_NAME, String(50)))
    await assert_schema_matches_orm(postgres_engine, orm_engine, model_metadata)


@pytest.mark.asyncio
async def test_failed_upgrade_rolls_back_schema_version_and_data(
    postgres_project: Path,
    postgres_engine: AsyncEngine,
    column_migration: tuple[Path, str],
) -> None:
    config_path, parent_revision = column_migration
    result = run_alembic(
        postgres_project,
        "upgrade",
        parent_revision,
        config_path=config_path,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    await insert_test_user(postgres_engine)
    original_rows = await read_users(postgres_engine)
    original_schema = await read_schema(postgres_engine)
    assert len(original_rows) == 1

    # 故障发生在 ADD COLUMN 已执行、Alembic 版本登记尚未提交时。
    result = run_alembic(
        postgres_project,
        "-x",
        "fail=upgrade",
        "upgrade",
        "head",
        config_path=config_path,
    )
    assert result.returncode != 0
    assert "injected upgrade failure" in result.stdout + result.stderr
    assert await current_revision(postgres_engine) == parent_revision
    assert await read_schema(postgres_engine) == original_schema
    assert await read_users(postgres_engine) == original_rows

    result = run_alembic(postgres_project, "upgrade", "head", config_path=config_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert_current_head(postgres_project, config_path)
    assert COLUMN_NAME in (await read_schema(postgres_engine))["user"]["columns"]
    assert await read_users(postgres_engine) == original_rows


@pytest.mark.asyncio
async def test_failed_downgrade_restores_dropped_column_and_data(
    postgres_project: Path,
    postgres_engine: AsyncEngine,
    column_migration: tuple[Path, str],
) -> None:
    config_path, parent_revision = column_migration
    result = run_alembic(postgres_project, "upgrade", "head", config_path=config_path)
    assert result.returncode == 0, result.stdout + result.stderr
    await insert_test_user(postgres_engine)
    async with postgres_engine.begin() as connection:
        await connection.execute(
            text(f'UPDATE "user" SET {COLUMN_NAME} = :note'),
            {"note": "must survive a failed downgrade"},
        )
    original_rows = await read_users(postgres_engine)
    original_schema = await read_schema(postgres_engine)
    assert len(original_rows) == 1

    # DROP COLUMN 后失败，既要恢复列定义，也要恢复该列中已经写入的值。
    result = run_alembic(
        postgres_project,
        "-x",
        "fail=downgrade",
        "downgrade",
        parent_revision,
        config_path=config_path,
    )
    assert result.returncode != 0
    assert "injected downgrade failure" in result.stdout + result.stderr
    assert await current_revision(postgres_engine) == COLUMN_REVISION
    assert await read_schema(postgres_engine) == original_schema
    assert await read_users(postgres_engine) == original_rows
    async with postgres_engine.connect() as connection:
        assert (
            await connection.scalar(
                text(f'SELECT {COLUMN_NAME} FROM "user"'),
            )
            == "must survive a failed downgrade"
        )

    result = run_alembic(
        postgres_project,
        "downgrade",
        parent_revision,
        config_path=config_path,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert await current_revision(postgres_engine) == parent_revision
    assert COLUMN_NAME not in (await read_schema(postgres_engine))["user"]["columns"]
    assert await read_users(postgres_engine) == original_rows


def test_autogenerate_freezes_json_types_and_renders_new_revisions(
    postgres_project: Path,
) -> None:
    project = postgres_project / "sample"
    migration_dir = project / "migrations"
    (migration_dir / "versions").mkdir(parents=True)
    shutil.copyfile(
        PROJECT_ROOT / "migrations/script.py.mako", migration_dir / "script.py.mako"
    )
    env = (PROJECT_ROOT / "migrations/env.py").read_text()
    (migration_dir / "env.py").write_text(
        env.replace(
            "migrate_application(core_metadata(), load)",
            """from sqlalchemy import Column, Table
from libs.database import JSONType
metadata = core_metadata()
Table("sample", metadata, Column("payload", JSONType()))
migrate_application(metadata, load)""",
        )
    )
    shutil.copytree(postgres_project / "configs", project / "configs")
    shutil.copyfile(postgres_project / ".secrets", project / ".secrets")
    config_path = project / "alembic.ini"
    config_path.write_text(
        "[alembic]\nscript_location = %(here)s/migrations\n"
        f"prepend_sys_path = {PROJECT_ROOT}\npath_separator = os\n",
        encoding="utf-8",
    )
    # 不配置 fileConfig 的日志段；程序化测试仍需允许最小 Alembic 配置。
    result = run_alembic(
        postgres_project,
        "revision",
        "--autogenerate",
        "--rev-id",
        "test_initial",
        "-m",
        "test schema",
        config_path=config_path,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    generated = next((migration_dir / "versions").glob("*.py")).read_text(
        encoding="utf-8",
    )
    assert "postgresql.JSONB(" in generated
    assert "libs.database" not in generated
    assert "pkg.database" not in generated
    assert "app.models" not in generated
    result = run_alembic(postgres_project, "upgrade", "head", config_path=config_path)
    assert result.returncode == 0, result.stdout + result.stderr
    result = run_alembic(postgres_project, "check", config_path=config_path)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.asyncio
async def test_postgresql_json_cache_isolation(postgres_engine: AsyncEngine) -> None:
    await assert_json_cache_isolation(postgres_engine)


@pytest.mark.asyncio
async def test_advisory_lock_rejects_driver_autocommit(
    postgres_engine: AsyncEngine,
) -> None:
    engine = postgres_engine.execution_options(isolation_level="AUTOCOMMIT")
    async with async_sessionmaker(engine).begin() as session:
        for lock in (acquire_transaction_lock, try_acquire_transaction_lock):
            with pytest.raises(RuntimeError, match="自动提交"):
                await lock(session, scope="test", resource_key="one")


@pytest.mark.asyncio
async def test_advisory_lock_rejects_read_only_before_locking(
    postgres_engine: AsyncEngine,
) -> None:
    """只读事务不能取得空闲锁，也不能把只读错误误报为锁竞争。"""
    sessions = async_sessionmaker(postgres_engine)
    async with sessions.begin() as reader, sessions.begin() as writer:
        await reader.execute(text("SET TRANSACTION READ ONLY"))
        await reader.execute(text("SET LOCAL lock_timeout = '1s'"))
        for lock in (acquire_transaction_lock, try_acquire_transaction_lock):
            key = lock.__name__
            with pytest.raises(RuntimeError, match="只读事务"):
                await lock(reader, scope="test", resource_key=key)
            assert await try_acquire_transaction_lock(
                writer,
                scope="test",
                resource_key=key,
            )
            with pytest.raises(RuntimeError, match="只读事务"):
                await lock(reader, scope="test", resource_key=key)
        assert await reader.scalar(text("SHOW transaction_read_only")) == "on"


@pytest.mark.asyncio
async def test_advisory_lock_savepoint_lifetime(postgres_engine: AsyncEngine) -> None:
    """回滚保存点只释放其后取得的锁，正常退出保存点则保留到外层事务结束。"""
    sessions = async_sessionmaker(postgres_engine)
    async with sessions() as owner, sessions.begin() as contender:

        async def contender_can_lock(key: str) -> bool:
            return await try_acquire_transaction_lock(
                contender,
                scope="test",
                resource_key=key,
            )

        async with owner.begin():
            await acquire_transaction_lock(owner, scope="test", resource_key="outer")
            async with owner.begin_nested() as savepoint:
                await acquire_transaction_lock(
                    owner,
                    scope="test",
                    resource_key="inner",
                )
                assert not await contender_can_lock("inner")
                await savepoint.rollback()
            assert await contender_can_lock("inner")
            async with owner.begin_nested():
                assert await try_acquire_transaction_lock(
                    owner,
                    scope="test",
                    resource_key="kept",
                )
            assert not await contender_can_lock("outer")
            assert not await contender_can_lock("kept")
        assert await contender_can_lock("outer")
        assert await contender_can_lock("kept")


@pytest.mark.asyncio
async def test_advisory_lock_wait_timeout_propagates(
    postgres_engine: AsyncEngine,
) -> None:
    """WAIT 尊重事务本地超时。竞争方回滚后可重用会话，持有方仍然持锁。"""
    sessions = async_sessionmaker(postgres_engine)
    async with sessions() as owner, sessions() as contender, asyncio.timeout(10):
        async with owner.begin():
            await acquire_transaction_lock(owner, scope="test", resource_key="one")
            with pytest.raises(DBAPIError) as error:
                async with contender.begin():
                    await contender.execute(text("SET LOCAL lock_timeout = '100ms'"))
                    await acquire_transaction_lock(
                        contender,
                        scope="test",
                        resource_key="one",
                    )
            assert getattr(error.value.orig, "sqlstate", None) == "55P03"
            async with contender.begin():
                assert not await try_acquire_transaction_lock(
                    contender,
                    scope="test",
                    resource_key="one",
                )
        async with contender.begin():
            assert await try_acquire_transaction_lock(
                contender,
                scope="test",
                resource_key="one",
            )


@pytest.mark.asyncio
async def test_advisory_lock_try_contention_keeps_transaction_usable(
    postgres_engine: AsyncEngine,
) -> None:
    """无需迁移或建表，竞争失败保留调用方的事务和原有设置。"""
    sessions = async_sessionmaker(postgres_engine)
    async with sessions.begin() as owner, sessions.begin() as contender:
        await acquire_transaction_lock(owner, scope="test", resource_key="one")
        await contender.execute(text("SET LOCAL lock_timeout = '2s'"))
        assert not await try_acquire_transaction_lock(
            contender,
            scope="test",
            resource_key="one",
        )
        assert await contender.scalar(text("SHOW lock_timeout")) == "2s"
        assert await try_acquire_transaction_lock(
            contender,
            scope="other",
            resource_key="one",
        )
        assert await try_acquire_transaction_lock(
            contender,
            scope="test",
            resource_key="two",
        )
        assert not await try_acquire_transaction_lock(
            owner,
            scope="test",
            resource_key="two",
        )


@pytest.mark.asyncio
async def test_advisory_lock_waits_for_owner(postgres_engine: AsyncEngine) -> None:
    """由 PostgreSQL 确认阻塞关系，再释放持有方，避免以调度延迟推断等待。"""
    sessions = async_sessionmaker(postgres_engine)
    async with sessions() as owner, sessions.begin() as contender:
        async with asyncio.timeout(10), asyncio.TaskGroup() as group:
            async with owner.begin():
                await acquire_transaction_lock(owner, scope="test", resource_key="one")
                pid = await contender.scalar(text("SELECT pg_backend_pid()"))
                waiter = group.create_task(
                    acquire_transaction_lock(
                        contender,
                        scope="test",
                        resource_key="one",
                    )
                )
                while not await owner.scalar(
                    text("SELECT pg_backend_pid() = ANY(pg_blocking_pids(:pid))"),
                    {"pid": pid},
                ):
                    await asyncio.sleep(0.02)
            await waiter
        async with owner.begin():
            assert not await try_acquire_transaction_lock(
                owner,
                scope="test",
                resource_key="one",
            )


@pytest.mark.asyncio
@pytest.mark.parametrize("finish", ["commit", "rollback"])
async def test_application_transaction_lock_releases_before_session_and_pool_close(
    postgres_engine: AsyncEngine,
    monkeypatch: pytest.MonkeyPatch,
    finish: str,
) -> None:
    """事务结束应立即释放咨询锁，无须等待 session 或连接池关闭。"""
    observer_engine = create_async_engine(postgres_engine.url)
    owner_sessions = async_sessionmaker(postgres_engine, expire_on_commit=False)
    contender_sessions = async_sessionmaker(observer_engine, expire_on_commit=False)
    monkeypatch.setattr(database_module, "_engine", postgres_engine)
    monkeypatch.setattr(database_module, "_read_engine", None)
    monkeypatch.setattr(database_module, "_session_maker", owner_sessions)
    monkeypatch.setattr(database_module, "_read_session_maker", None)
    events: list[str] = []

    def disposed(_engine) -> None:
        events.append("pool_disposed")

    event.listen(postgres_engine.sync_engine, "engine_disposed", disposed)
    try:
        async with database_module.get_session() as owner:
            await owner.begin()
            await acquire_transaction_lock(
                owner,
                scope="lifecycle",
                resource_key="one",
            )
            pid = await owner.scalar(text("SELECT pg_backend_pid()"))
            connection = await owner.connection()
            raw = (await connection.get_raw_connection()).driver_connection
            assert raw is not None
            async with contender_sessions() as contender:
                await contender.begin()
                assert not await try_acquire_transaction_lock(
                    contender,
                    scope="lifecycle",
                    resource_key="one",
                )
                await getattr(owner, finish)()
                assert await try_acquire_transaction_lock(
                    contender,
                    scope="lifecycle",
                    resource_key="one",
                )
                await contender.rollback()
            events.append("transaction_lock_released")
            assert database_module._engine is postgres_engine
            assert not raw.is_closed()
        events.append("session_closed")
        assert connection.closed
        await database_module.close_async_db()
        assert events == [
            "transaction_lock_released",
            "session_closed",
            "pool_disposed",
        ]
        assert database_module._engine is None
        assert raw.is_closed()
        async with observer_engine.connect() as observer:
            async with asyncio.timeout(5):
                while True:
                    count = await observer.scalar(
                        text("SELECT count(*) FROM pg_stat_activity WHERE pid = :pid"),
                        {"pid": pid},
                    )
                    await observer.rollback()
                    if count == 0:
                        break
                    await asyncio.sleep(0.02)
    finally:
        await database_module.close_async_db()
        event.remove(postgres_engine.sync_engine, "engine_disposed", disposed)
        await observer_engine.dispose()


@pytest.mark.asyncio
async def test_separate_application_history(
    postgres_project: Path,
    postgres_engine: AsyncEngine,
    orm_engine: AsyncEngine,
) -> None:
    """同一结构、不同历史，双向拒绝错库且保留样本。"""
    root = postgres_project / "foreign"
    root.mkdir()
    for directory in ("configs", "migrations"):
        shutil.copytree(postgres_project / directory, root / directory)
    for filename in ("alembic.ini", ".secrets"):
        shutil.copyfile(postgres_project / filename, root / filename)
    for revision in (root / "migrations/versions").glob("*.py"):
        revision.write_text(revision.read_text().replace("core_000", "foreign_000"))
    metadata = models.core_metadata()
    for args in (("upgrade", "head"), ("upgrade", "head"), ("check",)):
        result = run_alembic(root, *args)
        assert result.returncode == 0, result.stderr
    scripts = ScriptDirectory.from_config(Config(str(root / "alembic.ini")))
    assert scripts.get_bases() == ["foreign_0001"]
    assert len(scripts.get_heads()) == 1
    head = scripts.get_current_head()
    assert await current_revision(postgres_engine) == head
    await assert_schema_matches_orm(postgres_engine, orm_engine, metadata)
    before_wrong_upgrade = await read_schema(postgres_engine)
    await insert_test_user(postgres_engine)
    users = await read_users(postgres_engine)
    wrong = run_alembic(postgres_project, "upgrade", "head")
    assert await read_users(postgres_engine) == users
    assert wrong.returncode != 0 and "does not belong" in wrong.stdout + wrong.stderr
    assert await read_schema(postgres_engine) == before_wrong_upgrade
    assert await current_revision(postgres_engine) == head
    async with postgres_engine.connect() as connection:
        await connection.run_sync(
            database_module._check_database_revision, root / "migrations"
        )
        with pytest.raises(RuntimeError, match="not current"):
            await connection.run_sync(database_module._check_database_revision)

    async with postgres_engine.begin() as connection:
        await connection.execute(
            text('CREATE INDEX unexpected_user_idx ON "user" (phone)')
        )
    drift = run_alembic(root, "check")
    assert (
        drift.returncode != 0 and "unexpected_user_idx" in drift.stdout + drift.stderr
    )
    result = run_alembic(root, "downgrade", "base")
    assert result.returncode == 0, result.stderr
    assert not await read_schema(postgres_engine)
    result = run_alembic(postgres_project, "upgrade", "head")
    assert result.returncode == 0, result.stderr
    await insert_test_user(postgres_engine)
    users = await read_users(postgres_engine)
    wrong = run_alembic(root, "upgrade", "head")
    assert await read_users(postgres_engine) == users
    assert wrong.returncode != 0 and "does not belong" in wrong.stdout + wrong.stderr
    assert set(await read_schema(postgres_engine)) == {"user"}
    assert (
        await current_revision(postgres_engine)
        == ScriptDirectory(str(postgres_project / "migrations")).get_current_head()
    )


@pytest.mark.asyncio
async def test_unversioned_nonempty_database_is_never_adopted(
    postgres_project: Path, postgres_engine: AsyncEngine
) -> None:
    async with postgres_engine.begin() as connection:
        await connection.execute(
            text("CREATE TABLE unrelated (id INTEGER PRIMARY KEY)")
        )
    rejected = run_alembic(postgres_project, "upgrade", "head")
    assert rejected.returncode != 0 and "must be empty" in rejected.stderr
    async with postgres_engine.connect() as connection:
        tables = await connection.run_sync(lambda conn: inspect(conn).get_table_names())
        assert tables == ["unrelated"]


@pytest.mark.asyncio
async def test_empty_history_refuses_online_and_offline_upgrade(
    postgres_project: Path, postgres_engine: AsyncEngine
) -> None:
    versions = postgres_project / "migrations/versions"
    versions.rename(postgres_project / "omitted_versions")
    versions.mkdir()
    for flags in ((), ("--sql",)):
        result = run_alembic(postgres_project, "upgrade", "head", *flags)
        assert result.returncode != 0
        assert "single application migration history" in result.stdout + result.stderr
    async with postgres_engine.connect() as connection:
        assert not await connection.run_sync(
            lambda conn: inspect(conn).get_table_names()
        )


@pytest.mark.asyncio
async def test_foreign_table_is_not_an_empty_database(
    postgres_project: Path, postgres_engine: AsyncEngine
) -> None:
    # 无处理器和远程地址，只在一次性 PostgreSQL 中登记元数据。
    async with postgres_engine.begin() as connection:
        await connection.execute(
            text("CREATE FOREIGN DATA WRAPPER local_stub NO HANDLER")
        )
        await connection.execute(
            text("CREATE SERVER stub FOREIGN DATA WRAPPER local_stub")
        )
        await connection.execute(
            text("CREATE FOREIGN TABLE existing (id integer) SERVER stub")
        )
    result = run_alembic(postgres_project, "upgrade", "head")
    assert result.returncode != 0 and "must be empty" in result.stdout + result.stderr
    async with postgres_engine.connect() as connection:
        assert not await connection.run_sync(
            lambda conn: inspect(conn).get_table_names()
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["username", "phone"])
async def test_local_registration_race_and_duplicate_upgrade(
    postgres_project: Path,
    postgres_engine: AsyncEngine,
    field: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.user import UserService

    assert run_alembic(postgres_project, "upgrade", "core_0001").returncode == 0
    sessions = async_sessionmaker(postgres_engine, expire_on_commit=False)
    dao = UserDao(session_provider=sessions)
    service = UserService(dao)
    first = {"username": "alice", "phone": "13800000001"}
    second = (
        dict(first, username="bob")
        if field == "phone"
        else dict(first, phone="13800000002")
    )
    for values in (first, second):
        await dao.insert(
            User.create(
                **values,
                account=values["phone"],
                password_hash="synthetic",
                audit_actor=AuditActor.system(),
            )
        )

    rejected = run_alembic(postgres_project, "upgrade", "head")
    assert rejected.returncode != 0
    assert "Duplicate active" in rejected.stderr + rejected.stdout
    assert await current_revision(postgres_engine) == "core_0001"
    async with postgres_engine.begin() as conn:
        assert await conn.scalar(text('SELECT count(*) FROM "user"')) == 2
        await conn.execute(text('UPDATE "user" SET deleted_at=now()'))
    assert run_alembic(postgres_project, "upgrade", "head").returncode == 0

    barrier = asyncio.Barrier(2)
    check = dao.registration_conflict

    async def synchronized(username: str, phone: str) -> None:
        assert await check(username, phone) is None
        await asyncio.wait_for(barrier.wait(), timeout=5)

    monkeypatch.setattr(dao, "registration_conflict", synchronized)
    results = await asyncio.gather(
        *(
            service.create_user(**v, account=v["phone"], password="synthetic")
            for v in (first, second)
        ),
        return_exceptions=True,
    )
    assert sum(isinstance(r, User) for r in results) == 1
    assert (
        sum(
            isinstance(r, ValueError)
            and str(r) == ("手机号已被注册" if field == "phone" else "用户名已被注册")
            for r in results
        )
        == 1
    )
    async with postgres_engine.connect() as conn:
        assert (
            await conn.scalar(
                text('SELECT count(*) FROM "user" WHERE deleted_at IS NULL')
            )
            == 1
        )
