"""独立的 PostgreSQL 迁移入口；不启动应用或共享连接池。"""

import asyncio
from collections.abc import Callable
from logging.config import fileConfig
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from alembic import context
from alembic.autogenerate.api import AutogenContext
from alembic.config import Config
from alembic.script import ScriptDirectory
from alembic.util import CommandError
from sqlalchemy import Connection, MetaData, inspect, pool
from sqlalchemy.dialects.postgresql.base import PGInspector
from sqlalchemy.ext.asyncio import create_async_engine

from libs.database.types import JSONType

if TYPE_CHECKING:
    from app.config import Settings


def render_item(
    item_type: str,
    item: object,
    autogen_context: AutogenContext,
) -> str | Literal[False]:
    """把应用 JSON 类型固化为 PostgreSQL 类型，避免历史 revision 依赖应用实现。"""
    if item_type == "type" and isinstance(item, JSONType):
        autogen_context.imports.add("from sqlalchemy.dialects import postgresql")
        return f"postgresql.JSONB(none_as_null={item.none_as_null!r})"
    return False


def run_migrations_offline(target_metadata: MetaData) -> None:
    """导出 SQL 时只指定方言，不读取配置、凭据或连接数据库。"""
    context.configure(
        dialect_name="postgresql",
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_item=render_item,
    )
    _validate_graph()
    with context.begin_transaction():
        context.run_migrations()


def _validate_graph() -> ScriptDirectory:
    scripts = ScriptDirectory.from_config(context.config)
    heads = scripts.get_heads()
    revision = context.get_context().opts.get("revision_context")
    # 仅允许在全新工程中生成第一份 revision，禁止把漏打包的版本目录当成成功。
    if not heads and revision is not None and revision.command_args.get("autogenerate"):
        return scripts
    if len(heads) != 1 or len(scripts.get_bases()) != 1:
        raise CommandError("Expected a single application migration history")
    return scripts


def _validate_history(connection: Connection) -> None:
    """升级前只读核对历史。禁止以版本前缀、其他应用或未登记的业务库作为起点。"""
    scripts = _validate_graph()
    revisions = context.get_context().get_current_heads()
    if revisions:
        if len(revisions) != 1 or revisions[0] not in {
            script.revision for script in scripts.walk_revisions()
        }:
            raise CommandError("Database revision does not belong to this application")
        return

    # 首次生成迁移时历史允许为空；回退到 base 后版本表本身可以保留。
    inspector = inspect(connection)
    if (
        set(inspector.get_table_names()) - {"alembic_version"}
        or (isinstance(inspector, PGInspector) and inspector.get_foreign_table_names())
        or inspector.get_view_names()
        or inspector.get_materialized_view_names()
        or inspector.get_sequence_names()
    ):
        raise CommandError("Unversioned database must be empty before initialization")


def do_run_migrations(connection: Connection, target_metadata: MetaData) -> None:
    """在调用方提供的连接上执行迁移或结构比较。"""
    if connection.dialect.name != "postgresql":
        raise CommandError("Project migrations support PostgreSQL only.")

    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        compare_server_default=True,
        render_item=render_item,
    )
    with context.begin_transaction():
        _validate_history(connection)
        context.run_migrations()


async def run_async_migrations(
    config: Config, target_metadata: MetaData, load: Callable[[Path], Settings]
) -> None:
    location = config.get_main_option("script_location")
    if not location:
        raise CommandError("Missing script_location")
    root = Path(config.config_file_name or location).resolve().parent
    settings = load(root)
    if settings.db.type != "postgresql":
        raise CommandError("Project migrations support PostgreSQL only.")

    engine = create_async_engine(
        settings.sqlalchemy_database_uri,
        poolclass=pool.NullPool,
        echo=False,
        hide_parameters=True,
    )
    try:
        async with engine.connect() as connection:
            await connection.run_sync(do_run_migrations, target_metadata)
    finally:
        await engine.dispose()


def migrate_application(
    target_metadata: MetaData,
    load: Callable[[Path], Settings],
) -> None:
    """迁移方拥有表清单与加载入口，只有在线建连才调用配置加载器。"""
    config = context.config
    if config.config_file_name is not None and config.file_config.has_section(
        "loggers"
    ):
        fileConfig(config.config_file_name, disable_existing_loggers=False)
    if context.is_offline_mode():
        run_migrations_offline(target_metadata)
    elif (connection := config.attributes.get("connection")) is not None:
        do_run_migrations(connection, target_metadata)
    else:
        asyncio.run(run_async_migrations(config, target_metadata, load))
