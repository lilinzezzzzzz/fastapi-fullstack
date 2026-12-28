import json
import logging
from collections.abc import Generator
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from loguru import logger
from sqlalchemy import text
from uvicorn import Config

import app.infra.logging as logging_module
import app.main as app_module
import libs.logger as logger_module
from app.config import LogSettings, Settings, load_config
from libs.logger import LogFormat, init_logger
from tests.support.config import write_template

LOG_CONFIG = str(
    Path(__file__).resolve().parents[2] / "entrypoints" / "uvicorn_logging.json"
)


@pytest.fixture(autouse=True)
def isolate_logging(monkeypatch: pytest.MonkeyPatch) -> Generator[None]:
    sources = [
        logging.getLogger(name)
        for name in (
            "uvicorn",
            "uvicorn.error",
            "uvicorn.access",
            "uvicorn.asgi",
            "sqlalchemy.pool",
        )
    ]
    states = [
        (source.handlers[:], source.level, source.propagate, source.disabled)
        for source in sources
    ]
    monkeypatch.setattr(logger_module, "_logger", None)
    monkeypatch.setattr(logger_module, "_logger_manager", None)
    logger.remove()
    yield
    logger.remove()
    for source, state in zip(sources, states, strict=True):
        handlers, level, propagate, disabled = state
        source.handlers = handlers
        source.setLevel(level)
        source.propagate = propagate
        source.disabled = disabled


@pytest.fixture
def log_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> LogSettings:
    settings = LogSettings(
        format=LogFormat.JSON,
        base_dir=tmp_path / "logs",
        file_enabled=True,
        console_enabled=False,
    )
    return settings


def _console(capsys: pytest.CaptureFixture[str]) -> list[dict[str, Any]]:
    return [json.loads(line)["record"] for line in capsys.readouterr().err.splitlines()]


def _read_records(log_settings: LogSettings) -> list[dict[str, Any]]:
    assert log_settings.base_dir is not None
    return [
        json.loads(line)["record"]
        for line in (log_settings.base_dir / "app.log").read_text().splitlines()
    ]


@pytest.mark.parametrize("source_name", ["uvicorn", "uvicorn.error", "uvicorn.access"])
def test_uvicorn_bootstrap_uses_console_without_duplicates(
    source_name: str,
    log_settings: LogSettings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root_handlers = logging.getLogger().handlers[:]
    config = Config("unused:app", log_config=LOG_CONFIG, access_log=True)
    config.configure_logging()

    logging.getLogger(source_name).info("bootstrap %s", source_name)

    records = [
        record
        for record in _console(capsys)
        if record["message"] == f"bootstrap {source_name}"
    ]
    assert len(records) == 1
    assert records[0]["extra"]["logger_name"] == source_name
    assert logging.getLogger().handlers == root_handlers
    assert log_settings.base_dir and not log_settings.base_dir.exists()
    assert logger_module._logger_manager is None


def test_uvicorn_bootstrap_can_use_console_only(
    log_settings: LogSettings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    log_settings.file_enabled = False
    log_settings.console_enabled = True
    Config("unused:app", log_config=LOG_CONFIG)

    logging.getLogger("uvicorn.error").info("console bootstrap")

    records = [
        json.loads(line)["record"] for line in capsys.readouterr().err.splitlines()
    ]
    assert sum(record["message"] == "console bootstrap" for record in records) == 1
    assert log_settings.base_dir is not None
    assert not log_settings.base_dir.exists()


def test_uvicorn_keeps_forwarding_after_lifespan_logger_initialization(
    log_settings: LogSettings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    Config("unused:app", log_config=LOG_CONFIG)
    source = logging.getLogger("uvicorn.error")
    source.info("before lifespan")

    init_logger(
        log_format=log_settings.format,
        base_log_dir=log_settings.base_dir,
        file_enabled=log_settings.file_enabled,
        console_enabled=log_settings.console_enabled,
    )
    source.info("after lifespan")
    logger.complete()

    messages = [record["message"] for record in _read_records(log_settings)]
    assert "before lifespan" not in messages
    assert sum(r["message"] == "before lifespan" for r in _console(capsys)) == 1
    assert messages.count("after lifespan") == 1


def test_no_access_log_keeps_server_messages(
    capsys: pytest.CaptureFixture[str],
) -> None:
    Config("unused:app", log_config=LOG_CONFIG, access_log=False)

    logging.getLogger("uvicorn.access").info("disabled access")
    logging.getLogger("uvicorn.error").info("server event")

    messages = [record["message"] for record in _console(capsys)]
    assert "disabled access" not in messages
    assert messages.count("server event") == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("completion_fails", [False, True])
async def test_uvicorn_shutdown_logs_are_written_synchronously(
    log_settings: LogSettings,
    monkeypatch: pytest.MonkeyPatch,
    completion_fails: bool,
    capsys: pytest.CaptureFixture[str],
) -> None:
    Config("unused:app", log_config=LOG_CONFIG)
    init_logger(
        log_format=log_settings.format,
        base_log_dir=log_settings.base_dir,
        file_enabled=log_settings.file_enabled,
        console_enabled=log_settings.console_enabled,
    )
    logging.getLogger("uvicorn.error").info("before shutdown")

    if completion_fails:
        monkeypatch.setattr(
            logging_module,
            "logger",
            MagicMock(complete=AsyncMock(side_effect=RuntimeError("flush failed"))),
        )
        with pytest.raises(RuntimeError, match="flush failed"):
            await logging_module.complete_api_logging()
    else:
        await logging_module.complete_api_logging()

    logging.getLogger("uvicorn.error").info("after shutdown")

    # 不再调用 complete；lifespan 结束后的日志必须在退出信号到来前同步写出。
    messages = [record["message"] for record in _read_records(log_settings)]
    assert messages.count("before shutdown") == 1
    assert "after shutdown" not in messages
    assert sum(r["message"] == "after shutdown" for r in _console(capsys)) == 1
    assert logger_module.get_logger_manager().enqueue is False


def test_uvicorn_log_level_still_filters_server_messages(
    log_settings: LogSettings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    Config("unused:app", log_config=LOG_CONFIG, log_level="warning")

    logging.getLogger("uvicorn.error").info("filtered info")
    logging.getLogger("uvicorn.error").warning("server warning")

    messages = [record["message"] for record in _console(capsys)]
    assert "filtered info" not in messages
    assert messages.count("server warning") == 1


@pytest.mark.parametrize("log_level", ["debug", "trace"])
def test_uvicorn_verbose_logs_respect_sink_level(
    log_settings: LogSettings,
    log_level: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    Config("unused:app", log_config=LOG_CONFIG, log_level=log_level)

    logging.getLogger("uvicorn.error").debug("server debug")
    logging.getLogger("uvicorn.asgi").log(5, "server trace")
    logging.getLogger("uvicorn.error").info("server info")
    logger.debug("application debug")

    records = _console(capsys)
    messages = [record["message"] for record in records]
    assert "server debug" not in messages
    assert "server trace" not in messages
    assert messages.count("server info") == 1
    assert "application debug" not in messages


def test_pool_failure_uses_one_json_record(
    capsys: pytest.CaptureFixture[str],
) -> None:
    Config("unused:app", log_config=LOG_CONFIG)
    _console(capsys)  # 分开核对引导输出和本次异常。
    source = logging.getLogger("sqlalchemy.pool.impl.AsyncAdaptedQueuePool")
    try:
        raise RuntimeError("pool failure")
    except RuntimeError:
        source.exception("Exception terminating connection")

    records = _console(capsys)
    assert len(records) == 1
    assert records[0]["extra"]["logger_name"] == source.name
    assert records[0]["exception"]["type"] == "RuntimeError"


@pytest.mark.asyncio
@pytest.mark.parametrize("sql_logging_enabled", [True, False])
@pytest.mark.parametrize("slow_query", [True, False])
async def test_api_sql_statement_logs_follow_application_config(
    sql_logging_enabled: bool,
    slow_query: bool,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    write_template(tmp_path, Path(LOG_CONFIG).parents[1])
    config_path = tmp_path / "configs/app.toml"
    config = config_path.read_text().replace('type = "postgresql"', 'type = "sqlite"')
    config = config.replace('database = "fastapi_fullstack"', 'database = ":memory:"')
    config = config.replace(
        "slow_query_threshold_seconds = 0.5",
        f"slow_query_threshold_seconds = {0.0 if slow_query else 60.0}",
    )
    if sql_logging_enabled:
        config = config.replace(
            "sql_statements_enabled = false", "sql_statements_enabled = true"
        ).replace("file_enabled = false", 'file_enabled = true\nbase_dir = "logs"')
        config = config.replace("debug = false", "debug = true")
    config_path.write_text(config)
    settings = load_config(tmp_path, Settings)
    Config("unused:app", log_config=LOG_CONFIG)
    monkeypatch.setattr(app_module, "init_async_redis", MagicMock())
    monkeypatch.setattr(app_module, "close_async_redis", AsyncMock())
    monkeypatch.setattr(app_module, "probe_connections", AsyncMock())
    source = logging.getLogger("sqlalchemy.engine")
    original_state = (source.handlers[:], source.level, source.propagate)
    app = app_module.create_app(settings)

    async with app_module.lifespan(app):
        async with app_module.get_session() as session:
            result = await session.execute(
                text("SELECT :value AS log_probe"), {"value": "private-value"}
            )
            assert result.scalar_one() == "private-value"

    captured = capsys.readouterr()
    records = [json.loads(line)["record"] for line in captured.err.splitlines()]
    statements = [record for record in records if "AS log_probe" in record["message"]]
    assert len(statements) == int(sql_logging_enabled)
    warnings = [r for r in records if r["extra"].get("event") == "database.slow_query"]
    assert bool(warnings) is slow_query
    for warning in warnings:
        assert warning["message"].startswith("SLOW SQL (")
        assert warning["extra"]["database_role"] == "primary"
        assert "log_probe" not in str(warning)
    if sql_logging_enabled:
        assert statements[0]["level"]["name"] == "INFO"
        assert statements[0]["extra"]["logger_name"].startswith("sqlalchemy.engine.")
        file_records = _read_records(settings.log)
        assert [
            record["message"]
            for record in file_records
            if "AS log_probe" in record["message"]
        ] == [statements[0]["message"]]
    assert "private-value" not in captured.err
    assert "AS log_probe" not in captured.out
    assert "AS log_probe" not in caplog.text
    assert (source.handlers, source.level, source.propagate) == original_state


@pytest.mark.asyncio
async def test_failed_initialization_restores_console_and_original_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_template(tmp_path, Path(LOG_CONFIG).parents[1])
    settings = load_config(tmp_path, Settings)
    settings.log.file_enabled = True
    settings.log.base_dir = tmp_path / "not-a-directory"
    settings.log.base_dir.touch()
    Config("unused:app", log_config=LOG_CONFIG)
    app = app_module.create_app(settings)
    with pytest.raises(FileExistsError):
        async with app_module.lifespan(app):
            pytest.fail("unexpected startup")
    await logging_module.complete_api_logging()
    assert not logger_module.is_logger_initialized()
    logging.getLogger("uvicorn.error").error("failed startup")
    records = _console(capsys)
    assert [r["message"] for r in records].count("failed startup") == 1
    assert all("app" not in r["extra"] for r in records)


def test_uvicorn_access_omits_query_only_for_its_handler(
    capsys: pytest.CaptureFixture[str],
) -> None:
    Config("unused:app", log_config=LOG_CONFIG, access_log=True)
    access = logging.getLogger("uvicorn.access")
    record = access.makeRecord(
        access.name,
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("local", "GET", "/items?marker=private", "1.1", 200),
        None,
    )
    access.handle(record)
    assert "marker=private" in record.getMessage()
    assert _console(capsys)[-1]["message"] == 'local - "GET /items HTTP/1.1" 200'


def test_asgi_trace_logs_only_event_metadata(
    capsys: pytest.CaptureFixture[str],
) -> None:
    Config("unused:app", log_config=LOG_CONFIG, log_level="trace")
    init_logger(log_format=LogFormat.JSON, level="TRACE", enqueue=False)
    scope = {
        "type": "http",
        "method": "GET",
        "query_string": b"private-query",
        "state": {"context": "private-context"},
    }
    logging.getLogger("uvicorn.asgi").log(
        5, "%s [%d] Started scope=%s", "ASGI", 1, scope
    )
    record = _console(capsys)[-1]
    assert record["level"]["name"] == "TRACE"
    assert "GET" in record["message"] and "private-" not in str(record)
    assert scope["query_string"] == b"private-query"


@pytest.mark.asyncio
async def test_lifespan_uses_clean_console_after_failed_reconfiguration(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_template(tmp_path, Path(LOG_CONFIG).parents[1])
    settings = load_config(tmp_path, Settings)
    settings.log.file_enabled = True
    settings.log.base_dir = tmp_path / "blocked"
    settings.log.base_dir.touch()
    init_logger(log_format=LogFormat.JSON, enqueue=False, extra={"app": "prior"})
    with pytest.raises(FileExistsError):
        async with app_module.lifespan(app_module.create_app(settings)):
            pytest.fail("unexpected startup")
    assert not logger_module.is_logger_initialized()
    logger.info("fallback")
    last = _console(capsys)[-1]
    assert last["message"] == "fallback"
    assert "app" not in last["extra"]


@pytest.mark.asyncio
async def test_fallback_failure_preserves_startup_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_template(tmp_path, Path(LOG_CONFIG).parents[1])
    app = app_module.create_app(load_config(tmp_path, Settings))
    startup_error = OSError("output unavailable")
    monkeypatch.setattr(app_module, "init_logger", MagicMock(side_effect=startup_error))
    monkeypatch.setattr(
        logging_module.LoggerHandler,
        "setup",
        MagicMock(side_effect=RuntimeError("console unavailable")),
    )
    with pytest.raises(OSError) as caught:
        async with app_module.lifespan(app):
            pytest.fail("unexpected startup")
    assert caught.value is startup_error
    assert any("RuntimeError" in note for note in startup_error.__notes__)


@pytest.mark.asyncio
async def test_preflight_rejection_does_not_replace_active_output(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_template(tmp_path, Path(LOG_CONFIG).parents[1])
    settings = load_config(tmp_path, Settings)
    settings.log.file_enabled = True
    settings.log.base_dir = None
    init_logger(log_format=LogFormat.JSON, enqueue=False, extra={"app": "prior"})
    previous = logger_module.get_logger_manager()
    with pytest.raises(ValueError, match="base_log_dir"):
        async with app_module.lifespan(app_module.create_app(settings)):
            pytest.fail("unexpected startup")
    assert logger_module.get_logger_manager() is previous
    logger.info("prior output")
    assert _console(capsys)[-1]["extra"]["app"] == "prior"
