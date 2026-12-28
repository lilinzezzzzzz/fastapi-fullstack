from __future__ import annotations

import inspect
import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from loguru import Logger


class InterceptHandler(logging.Handler):
    """转发标准日志，保留来源名称，不复制自定义扩展字段。"""

    def __init__(self, logger: Logger) -> None:
        super().__init__()
        self._logger = logger

    def emit(self, record: logging.LogRecord) -> None:
        try:
            level: str | int = self._logger.level(record.levelname).name
        except ValueError:
            level = record.levelno

        # logging 已按 stacklevel 选定调用方。优先匹配仍在栈上的原始帧，
        # 由队列等转发而找不到原始帧时，保留当前转发位置。
        frame, depth = inspect.currentframe(), 0
        fallback = None
        while frame:
            filename = frame.f_code.co_filename
            if filename == record.pathname and frame.f_lineno == record.lineno:
                break
            is_frozen_import = "importlib" in filename and "_bootstrap" in filename
            if (
                depth
                and fallback is None
                and filename != logging.__file__
                and not is_frozen_import
            ):
                fallback = depth
            frame = frame.f_back
            depth += 1
        if frame is None:
            depth = fallback or 0

        # 标准库已完成格式化。原文中的花括号必须作为数据转发。
        self._logger.opt(depth=depth, exception=record.exc_info).log(
            level, "{}", record.getMessage(), logger_name=record.name
        )
