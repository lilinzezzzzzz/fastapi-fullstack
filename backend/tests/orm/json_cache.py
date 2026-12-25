"""在真实连接上验证 JSON 空值策略与 SQL 编译缓存的关系。"""

from sqlalchemy import bindparam, select, text
from sqlalchemy.ext.asyncio import AsyncEngine

from libs.database import JSONType


async def assert_json_cache_isolation(engine: AsyncEngine) -> None:
    if engine.dialect.name == "postgresql":
        column_type, inspect_json = "JSONB", "jsonb_typeof"
    elif engine.dialect.name == "sqlite":
        column_type, inspect_json = "JSON", "json_type"
    else:
        raise ValueError(f"不支持的测试方言：{engine.dialect.name}")

    async with engine.begin() as conn:
        await conn.exec_driver_sql(
            f"CREATE TEMP TABLE json_cache_test (seq INTEGER, payload {column_type})"
        )
        for prewarm in (False, True):
            for reverse in (False, True):
                await conn.exec_driver_sql("DELETE FROM json_cache_test")
                original = JSONType(none_as_null=True)
                if prewarm:
                    await conn.execute(select(bindparam("v", None, type_=original)))
                evaluated = original.evaluates_none()
                pair = (evaluated, original) if reverse else (original, evaluated)
                # 每轮仅缓存 INSERT。用全新实例重复两种策略，验证同策略可复用。
                cache = {}
                for seq, kind in enumerate(
                    (*pair, JSONType(), JSONType(none_as_null=True))
                ):
                    statement = text(
                        "INSERT INTO json_cache_test VALUES (:seq, :payload)"
                    ).bindparams(bindparam("payload", type_=kind))
                    await conn.execute(
                        statement,
                        {"seq": seq, "payload": None},
                        execution_options={"compiled_cache": cache},
                    )
                    assert len(cache) == min(seq + 1, 2), (prewarm, reverse, seq)
                rows = await conn.exec_driver_sql(
                    f"SELECT {inspect_json}(payload) FROM json_cache_test ORDER BY seq"
                )
                expected = ["null", None] if reverse else [None, "null"]
                assert rows.scalars().all() == [*expected, "null", None], (
                    prewarm,
                    reverse,
                )
