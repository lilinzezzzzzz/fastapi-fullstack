"""FastAPI 异常处理与 HTTP 200 错误信封的遥测记录。"""

import time

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import Response
from opentelemetry import _logs, trace
from opentelemetry.trace import StatusCode

from app.core import AppException, errors
from libs.api_response import error_response
from libs.logger import logger

HANDLED_EXCEPTIONS = (AppException, RequestValidationError)


def exception_response(exc: Exception, *, logs_enabled: bool = False) -> Response:
    """返回 HTTP 200 错误信封，并记录框架无法从响应状态判断的失败。"""
    # 原始异常可能包含整个请求体、驱动参数或上游响应。遥测也只记录类型。
    kind = type(exc).__name__
    request_span = trace.get_current_span()
    if request_span.is_recording():
        request_span.add_event("exception", {"exception.type": kind})
        request_span.set_status(StatusCode.ERROR, kind)

    if isinstance(exc, AppException):
        logger.warning(
            "Business exception, code={error_code}",
            event="http.business_exception",
            error_code=exc.error.code,
            error_type=kind,
        )
        return error_response(error=exc.error, message=exc.message)

    if isinstance(exc, RequestValidationError):
        logger.warning(
            "Validation failed, errors={error_count}",
            event="http.validation_failed",
            error_count=len(exc.errors()),
            error_type=kind,
            error_code=errors.BadRequest.code,
        )
        return error_response(error=errors.BadRequest)

    logger.error(
        "Unexpected exception, type={error_type}",
        event="http.unexpected_exception",
        error_type=kind,
    )
    if logs_enabled:
        # 异常已被 recorder 处理，框架外层观察器不会收到，需要在此记录。
        try:
            _logs.get_logger(
                __name__,
                logger_provider=_logs.get_logger_provider(),
            ).emit(
                attributes={"exception.type": kind},
                event_name="http.server.request.exception",
                timestamp=time.time_ns(),
                severity_number=_logs.SeverityNumber.ERROR,
                severity_text="ERROR",
                body="Unhandled exception in request",
            )
        except Exception as error:
            logger.warning(
                "Failed to emit OTel exception log, type={error_type}",
                event="telemetry.log.failed",
                error_type=type(error).__name__,
            )
    return error_response(error=errors.InternalServerError)


async def request_exception_handler(_request: Request, exc: Exception) -> Response:
    """通过 FastAPI exception handler 处理业务错误和请求校验错误。"""
    return exception_response(exc)
