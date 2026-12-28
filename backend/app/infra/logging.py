"""API 标准库日志接入与 Uvicorn 引导日志配置。"""

from __future__ import annotations

import logging
from collections.abc import Generator
from contextlib import contextmanager
from copy import copy
from typing import TYPE_CHECKING

from libs.logger import (
    InterceptHandler,
    LogFormat,
    LoggerHandler,
    init_logger,
    is_logger_initialized,
    logger,
)

if TYPE_CHECKING:
    from loguru import Logger


def _filter_uvicorn_record(record: logging.LogRecord) -> logging.LogRecord:
    """只替换当前处理器收到的记录，不修改其他处理器的原始参数。"""
    args = record.args
    if not isinstance(args, tuple):
        return record
    if record.name == "uvicorn.access" and len(args) == 5:
        client, method, target, version, status = args
        filtered = copy(record)
        filtered.args = (client, method, str(target).partition("?")[0], version, status)
        return filtered
    if record.name == "uvicorn.asgi" and len(args) == 3:
        # TRACE 会把整个 ASGI scope 或事件当作第三个参数，可能包含查询串和应用状态。
        prefix, task, event = args
        if not isinstance(event, dict):
            return record
        summary = {
            key: event[key]
            for key in ("type", "method", "http_version", "scheme", "status")
            if key in event
        }
        filtered = copy(record)
        filtered.args = (prefix, task, summary)
        return filtered
    return record


def _setup_uvicorn_console() -> Logger:
    return LoggerHandler(log_format=LogFormat.JSON, enqueue=False).setup()


def restore_uvicorn_console(startup_error: Exception) -> None:
    """启动失败仍需让 Uvicorn 报告原因，控制台不可用时保留原始异常。"""
    if is_logger_initialized():
        # 参数预检失败时，已有配置仍然有效。
        return
    try:
        _setup_uvicorn_console()
    except Exception as exc:
        startup_error.add_note(f"Uvicorn console unavailable: {type(exc).__name__}")


def create_uvicorn_log_handler() -> InterceptHandler:
    handler = InterceptHandler(_setup_uvicorn_console())
    handler.addFilter(_filter_uvicorn_record)
    return handler


@contextmanager
def intercept_sql_statements(output_logger: Logger) -> Generator[None]:
    """API 运行期间统一接收 SQLAlchemy engine 日志，结束后恢复原配置。"""
    source = logging.getLogger("sqlalchemy.engine")
    handler = InterceptHandler(output_logger)
    handlers, level, propagate = source.handlers, source.level, source.propagate
    try:
        source.handlers = [handler]
        source.setLevel(logging.INFO)
        source.propagate = False
        yield
    finally:
        source.handlers = handlers
        source.setLevel(level)
        source.propagate = propagate
        handler.close()


async def complete_api_logging() -> None:
    if not is_logger_initialized():
        return
    try:
        await logger.complete()
    finally:
        init_logger(log_format=LogFormat.JSON, enqueue=False)
