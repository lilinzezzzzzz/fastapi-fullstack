import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import anyio
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from opentelemetry import trace
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import SpanKind

import app.main as app_module
import app.middlewares.endpoint_guard as endpoint_guard_module
import app.middlewares.recorder as recorder_module
import libs.tracing.otel as otel_runtime
from app.config import AppSettings, EndpointGuardSource
from app.schemas.endpoint_guard import EndpointGuardRule
from libs.tracing import span_context


@pytest.fixture
def lifecycle_events(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    events: list[str] = []
    monkeypatch.setattr(app_module, "probe_connections", AsyncMock())
    for name in (
        "init_settings",
        "init_logger",
        "init_tracing",
        "init_async_db",
        "init_async_redis",
        "init_signature_auth_handler",
    ):
        monkeypatch.setattr(app_module, name, MagicMock())

    monkeypatch.setattr(app_module, "check_database_revision", AsyncMock())
    for name in (
        "close_async_redis",
        "close_async_db",
    ):

        async def close_resource(event: str = name) -> None:
            await anyio.sleep(0)
            events.append(event)

        monkeypatch.setattr(app_module, name, AsyncMock(side_effect=close_resource))

    monkeypatch.setattr(
        app_module,
        "shutdown_tracing",
        MagicMock(side_effect=lambda: events.append("shutdown_tracing")),
    )

    async def complete() -> None:
        await anyio.sleep(0)
        events.append("logger.complete")

    monkeypatch.setattr(
        app_module,
        "complete_api_logging",
        AsyncMock(side_effect=complete),
    )
    logger = MagicMock()
    monkeypatch.setattr(app_module, "logger", logger)
    return events


def _application() -> FastAPI:
    app = FastAPI()
    app.state.config = MagicMock()
    app.state.history = Path("/test/migrations")
    app.state.resources = None
    return app


_CLEANUP_ORDER = [
    "close_async_redis",
    "close_async_db",
    "shutdown_tracing",
    "logger.complete",
]


@pytest.mark.asyncio
async def test_fastapi_shutdown_waits_for_enqueued_logs(
    lifecycle_events: list[str],
) -> None:
    async with app_module.lifespan(_application()):
        pass

    assert lifecycle_events == _CLEANUP_ORDER


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [ValueError("application failed"), asyncio.CancelledError()],
)
async def test_fastapi_cleans_up_and_propagates_body_failure(
    lifecycle_events: list[str],
    error: BaseException,
) -> None:
    with pytest.raises(type(error)) as exc:
        async with app_module.lifespan(_application()):
            raise error

    assert exc.value is error
    assert lifecycle_events == _CLEANUP_ORDER


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failed_init,expected_cleanup",
    [
        ("init_tracing", ["logger.complete"]),
        ("init_async_db", _CLEANUP_ORDER[1:]),
        ("check_database_revision", _CLEANUP_ORDER[1:]),
        ("init_async_redis", _CLEANUP_ORDER),
        ("init_signature_auth_handler", _CLEANUP_ORDER),
    ],
)
async def test_fastapi_cleans_up_after_partial_startup(
    lifecycle_events: list[str],
    failed_init: str,
    expected_cleanup: list[str],
) -> None:
    error = RuntimeError("startup failed")
    getattr(app_module, failed_init).side_effect = error

    with pytest.raises(RuntimeError, match="startup failed") as exc:
        async with app_module.lifespan(_application()):
            pytest.fail("Failed startup must not yield")

    assert exc.value is error
    assert lifecycle_events == expected_cleanup


@pytest.mark.asyncio
@pytest.mark.parametrize("failed_cleanup", _CLEANUP_ORDER[:-1])
async def test_fastapi_continues_cleanup_after_close_failure(
    lifecycle_events: list[str],
    failed_cleanup: str,
) -> None:
    error = RuntimeError("cleanup failed")
    getattr(app_module, failed_cleanup).side_effect = error

    with pytest.raises(RuntimeError, match="cleanup failed") as exc:
        async with app_module.lifespan(_application()):
            pass

    assert exc.value is error
    assert lifecycle_events == [
        name for name in _CLEANUP_ORDER if name != failed_cleanup
    ]


@pytest.mark.asyncio
async def test_fastapi_waits_for_cleanup_under_anyio_cancellation(
    lifecycle_events: list[str],
) -> None:
    with anyio.CancelScope() as scope:
        async with app_module.lifespan(_application()):
            scope.cancel()
            await anyio.sleep(0)

    assert scope.cancelled_caught
    assert lifecycle_events == _CLEANUP_ORDER


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "close_name",
    ["close_async_redis", "close_async_db", "logger.complete"],
)
@pytest.mark.parametrize("cancel_count", [1, 2])
async def test_fastapi_finishes_resource_close_before_propagating_task_cancel(
    lifecycle_events: list[str],
    monkeypatch: pytest.MonkeyPatch,
    close_name: str,
    cancel_count: int,
) -> None:
    entered_close = asyncio.Event()
    release_close = asyncio.Event()

    async def close_resource() -> None:
        entered_close.set()
        await release_close.wait()
        lifecycle_events.append(close_name)

    if close_name == "logger.complete":
        monkeypatch.setattr(app_module, "complete_api_logging", close_resource)
    else:
        monkeypatch.setattr(app_module, close_name, close_resource)

    async def run_lifespan() -> None:
        async with app_module.lifespan(_application()):
            pass

    task = asyncio.create_task(run_lifespan())
    await entered_close.wait()
    try:
        for _ in range(cancel_count):
            task.cancel()
            await asyncio.sleep(0)
    finally:
        release_close.set()
        with pytest.raises(asyncio.CancelledError):
            await task

    assert lifecycle_events == _CLEANUP_ORDER


@pytest.mark.asyncio
async def test_fastapi_preserves_cleanup_failure_after_task_cancellation(
    lifecycle_events: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    entered_close = asyncio.Event()
    release_close = asyncio.Event()
    error = RuntimeError("Redis close failed")

    async def close_redis() -> None:
        entered_close.set()
        await release_close.wait()
        raise error

    monkeypatch.setattr(app_module, "close_async_redis", close_redis)

    async def run_lifespan() -> None:
        async with app_module.lifespan(_application()):
            pass

    task = asyncio.create_task(run_lifespan())
    await entered_close.wait()
    task.cancel()
    release_close.set()
    with pytest.raises(RuntimeError, match="Redis close failed") as exc:
        await task

    assert exc.value is error
    assert isinstance(error.__context__, asyncio.CancelledError)
    assert lifecycle_events == [
        name for name in _CLEANUP_ORDER if name != "close_async_redis"
    ]


@pytest.mark.asyncio
async def test_fastapi_cleans_up_when_task_cancel_precedes_cleanup_worker(
    lifecycle_events: list[str],
) -> None:
    async def run_lifespan() -> None:
        async with app_module.lifespan(_application()):
            task = asyncio.current_task()
            assert task is not None
            asyncio.get_running_loop().call_soon(task.cancel)

    with pytest.raises(asyncio.CancelledError):
        await asyncio.create_task(run_lifespan())

    assert lifecycle_events == _CLEANUP_ORDER


@pytest.mark.asyncio
async def test_fastapi_preserves_body_and_multiple_cleanup_failures(
    lifecycle_events: list[str],
) -> None:
    body_error = ValueError("application failed")
    redis_error = RuntimeError("Redis close failed")
    db_error = LookupError("database close failed")
    app_module.close_async_redis.side_effect = redis_error
    app_module.close_async_db.side_effect = db_error

    with pytest.raises(LookupError) as exc:
        async with app_module.lifespan(_application()):
            raise body_error

    assert exc.value is db_error
    assert db_error.__context__ is redis_error
    assert redis_error.__context__ is body_error
    assert lifecycle_events == [
        "shutdown_tracing",
        "logger.complete",
    ]


def test_fastapi_lifespan_owns_one_exporter_and_native_request_spans(
    lifecycle_events: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    exporter = InMemorySpanExporter()
    shutdown_exporter = MagicMock(wraps=exporter.shutdown)
    monkeypatch.setattr(exporter, "shutdown", shutdown_exporter)
    exporter_factory = MagicMock(return_value=exporter)
    monkeypatch.setattr(otel_runtime, "OTLPSpanExporter", exporter_factory)
    monkeypatch.setattr(otel_runtime, "BatchSpanProcessor", SimpleSpanProcessor)
    current_provider = [trace.get_tracer_provider()]
    monkeypatch.setattr(trace, "get_tracer_provider", lambda: current_provider[0])
    monkeypatch.setattr(
        trace,
        "set_tracer_provider",
        lambda provider: current_provider.__setitem__(0, provider),
    )
    monkeypatch.setattr(app_module, "init_tracing", otel_runtime.init_tracing)
    monkeypatch.setattr(recorder_module, "logger", MagicMock())
    endpoint = "http://collector.invalid/v1/traces"
    settings = MagicMock()
    settings.debug = True
    settings.endpoint_guard.enabled = False
    settings.app = AppSettings(
        name="test-agent",
        environment="test",
        title="test-agent-backend",
        version="0.1.0",
        docs_enabled=True,
        redoc_enabled=True,
        openapi_enabled=True,
        docs_path="/docs",
        redoc_path="/redoc",
        openapi_path="/openapi.json",
    )
    settings.otel.tracing_enabled = True
    settings.otel.operation_spans_enabled = True
    settings.otel.metrics_enabled = False
    settings.otel.logs_enabled = False
    settings.otel.auto_configure = False
    settings.otel.service_name = "test-agent-backend"
    settings.otel.exporter_otlp_traces_endpoint = endpoint
    settings.otel.exporter_otlp_timeout_seconds = 3.5
    settings.cors.origins = ["https://client.example"]
    monkeypatch.setattr(
        endpoint_guard_module,
        "settings",
        SimpleNamespace(endpoint_guard=SimpleNamespace(enabled=False)),
    )
    monkeypatch.setattr(
        endpoint_guard_module,
        "new_endpoint_guard_rule_provider",
        MagicMock(),
    )
    monkeypatch.setenv("FASTAPI_OTEL_AUTO_CONFIGURE", "true")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://unused.invalid")

    def shutdown_tracing() -> None:
        otel_runtime.shutdown_tracing()
        lifecycle_events.append("shutdown_tracing")

    monkeypatch.setattr(app_module, "shutdown_tracing", shutdown_tracing)

    def register_router(app: FastAPI) -> None:
        @app.get("/ping")
        async def ping() -> dict[str, bool]:
            async with span_context("business.ping"):
                return {"ok": True}

    monkeypatch.setattr(app_module, "register_router", register_router)
    app = app_module.create_app(settings)
    try:
        with TestClient(app) as client:
            response = client.get("/ping", headers={"Origin": "https://client.example"})
            assert response.status_code == 200
            assert response.json() == {"ok": True}
            assert (
                response.headers["Access-Control-Allow-Origin"]
                == "https://client.example"
            )
            assert (
                "traceparent"
                in response.headers["Access-Control-Expose-Headers"].lower()
            )
    finally:
        otel_runtime.shutdown_tracing()

    finished = {span.name: span for span in exporter.get_finished_spans()}
    root = finished["GET /ping"]
    business = finished["business.ping"]
    assert sum(span.kind is SpanKind.SERVER for span in finished.values()) == 1
    assert business.parent is not None
    assert business.parent.span_id == finished["fastapi.endpoint"].context.span_id
    assert response.headers["traceparent"] == (
        f"00-{root.context.trace_id:032x}-{root.context.span_id:016x}-{int(root.context.trace_flags):02x}"
    )
    assert root.context.trace_flags.sampled
    assert "X-Trace-ID" not in response.headers
    exporter_factory.assert_called_once_with(endpoint=endpoint, timeout=3.5)
    shutdown_exporter.assert_called_once_with()
    assert lifecycle_events == _CLEANUP_ORDER

    # 同一应用实例再次启动，原生请求 Span 和业务 Span 都应进入新 exporter。
    second = InMemorySpanExporter()
    exporter_factory.return_value = second
    with TestClient(app) as client:
        again = client.get("/ping")
        assert again.status_code == 200
    restarted = {span.name: span for span in second.get_finished_spans()}
    assert "GET /ping" in restarted
    new_root = restarted["GET /ping"]
    assert new_root.context.trace_id != root.context.trace_id
    assert restarted["business.ping"].context.trace_id == new_root.context.trace_id
    parent = restarted["business.ping"].parent
    assert parent is not None
    assert parent.span_id == restarted["fastapi.endpoint"].context.span_id
    assert f"{new_root.context.trace_id:032x}" in again.headers["traceparent"]
    assert exporter_factory.call_count == 2
    shutdown_exporter.assert_called_once_with()
    assert lifecycle_events == _CLEANUP_ORDER * 2


@pytest.mark.parametrize("source", ["redis", "settings+redis"])
def test_guard_rule_cache_is_local_to_one_lifespan(
    lifecycle_events: list[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    source: EndpointGuardSource,
) -> None:
    from app.cache.endpoint_guard import EndpointGuardCache
    from app.config import Settings, init_settings, load_config
    from tests.config.test_config import write_template

    write_template(tmp_path, Path(__file__).resolve().parents[2])
    config = load_config(tmp_path, Settings)
    config.otel.tracing_enabled = False
    monkeypatch.setattr(app_module, "init_settings", init_settings)
    config.endpoint_guard.enabled = True
    config.endpoint_guard.source = source
    config.endpoint_guard.rules = [
        EndpointGuardRule(id="static", methods=("POST",), path="/v1/auth/login")
    ]
    config.endpoint_guard.cache_ttl_seconds = 60
    config.endpoint_guard.fail_open = False
    read = AsyncMock(
        side_effect=[
            '[{"id":"blocked","methods":["GET"],"path":"/v1/auth/me","match_type":"exact"}]',
            RuntimeError("offline"),
            "[]",
        ]
    )
    monkeypatch.setattr(EndpointGuardCache, "get_rules_payload", read)
    application = app_module.create_app(config)
    with TestClient(application) as client:
        assert client.get("/v1/auth/me").json()["code"] == 40007
        assert client.get("/v1/auth/me").json()["code"] == 40007
        assert read.await_count == 1
    with TestClient(application) as client:
        assert client.get("/v1/auth/me").json()["code"] == 50300
        assert read.await_count == 2
    with TestClient(application) as client:
        assert client.get("/v1/auth/me").json()["code"] == 40001
        if source == "settings+redis":
            assert client.post("/v1/auth/login", json={}).json()["code"] == 40007
        assert read.await_count == 3
