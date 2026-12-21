"""Uvicorn 在应用选择前及资源释放后只使用同步 JSON 控制台。"""

from libs.logger import LogFormat, init_logger, logger
from libs.logger.handler import LoggerHandler
from libs.logger.intercept import InterceptHandler


def create_uvicorn_log_handler() -> InterceptHandler:
    bootstrap = LoggerHandler(log_format=LogFormat.JSON, enqueue=False)
    return InterceptHandler(bootstrap.setup(write_to_console=True))


async def complete_api_logging() -> None:
    try:
        await logger.complete()
    finally:
        init_logger(log_format=LogFormat.JSON, enqueue=False)
