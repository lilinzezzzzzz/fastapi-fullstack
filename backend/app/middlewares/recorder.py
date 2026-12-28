import time

import anyio
from fastapi.telemetry import get_telemetry_data
from opentelemetry import context as otel_context
from opentelemetry import trace
from opentelemetry.context import Context
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.middlewares.exceptions import HANDLED_EXCEPTIONS, exception_response
from libs import request_context as context
from libs.logger import logger
from libs.tracing.propagation import (
    extract_or_create_trace_context,
    trace_context_headers,
)


class ASGIRecordMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        *,
        tracing_enabled: bool = True,
        logs_enabled: bool = False,
    ) -> None:
        self.app = app
        self._tracing_enabled = tracing_enabled
        self._logs_enabled = logs_enabled

    def _resolve_otel_context(self, headers: Headers) -> Context:
        """复用原生请求 Span；未采集时独立建立请求传播身份。"""
        current_context = otel_context.get_current()
        if get_telemetry_data() is None:
            # 不继承无关调用方的活跃 Span，只使用本次请求头中的身份。
            return extract_or_create_trace_context(headers)

        current_span = trace.get_current_span(current_context)
        if self._tracing_enabled and current_span.get_span_context().is_valid:
            return current_context

        # 仅启用 Metrics/Logs 时保留框架元数据，同时替换传播身份。
        return extract_or_create_trace_context(headers, base_context=current_context)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        start_time = time.perf_counter()
        request_context = self._resolve_otel_context(Headers(scope=scope))
        span_context = trace.get_current_span(request_context).get_span_context()
        trace_id = f"{span_context.trace_id:032x}"
        traceparent = trace_context_headers(request_context)["traceparent"]
        method = scope.get("method", "GET")
        path = scope["path"]
        status_code: int | None = None
        response_finished = False
        outcome = "http.request.failed"

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code, response_finished
            if message["type"] == "http.response.start":
                status_code = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Content-Type-Options"] = "nosniff"
                # 接口可显式声明缓存策略，其他响应默认禁止 HTTP 缓存存储。
                headers.setdefault("Cache-Control", "no-store")
                headers["X-Process-Time"] = str(time.perf_counter() - start_time)
                headers["traceparent"] = traceparent
            await send(message)
            if message["type"] == "http.response.pathsend" or (
                message["type"] == "http.response.body"
                and not message.get("more_body", False)
            ):
                response_finished = True

        async def dispatch() -> bool:
            """路由和中间件的预期拒绝都以完整发送错误信封为完成条件。"""
            try:
                await self.app(scope, receive, send_wrapper)
            except Exception as exc:
                error_resp = exception_response(exc, logs_enabled=self._logs_enabled)
                if status_code is not None:
                    logger.critical(
                        "Response already started, cannot send error response.",
                        event="http.response.already_started",
                        status_code=status_code,
                    )
                    return False
                await error_resp(scope, receive, send_wrapper)
                if not isinstance(exc, HANDLED_EXCEPTIONS):
                    return False
            return response_finished

        otel_token = otel_context.attach(request_context)
        try:
            context.init(trace_id=trace_id)
            client = scope.get("client")
            client_host = client[0] if client else "unknown"
            logger.debug(
                "access log, ip={client_ip}, method={method}, path={path}",
                event="http.request.started",
                client_ip=client_host,
                method=method,
                path=path,
            )
            if await dispatch():
                outcome = "http.request.completed"
        except anyio.get_cancelled_exc_class():
            outcome = "http.request.cancelled"
            raise
        finally:
            try:
                logger.log(
                    "ERROR" if outcome == "http.request.failed" else "INFO",
                    "response log, {event}, method={method}, path={path}, "
                    "status={status_code}, elapsed={elapsed_ms:.2f}ms",
                    event=outcome,
                    method=method,
                    path=path,
                    status_code=status_code,
                    elapsed_ms=round((time.perf_counter() - start_time) * 1000, 2),
                )
            finally:
                try:
                    context.clear()
                finally:
                    otel_context.detach(otel_token)
