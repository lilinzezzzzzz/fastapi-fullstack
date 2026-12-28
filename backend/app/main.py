import asyncio
from collections.abc import AsyncGenerator, Callable
from contextlib import AbstractAsyncContextManager, AsyncExitStack, asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from opentelemetry.trace import Tracer, TracerProvider
from opentelemetry.util.types import Attributes
from sqlalchemy import text
from starlette.routing import BaseRoute, Match, Route
from starlette.types import Scope

from app.config import Settings, init_settings, reset_settings
from app.infra.database import (
    check_database_head,
    check_database_revision,
    close_async_db,
    get_session,
    init_async_db,
)
from app.infra.lifecycle import close_resources
from app.infra.logging import (
    complete_api_logging,
    intercept_sql_statements,
    restore_uvicorn_console,
)
from app.infra.redis import close_async_redis, get_redis, init_async_redis
from app.infra.signature import (
    init_signature_auth_handler,
    reset_signature_auth_handler,
)
from libs.lazy_proxy import lazy_proxy
from libs.logger import init_logger, logger
from libs.tracing import init_tracing, shutdown_tracing
from libs.tracing.otel import get_runtime_provider

type Resources = Callable[[], AbstractAsyncContextManager[None]]


class _RuntimeTracerProvider(TracerProvider):
    """FastAPI 会缓存 tracer，因此将实际 tracer 的解析延迟到使用时。"""

    def get_tracer(
        self,
        instrumenting_module_name: str,
        instrumenting_library_version: str | None = None,
        schema_url: str | None = None,
        attributes: Attributes = None,
    ) -> Tracer:
        return lazy_proxy(
            lambda: get_runtime_provider().get_tracer(
                instrumenting_module_name,
                instrumenting_library_version,
                schema_url=schema_url,
                attributes=attributes,
            )
        )


def create_app(
    settings: Settings,
    *,
    routes: Callable[[FastAPI], None] | None = None,
    resources: Resources | None = None,
    history: Path | None = None,
) -> FastAPI:
    """显式选择配置、业务路由与扩展资源，启动前完成全部路由冲突检查。"""
    app_config = settings.app
    app = FastAPI(
        debug=settings.debug,
        title=app_config.title,
        version=app_config.version,
        docs_url=app_config.docs_url,
        redoc_url=app_config.redoc_url,
        openapi_url=app_config.openapi_url,
        swagger_ui_oauth2_redirect_url=app_config.swagger_ui_oauth2_redirect_url,
        lifespan=lifespan,
        telemetry={
            "tracing": settings.otel.tracing_enabled,
            "tracer_provider": (
                _RuntimeTracerProvider() if settings.otel.tracing_enabled else None
            ),
            "operation_spans": settings.otel.operation_spans_enabled,
            "metrics": settings.otel.metrics_enabled,
            "logs": settings.otel.logs_enabled,
            # Settings 校验当前自管 exporter 模式只允许关闭自动配置。
            "auto_configure": settings.otel.auto_configure,
        },
    )

    documentation_routes = list(app.routes)
    app.state.config = settings
    app.state.history = history or settings.app_root / "migrations"
    app.state.resources = resources
    app.state.ready = False
    register_health(app)
    (routes or register_router)(app)
    _validate_documentation_routes(
        documentation_routes,
        app.routes[len(documentation_routes) :],
    )
    register_exception(app)
    register_middleware(app)

    return app


def _validate_documentation_routes(
    documentation_routes: list[BaseRoute],
    application_routes: list[BaseRoute],
) -> None:
    """防止匿名文档入口遮蔽业务路由，包括动态路径及尾斜杠重定向。"""
    for documentation_route in documentation_routes:
        if not isinstance(documentation_route, Route):
            continue
        paths = {
            documentation_route.path,
            documentation_route.path.rstrip("/") or "/",
            f"{documentation_route.path.rstrip('/')}/",
        }
        for route in application_routes:
            for path in paths:
                scope: Scope = {"type": "http", "path": path, "method": "GET"}
                match, _ = route.matches(scope)
                if match != Match.NONE:
                    raise ValueError(
                        f"Documentation route {documentation_route.path!r} "
                        "conflicts with an application route"
                    )


def register_router(app: FastAPI) -> None:
    """默认应用只提供基础认证，不挂载示例业务。"""
    from app.routers import api

    app.include_router(api.build_router())


async def probe_connections(*, sqlite: bool) -> None:
    """PostgreSQL 版本查询已验证主库连接，只有 SQLite 需要额外探测。"""
    async with asyncio.timeout(2):
        if sqlite:
            async with get_session() as session:
                await session.execute(text("SELECT 1"))
        async with get_redis() as client:
            if not await client.ping():
                raise RuntimeError("Redis unavailable")


def register_health(app: FastAPI) -> None:
    @app.get("/health/live", include_in_schema=False)
    async def live() -> dict[str, str]:
        return {"status": "live"}

    @app.get("/health/ready", include_in_schema=False)
    async def ready() -> JSONResponse:
        if app.state.ready:
            try:
                async with asyncio.timeout(2):
                    head = app.state.expected_head
                    if head is not None:
                        await check_database_head(head)
                    await probe_connections(sqlite=head is None)
            except Exception:
                logger.warning("Dependency probe failed")
            else:
                if app.state.ready:
                    return JSONResponse({"status": "ready"})
        return JSONResponse({"status": "unavailable"}, status_code=503)


def register_exception(app: FastAPI):
    from app.middlewares.exceptions import HANDLED_EXCEPTIONS, request_exception_handler

    for error_type in HANDLED_EXCEPTIONS:
        app.add_exception_handler(error_type, request_exception_handler)


def register_middleware(app: FastAPI) -> None:
    settings: Settings = app.state.config
    # 4. GZip 中间件：压缩响应，提高传输效率
    from starlette.middleware.gzip import GZipMiddleware

    app.add_middleware(GZipMiddleware)

    # 3. Endpoint Guard 中间件：配置化禁用指定 endpoint，避免进入认证和业务处理
    from app.middlewares.endpoint_guard import (
        ASGIEndpointGuardMiddleware,
        new_endpoint_guard_rule_provider,
    )

    provider = new_endpoint_guard_rule_provider(settings)
    if settings.endpoint_guard.source in ("redis", "settings+redis"):
        app.state.guard_provider = provider
        provider = lazy_proxy(lambda: app.state.guard_provider)
    app.add_middleware(
        ASGIEndpointGuardMiddleware,
        enabled=settings.endpoint_guard.enabled,
        provider=provider,
    )

    # 2. CORS 中间件：处理跨域请求
    if settings.cors.origins:
        from starlette.middleware.cors import CORSMiddleware

        app.add_middleware(
            CORSMiddleware,
            allow_credentials=True,
            allow_origins=settings.cors.origins,
            allow_methods=["*"],
            allow_headers=["*"],
            expose_headers=["traceparent"],
        )

    # 1. 日志中间件：记录请求和响应的日志，监控 API 性能和请求流
    from app.middlewares import ASGIRecordMiddleware

    app.add_middleware(
        ASGIRecordMiddleware,
        tracing_enabled=settings.otel.tracing_enabled,
        logs_enabled=settings.otel.logs_enabled,
    )


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
    settings: Settings = _app.state.config
    init_settings(settings)
    cleanup = AsyncExitStack()
    cleanup.callback(reset_settings)
    try:
        try:
            output_logger = init_logger(
                level=settings.log.level,
                log_format=settings.log.format,
                base_log_dir=settings.log.base_dir,
                file_enabled=settings.log.file_enabled,
                console_enabled=settings.log.console_enabled,
                extra={
                    "app": settings.app.name,
                    "environment": settings.app.environment,
                },
            )
        except Exception as exc:
            restore_uvicorn_console(exc)
            raise
        cleanup.push_async_callback(complete_api_logging)
        if settings.log.sql_statements_enabled:
            cleanup.enter_context(intercept_sql_statements(output_logger))
        init_tracing(
            enabled=settings.otel.tracing_enabled,
            service_name=settings.otel.service_name,
            otlp_traces_endpoint=(
                str(settings.otel.exporter_otlp_traces_endpoint)
                if settings.otel.exporter_otlp_traces_endpoint is not None
                else None
            ),
            exporter_timeout_seconds=settings.otel.exporter_otlp_timeout_seconds,
        )
        cleanup.callback(shutdown_tracing)

        # 先登记清理，覆盖初始化中途已创建部分连接的失败路径。
        cleanup.push_async_callback(close_async_db)
        init_async_db()
        async with asyncio.timeout(10):
            _app.state.expected_head = await check_database_revision(_app.state.history)
        cleanup.push_async_callback(close_async_redis)
        init_async_redis()
        await probe_connections(sqlite=_app.state.expected_head is None)
        cleanup.callback(reset_signature_auth_handler)
        init_signature_auth_handler()

        # 同一应用可多次启动，不能沿用上次的 Redis 规则或故障回退缓存。
        if hasattr(_app.state, "guard_provider"):
            from app.middlewares.endpoint_guard import new_endpoint_guard_rule_provider

            _app.state.guard_provider = new_endpoint_guard_rule_provider(settings)

        # 扩展上下文可能绑定当前任务，先在原任务退出，再保护连接清理。
        async with AsyncExitStack() as extensions:
            if _app.state.resources is not None:
                await extensions.enter_async_context(_app.state.resources())
            _app.state.ready = True
            logger.info("lifespan init completed, Application will start.")
            try:
                yield
            finally:
                _app.state.ready = False
                logger.warning("Application is about to close.")
    finally:
        await close_resources(cleanup)
