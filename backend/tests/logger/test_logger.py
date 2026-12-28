import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from loguru import logger as loguru_logger

import libs.logger as logging_api
from libs.logger import LogFormat, LoggerHandler

# 全局变量用于存储测试期间的 manager 实例
_test_manager: LoggerHandler | None = None


@pytest.fixture
def setup_logging(tmp_path):
    """
    Fixture: 初始化测试环境
    """
    global _test_manager
    base_log_dir = tmp_path / "logs"
    base_log_dir.mkdir(parents=True, exist_ok=True)  # 确保目录存在

    # 创建新的 LoggerHandler 实例
    _test_manager = LoggerHandler(
        base_log_dir=base_log_dir,
    )
    _test_manager.setup(file_enabled=True, console_enabled=False)

    print(f"\n---> 当前测试日志路径: {base_log_dir}")

    yield base_log_dir

    # 清理
    loguru_logger.remove()
    _test_manager = None


def find_json_log(file_path, target_message: str) -> dict[str, Any] | None:
    """JSON 日志查找辅助函数"""
    if not file_path.exists():
        return None
    content = file_path.read_text(encoding="utf-8")
    for line in content.strip().split("\n"):
        if not line.strip():
            continue
        try:
            data = json.loads(line)
            if data["record"].get("message") == target_message:
                return data
        except json.JSONDecodeError:
            continue
    return None


def find_text_log(file_path, target_message: str) -> bool:
    """文本日志查找辅助函数 (用于 System Log)"""
    if not file_path.exists():
        return False
    content = file_path.read_text(encoding="utf-8")
    return target_message in content


def test_default_logging(setup_logging):
    """
    测试默认日志 (Default Log)
    注意：根据最新代码，Default Log 固定为文本格式，不是 JSON。
    """
    base_log_dir = setup_logging
    msg = "Default logger start sequence"

    # 使用测试 manager 的 logger
    assert _test_manager is not None
    _test_manager._logger.info(msg)
    loguru_logger.complete()

    files = list(base_log_dir.glob("*.log"))
    assert len(files) == 1
    expected = files[0]
    assert expected.name == "app.log"

    # 验证文本内容
    assert find_text_log(expected, msg), "未在文本日志中找到目标消息"


def test_file_logging_only_appends_to_fixed_file(tmp_path):
    base_log_dir = tmp_path / "logs"
    archive = base_log_dir / "app.2026-07-23.log"
    base_log_dir.mkdir(parents=True)
    archive.write_text("managed by external rotation\n", encoding="utf-8")

    manager = LoggerHandler(base_log_dir=base_log_dir, enqueue=False)
    logger = manager.setup(file_enabled=True, console_enabled=False)
    logger.info("first entry")
    logger.info("second entry")

    assert sorted(path.name for path in base_log_dir.iterdir()) == [
        "app.2026-07-23.log",
        "app.log",
    ]
    assert archive.read_text(encoding="utf-8") == "managed by external rotation\n"
    assert find_text_log(base_log_dir / "app.log", "first entry")
    assert find_text_log(base_log_dir / "app.log", "second entry")


def test_file_logging_can_be_disabled_without_creating_directory(tmp_path):
    base_log_dir = tmp_path / "logs"
    manager = LoggerHandler(base_log_dir=base_log_dir, enqueue=False)

    manager.setup(file_enabled=False, console_enabled=False)

    assert not base_log_dir.exists()


def test_file_logging_requires_base_log_dir():
    manager = LoggerHandler(enqueue=False)

    with pytest.raises(
        ValueError, match="base_log_dir is required when file_enabled=True"
    ):
        manager.setup(file_enabled=True, console_enabled=False)


def test_default_setup_only_writes_to_console(tmp_path):
    base_log_dir = tmp_path / "logs"
    manager = LoggerHandler(base_log_dir=base_log_dir, enqueue=False)

    manager.setup()

    assert not base_log_dir.exists()


def test_setup_disables_diagnose_for_all_sinks(tmp_path):
    manager = LoggerHandler(base_log_dir=tmp_path / "logs", enqueue=False)

    with patch.object(manager._logger, "add", wraps=manager._logger.add) as add:
        manager.setup(file_enabled=True, console_enabled=True)

    assert len(add.call_args_list) == 2
    assert all(call.kwargs["diagnose"] is False for call in add.call_args_list)


def test_timezone_accepts_string_zoneinfo_and_datetime_utc():
    assert LoggerHandler(timezone="Asia/Shanghai").timezone == ZoneInfo("Asia/Shanghai")
    assert LoggerHandler(timezone=ZoneInfo("America/New_York")).timezone == ZoneInfo(
        "America/New_York"
    )
    assert LoggerHandler(timezone=UTC).timezone == ZoneInfo("UTC")


def test_text_formatter_shows_trace_id_without_span_id():
    handler = LoggerHandler()

    record = {
        "time": datetime(2026, 4, 20, 2, 51, 41, 837000, tzinfo=UTC),
        "level": type("Level", (), {"name": "ERROR"})(),
        "name": "libs.tracing.span",
        "function": "__aexit__",
        "line": 211,
        "message": "request failed",
        "extra": {
            "trace_id": "019da8cd058b76ed8a4a52141c1c6b38",
            "span_id": "00f067aa0ba902b7",
            "details": {
                "elapsed_ms": 0.554,
                "error_type": "AppException",
            },
        },
    }

    formatted = handler._text_formatter(record)

    assert formatted == (
        "{extra[_formatted_time]} | "
        "{level: <8} | "
        "{name}:{function}:{line} | "
        "{extra[_formatted_trace_id]} | "
        "{message}\n{exception}"
    )
    assert record["extra"]["_formatted_time"] == "2026-04-20T02:51:41.837Z"
    assert record["extra"]["_formatted_trace_id"] == "019da8cd058b76ed8a4a52141c1c6b38"


def test_text_formatter_keeps_braces_in_dynamic_values():
    handler = LoggerHandler()

    record = {
        "time": datetime(2026, 4, 20, 2, 51, 41, 837000, tzinfo=UTC),
        "level": type("Level", (), {"name": "INFO"})(),
        "name": "libs.tracing.span",
        "function": "__aenter__",
        "line": 181,
        "message": "message-{raw}",
        "extra": {
            "trace_id": "trace-{raw}",
        },
    }

    formatted = handler._text_formatter(record)

    assert formatted == (
        "{extra[_formatted_time]} | "
        "{level: <8} | "
        "{name}:{function}:{line} | "
        "{extra[_formatted_trace_id]} | "
        "{message}\n{exception}"
    )
    assert record["extra"]["_formatted_trace_id"] == "trace-{raw}"


@pytest.mark.parametrize("enqueue", [False, True])
def test_text_logs_do_not_append_bound_context(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    enqueue: bool,
) -> None:
    logger = LoggerHandler(
        base_log_dir=tmp_path,
        timezone="Asia/Shanghai",
        enqueue=enqueue,
    ).setup(file_enabled=True, console_enabled=True)
    trace_id = "019da8cd058b76ed8a4a52141c1c6b38"
    with patch("libs.logger.handler.context.get_trace_id", return_value=trace_id):
        logger.bind(
            task_id="context-task-123",
            details={"state": "context-detail"},
            json_content={"legacy": "context-legacy"},
        ).info("task completed")
    logger.complete()

    file_content = (tmp_path / "app.log").read_text()
    console_content = capsys.readouterr().err
    assert file_content.splitlines()[-1].endswith(f"{trace_id} | task completed")
    for content in (file_content, console_content):
        assert "task completed" in content
        assert trace_id in content
        assert "+08:00" in content
        assert "context-task-123" not in content
        assert "context-detail" not in content
        assert "context-legacy" not in content


@pytest.mark.parametrize(
    "timezone_name,offset_hours",
    [("UTC", 0), ("Asia/Shanghai", 8)],
)
@pytest.mark.parametrize("enqueue", [False, True])
def test_json_logging_uses_loguru_serialization(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    timezone_name: str,
    offset_hours: int,
    enqueue: bool,
) -> None:
    logger = LoggerHandler(
        base_log_dir=tmp_path,
        log_format=LogFormat.JSON,
        timezone=timezone_name,
        enqueue=enqueue,
    ).setup(file_enabled=True, console_enabled=True)
    trace_id = "019da8cd058b76ed8a4a52141c1c6b38"
    payload = {"value": "{raw}\nsecond line"}
    with patch("libs.logger.handler.context.get_trace_id", return_value=trace_id):
        logger.bind(
            request_id="request-123",
            details=payload,
        ).info("message-{raw}")
    logger.complete()

    file_lines = (tmp_path / "app.log").read_text().splitlines()
    console_lines = capsys.readouterr().err.splitlines()
    assert len(file_lines) == len(console_lines) == 2
    serialized = json.loads(file_lines[-1])
    assert serialized == json.loads(console_lines[-1])
    assert set(serialized) == {"text", "record"}
    assert serialized["text"] == "message-{raw}\n"
    record = serialized["record"]
    assert record["message"] == "message-{raw}"
    assert record["level"]["name"] == "INFO"
    assert record["name"] == __name__
    assert record["function"] == "test_json_logging_uses_loguru_serialization"
    assert isinstance(record["line"], int)
    assert record["extra"] == {
        "trace_id": trace_id,
        "request_id": "request-123",
        "details": payload,
    }
    assert record["exception"] is None
    timestamp = datetime.fromisoformat(record["time"]["repr"])
    assert timestamp.utcoffset() == timedelta(hours=offset_hours)
    assert timestamp.timestamp() == pytest.approx(
        record["time"]["timestamp"],
        rel=0,
        abs=0.000001,
    )


def test_json_logging_keeps_exception_in_single_json_line(tmp_path: Path) -> None:
    base_log_dir = tmp_path / "logs"
    manager = LoggerHandler(
        base_log_dir=base_log_dir,
        log_format=LogFormat.JSON,
        enqueue=False,
    )
    logger = manager.setup(file_enabled=True, console_enabled=False)

    try:
        raise ValueError("invalid value")
    except ValueError:
        logger.exception("operation failed")

    lines = (base_log_dir / "app.log").read_text(encoding="utf-8").splitlines()
    records = [json.loads(line) for line in lines]
    exception_record = next(
        entry for entry in records if entry["record"]["message"] == "operation failed"
    )

    assert all(line.strip() for line in lines)
    assert exception_record["record"]["exception"] == {
        "type": "ValueError",
        "value": "invalid value",
        "traceback": True,
    }
    assert "Traceback (most recent call last)" in exception_record["text"]
    assert "ValueError: invalid value" in exception_record["text"]


def test_text_logging_keeps_exception_traceback(tmp_path):
    base_log_dir = tmp_path / "logs"
    manager = LoggerHandler(base_log_dir=base_log_dir, enqueue=False)
    logger = manager.setup(file_enabled=True, console_enabled=False)

    try:
        raise RuntimeError("operation failed")
    except RuntimeError:
        logger.exception("unexpected error")

    content = (base_log_dir / "app.log").read_text(encoding="utf-8")
    assert "unexpected error" in content
    assert "Traceback (most recent call last)" in content
    assert "RuntimeError: operation failed" in content


@pytest.mark.asyncio
async def test_shutdown_flushes_and_allows_new_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(logging_api, "_logger", None)
    assert not logging_api.is_logger_initialized()
    await logging_api.shutdown_logger()
    identity = {"app": "core", "environment": "local"}
    output = logging_api.init_logger(
        base_log_dir=tmp_path,
        file_enabled=True,
        console_enabled=False,
        log_format=LogFormat.JSON,
        extra=identity,
    )
    assert logging_api.is_logger_initialized()
    identity["app"] = "changed"
    logging_api.logger.bind(app="other", environment="other", trace_id="other").info(
        "queued"
    )
    await logging_api.shutdown_logger()
    await logging_api.shutdown_logger()
    assert not logging_api.is_logger_initialized()
    with pytest.raises(RuntimeError, match="not initialized"):
        logging_api.logger.info("closed")
    with pytest.raises(RuntimeError, match="not initialized"):
        logging_api.get_logger_manager()
    output.info("old handle")

    logging_api.init_logger(
        base_log_dir=tmp_path,
        file_enabled=True,
        console_enabled=False,
        log_format=LogFormat.JSON,
        extra={"app": "second"},
    )
    logging_api.logger.info("new")
    await logging_api.shutdown_logger()
    records = [
        json.loads(line)["record"]
        for line in (tmp_path / "app.log").read_text().splitlines()
    ]
    assert len(records) == 4
    assert [r["message"] for r in records[1::2]] == ["queued", "new"]
    assert all(
        r["extra"] == {"app": "core", "environment": "local", "trace_id": "-"}
        for r in records[:2]
    )
    assert all(r["extra"] == {"app": "second", "trace_id": "-"} for r in records[2:])


@pytest.mark.parametrize("enqueue", [True, False])
def test_failed_setup_clears_partial_outputs_and_allows_retry(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], enqueue: bool
) -> None:
    output = logging_api.init_logger(
        log_format=LogFormat.JSON, enqueue=enqueue, extra={"app": "old"}
    )
    output.complete()
    capsys.readouterr()
    (tmp_path / "app.log").mkdir()
    with pytest.raises(IsADirectoryError):
        logging_api.init_logger(
            file_enabled=True,
            base_log_dir=tmp_path,
            enqueue=enqueue,
            extra={"app": "failed"},
        )
    assert not logging_api.is_logger_initialized()
    with pytest.raises(RuntimeError, match="not initialized"):
        logging_api.logger.info("not ready")
    with pytest.raises(RuntimeError, match="not initialized"):
        logging_api.get_logger_manager()
    output.info("neither old nor partial")
    output.complete()
    assert not capsys.readouterr().err

    logging_api.init_logger(log_format=LogFormat.JSON, enqueue=enqueue)
    logging_api.logger.info("recovered")
    output.complete()
    records = [
        json.loads(line)["record"] for line in capsys.readouterr().err.splitlines()
    ]
    assert len(records) == 2 and records[-1]["message"] == "recovered"
    assert all("app" not in record["extra"] for record in records)


@pytest.mark.parametrize(
    "options",
    [
        {"level": "NOT_A_LEVEL"},
        {"log_format": "typo"},
        {"timezone": "Not/A_Timezone"},
        {"file_enabled": True},
    ],
)
def test_invalid_config_preserves_existing_sinks(options: dict[str, object]) -> None:
    messages: list[str] = []
    loguru_logger.add(lambda message: messages.append(message.record["message"]))
    with pytest.raises(ValueError):
        logging_api.init_logger(**options)
    assert not logging_api.is_logger_initialized()
    loguru_logger.warning("still active")
    assert messages == ["still active"]


def test_text_redirect_has_no_terminal_escapes(
    capsys: pytest.CaptureFixture[str],
) -> None:
    logging_api.init_logger(enqueue=False)
    logging_api.logger.info("plain")
    text = capsys.readouterr().err
    assert "plain" in text
    assert chr(27) not in text


@pytest.mark.parametrize(
    "options",
    [
        {"file_enabled": "false"},
        {"console_enabled": "false"},
        {"enqueue": "false"},
        {"extra": {1: "not a field name"}},
    ],
)
def test_logger_rejects_invalid_runtime_types(options: dict[str, object]) -> None:
    with pytest.raises(TypeError):
        logging_api.init_logger(**options)
    assert not logging_api.is_logger_initialized()


@pytest.mark.asyncio
async def test_shutdown_releases_sinks_even_when_flush_fails(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    output = logging_api.init_logger(enqueue=False)
    capsys.readouterr()

    async def fail() -> None:
        raise RuntimeError("flush failed")

    with monkeypatch.context() as patcher:
        patcher.setattr(output, "complete", fail)
        with pytest.raises(RuntimeError, match="flush failed"):
            await logging_api.shutdown_logger()
    assert not logging_api.is_logger_initialized()
    output.info("after failed flush")
    assert not capsys.readouterr().err


@pytest.mark.parametrize("log_format", [LogFormat.TEXT, LogFormat.JSON])
def test_named_arguments_keep_text_and_typed_fields(
    capsys: pytest.CaptureFixture[str], log_format: LogFormat
) -> None:
    log = logging_api.init_logger(log_format=log_format, enqueue=True)
    log.info(
        "User {user_id} logged in successfully",
        user_id="test-{literal}",
        event="auth.login.succeeded",
        elapsed_ms=3.25,
    )
    log.complete()
    line = capsys.readouterr().err.splitlines()[-1]
    message = "User test-{literal} logged in successfully"
    if log_format == LogFormat.TEXT:
        assert line.endswith(message)
        assert "auth.login.succeeded" not in line and "elapsed_ms" not in line
    else:
        record = json.loads(line)["record"]
        assert record["message"] == message
        assert record["extra"] == {
            "trace_id": "-",
            "user_id": "test-{literal}",
            "event": "auth.login.succeeded",
            "elapsed_ms": 3.25,
        }


def test_initialization_replaces_existing_outputs_without_duplicates(
    capsys: pytest.CaptureFixture[str],
) -> None:
    external: list[str] = []
    loguru_logger.add(lambda msg: external.append(str(msg)))
    logging_api.init_logger(enqueue=False)
    logging_api.init_logger(enqueue=False)
    logging_api.logger.info("only once")
    assert capsys.readouterr().err.count("only once") == 1
    assert not external


@pytest.mark.parametrize("key", ["logger_name", "event", "trace_id"])
def test_reserved_global_field_does_not_replace_active_config(key: str) -> None:
    logging_api.init_logger(enqueue=False)
    previous = logging_api.get_logger_manager()
    with pytest.raises(ValueError, match=key):
        logging_api.init_logger(extra={key: "global"})
    assert logging_api.get_logger_manager() is previous
