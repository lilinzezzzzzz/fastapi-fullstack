from typing import TYPE_CHECKING

from libs.concurrency.background import asyncio_run_background
from libs.concurrency.offload import (
    anyio_gather,
    anyio_run_in_process,
    anyio_run_in_thread,
)

if TYPE_CHECKING:
    from libs.concurrency.manager import AnyioTaskHandler, TaskInfo


def __getattr__(name: str) -> object:
    # 仅任务管理器需要应用显式初始化日志，线程卸载无需引入日志栈。
    if name in {"AnyioTaskHandler", "TaskInfo"}:
        from libs.concurrency import manager

        return getattr(manager, name)
    raise AttributeError(name)


__all__ = [
    "AnyioTaskHandler",
    "TaskInfo",
    "anyio_gather",
    "anyio_run_in_process",
    "anyio_run_in_thread",
    "asyncio_run_background",
]
