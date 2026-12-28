"""API 标准库日志接入与 Uvicorn 引导日志配置。"""

from __future__ import annotations

import logging
from collections.abc import Generator
from contextlib import contextmanager
from typing import TYPE_CHECKING

from libs.logger import LogFormat, init_logger, logger
from libs.logger.handler import LoggerHandler
from libs.logger.intercept import InterceptHandler

if TYPE_CHECKING:
    from loguru import Logger


def create_uvicorn_log_handler() -> InterceptHandler:
    bootstrap = LoggerHandler(log_format=LogFormat.JSON, enqueue=False)
    return InterceptHandler(bootstrap.setup(console_enabled=True))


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
    try:
        await logger.complete()
    finally:
        init_logger(log_format=LogFormat.JSON, enqueue=False)
