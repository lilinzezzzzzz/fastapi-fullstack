"""进程级日志入口。由应用统一初始化，业务模块通过延迟代理读取 Loguru。

独立服务退出时调用 await shutdown_logger()。Uvicorn 由应用层接管退出日志。
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING

from libs.lazy_proxy import lazy_proxy
from libs.logger.handler import (
    LogFormat,
    LoggerHandler,
    TimezoneType,
    _reset_output,
)
from libs.logger.intercept import InterceptHandler

if TYPE_CHECKING:
    from loguru import Logger

_logger_manager: LoggerHandler | None = None
_logger: Logger | None = None


def _get_logger() -> Logger:
    if _logger is None:
        raise RuntimeError("Logger not initialized. Call init_logger() first.")
    return _logger


def init_logger(
    *,
    level: str = "INFO",
    base_log_dir: Path | None = None,
    timezone: TimezoneType = "UTC",
    enqueue: bool = True,
    log_format: LogFormat = LogFormat.TEXT,
    file_enabled: bool = False,
    console_enabled: bool = True,
    extra: Mapping[str, object] | None = None,
) -> Logger:
    """初始化或替换整个进程的日志输出，调用方负责串行执行生命周期操作。

    默认输出到控制台。文件输出要求提供 base_log_dir，两个目标均关闭时静默。
    extra 声明进程固定字段，不能指定 trace_id、logger_name 或 event。
    参数预检通过后即放弃原配置。安装失败时代理保持未初始化，调用方应终止启动。
    """
    global _logger_manager, _logger

    manager = LoggerHandler(
        level=level,
        base_log_dir=base_log_dir,
        timezone=timezone,
        enqueue=enqueue,
        log_format=log_format,
        extra=extra,
    )
    path = manager._output_path(file_enabled, console_enabled)
    _logger_manager, _logger = None, None
    output = manager._configure(path, console_enabled)
    _logger_manager, _logger = manager, output
    return output


def is_logger_initialized() -> bool:
    """判断公共入口是否已有生效的配置，包括显式静默模式。"""
    return _logger_manager is not None


def get_logger_manager() -> LoggerHandler:
    """获取当前管理器，未初始化或已关闭时抛出 RuntimeError。"""
    if _logger_manager is None:
        raise RuntimeError("LoggerHandler not initialized. Call init_logger() first.")
    return _logger_manager


async def shutdown_logger() -> None:
    """刷出队列并移除进程输出。未初始化或已经关闭时不影响其他日志配置。"""
    global _logger_manager, _logger

    if not is_logger_initialized():
        return
    output = _get_logger()
    try:
        await output.complete()
    finally:
        _logger_manager, _logger = None, None
        _reset_output(output)


logger = lazy_proxy(_get_logger)

__all__ = [
    "InterceptHandler",
    "LogFormat",
    "LoggerHandler",
    "TimezoneType",
    "get_logger_manager",
    "init_logger",
    "is_logger_initialized",
    "logger",
    "shutdown_logger",
]
