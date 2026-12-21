from __future__ import annotations

import contextlib
import os

# pymilvus 2.6.10 在导入 settings 时调用 load_dotenv()，会向上查找并写入进程环境。
# 首次选择后端应在启动线程前完成。仅在 SDK 导入期间禁用自动查找，失败也恢复。
_previous_dotenv = os.environ.get("PYTHON_DOTENV_DISABLED")
try:
    os.environ["PYTHON_DOTENV_DISABLED"] = "1"
    from pymilvus import MilvusClient, connections

    from .backend import MilvusBackend
    from .types import (
        FullTextSearchSpec,
        MILVUS_HOST,
        MILVUS_PORT,
        MilvusCollectionSpec,
    )
finally:
    if _previous_dotenv is None:
        os.environ.pop("PYTHON_DOTENV_DISABLED", None)
    else:
        os.environ["PYTHON_DOTENV_DISABLED"] = _previous_dotenv
    del _previous_dotenv


def connect_milvus(
    *,
    uri: str | None = None,
    token: str | None = None,
    db_name: str | None = None,
    timeout: float | None = None,
) -> bool:
    backend = create_milvus_backend(
        uri=uri,
        token=token,
        db_name=db_name,
        timeout=timeout,
    )

    try:
        backend.client.get_server_version()
        return True
    except Exception:
        backend.close()
        return False


def disconnect_milvus(
    *,
    uri: str | None = None,
    token: str | None = None,
    db_name: str | None = None,
    timeout: float | None = None,
) -> None:
    backend = create_milvus_backend(
        uri=uri,
        token=token,
        db_name=db_name,
        timeout=timeout,
    )
    backend.shutdown()

    with contextlib.suppress(Exception):
        if connections.has_connection("default"):
            connections.disconnect("default")


def create_milvus_backend(
    *,
    uri: str | None = None,
    token: str | None = None,
    db_name: str | None = None,
    timeout: float | None = None,
) -> MilvusBackend:
    resolved_uri = uri if uri is not None else f"http://{MILVUS_HOST}:{MILVUS_PORT}"
    return MilvusBackend(
        uri=resolved_uri,
        token=token,
        db_name=db_name,
        timeout=timeout,
    )


__all__ = [
    "FullTextSearchSpec",
    "MilvusBackend",
    "MilvusClient",
    "MilvusCollectionSpec",
    "connect_milvus",
    "connections",
    "create_milvus_backend",
    "disconnect_milvus",
]
