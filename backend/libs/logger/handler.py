from __future__ import annotations

import sys
from collections.abc import Mapping
from datetime import timedelta
from datetime import timezone as dt_timezone
from enum import StrEnum
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import loguru

from libs import request_context as context
from libs.utils.timer import format_iso_datetime

_ACTIVE_LOG_FILE_NAME = "app.log"

TimezoneType = str | ZoneInfo | dt_timezone


class LogFormat(StrEnum):
    """日志格式。"""

    JSON = "json"
    TEXT = "text"


def _reset_output(output: loguru.Logger) -> None:
    """释放本进程的输出和应用上下文，不保存或恢复旧配置。"""
    output.configure(extra={}, patcher=lambda record: None)
    output.remove()


class LoggerHandler:
    """应用独占 Loguru 配置，仅由入口在启动和退出阶段设置。"""

    def __init__(
        self,
        *,
        level: str = "INFO",
        base_log_dir: Path | None = None,
        timezone: TimezoneType = "UTC",
        enqueue: bool = True,
        log_format: LogFormat = LogFormat.TEXT,
        extra: Mapping[str, object] | None = None,
    ) -> None:
        self._logger = loguru.logger
        # 沿用已注册的自定义等级，在修改全局输出之前拒绝非法值。
        self.level = self._logger.level(level).name
        if not isinstance(enqueue, bool):
            raise TypeError("enqueue must be a bool")
        if extra is not None and (
            not isinstance(extra, Mapping) or not all(isinstance(k, str) for k in extra)
        ):
            raise TypeError("extra must be a mapping with string keys")
        self.base_log_dir = base_log_dir
        self.enqueue = enqueue
        self.log_format = LogFormat(log_format)
        self.serialize = self.log_format == LogFormat.JSON
        self.console_format = "{message}" if self.serialize else self._console_formatter
        self.file_format = "{message}" if self.serialize else self._text_formatter
        self.timezone = self._normalize_timezone(timezone)
        self._extra = dict(extra) if extra is not None else {}
        reserved = self._extra.keys() & {"logger_name", "event", "trace_id"}
        if reserved:
            raise ValueError(f"Reserved log fields: {', '.join(sorted(reserved))}")

    @staticmethod
    def _normalize_timezone(timezone: TimezoneType) -> ZoneInfo:
        if isinstance(timezone, ZoneInfo):
            return timezone
        if isinstance(timezone, dt_timezone):
            if timezone.utcoffset(None) != timedelta(0):
                raise ValueError("Use ZoneInfo for non-UTC timezones")
            return ZoneInfo("UTC")
        if not isinstance(timezone, str):
            raise TypeError("timezone must be str, ZoneInfo or datetime.timezone")
        try:
            return ZoneInfo(timezone)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"Unknown timezone: {timezone}") from exc

    def setup(
        self, *, file_enabled: bool = False, console_enabled: bool = True
    ) -> loguru.Logger:
        """为独立入口设置输出，不初始化公共代理。"""
        path = self._output_path(file_enabled, console_enabled)
        return self._configure(path, console_enabled)

    def _output_path(self, file_enabled: bool, console_enabled: bool) -> Path | None:
        """在移除现有输出前校验开关和文件目录参数。"""
        if not isinstance(file_enabled, bool) or not isinstance(console_enabled, bool):
            raise TypeError("file_enabled and console_enabled must be bools")
        if not file_enabled:
            return None
        if self.base_log_dir is None:
            raise ValueError("base_log_dir is required when file_enabled=True")
        return self.base_log_dir / _ACTIVE_LOG_FILE_NAME

    def _configure(self, path: Path | None, console_enabled: bool) -> loguru.Logger:
        """清空原有输出后安装新配置。失败时清理已添加的输出并传播原始错误。"""
        output = self._logger
        try:
            output.remove()
            output.configure(extra={}, patcher=self._patch_record)
            if console_enabled:
                output.add(
                    sink=sys.stderr,
                    level=self.level,
                    enqueue=self.enqueue,
                    serialize=self.serialize,
                    colorize=False if self.serialize else None,
                    diagnose=False,
                    format=self.console_format,
                )
            if path is not None:
                output.add(
                    sink=path,
                    level=self.level,
                    enqueue=self.enqueue,
                    serialize=self.serialize,
                    colorize=False,
                    diagnose=False,
                    format=self.file_format,
                )
            output.info(
                "Logger initialized. Timezone: {} | Format: {} | Level: {}",
                self.timezone.key,
                self.log_format,
                self.level,
            )
        except Exception as exc:
            try:
                _reset_output(output)
            except Exception as cleanup_error:
                exc.add_note(f"Log cleanup failed: {type(cleanup_error).__name__}")
            raise
        return output

    def _patch_record(self, record: loguru.Record) -> None:
        """在入队前读取请求上下文。入口声明的固定字段优先于单次业务绑定。"""
        record["time"] = record["time"].astimezone(self.timezone)
        record["extra"].update(self._extra)
        try:
            trace_id = context.get_trace_id()
        except LookupError:
            trace_id = "-"
        record["extra"]["trace_id"] = trace_id

    def _console_formatter(self, record: loguru.Record) -> str:
        self._populate_text_format_extra(record)
        return (
            "<green>{extra[_formatted_time]}</green> | "
            "<level>{level: <8}</level> | "
            "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> | "
            "<magenta>{extra[_formatted_trace_id]}</magenta> | "
            "<level>{message}</level>\n{exception}"
        )

    def _text_formatter(self, record: loguru.Record) -> str:
        self._populate_text_format_extra(record)
        return (
            "{extra[_formatted_time]} | "
            "{level: <8} | "
            "{name}:{function}:{line} | "
            "{extra[_formatted_trace_id]} | "
            "{message}\n{exception}"
        )

    @staticmethod
    def _populate_text_format_extra(record: loguru.Record) -> None:
        record["extra"]["_formatted_time"] = format_iso_datetime(record["time"])
        record["extra"]["_formatted_trace_id"] = record["extra"].get("trace_id") or "-"
