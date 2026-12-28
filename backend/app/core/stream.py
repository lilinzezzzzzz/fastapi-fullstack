"""流处理工具模块

提供 SSE 流超时控制等功能。
"""

from collections.abc import AsyncIterable
from typing import cast

import anyio

from app.core.errors import StreamError, StreamTimeoutError, errors
from libs.api_response import wrap_sse_data
from libs.logger import logger


async def stream_with_chunk_control[T](
    generator: AsyncIterable[T],
    chunk_timeout: float,
    is_sse: bool = True,
) -> AsyncIterable[T]:
    """
    基于 AnyIO 的单 Chunk 超时控制。

    总超时由 Middleware 统一控制。

    Args:
        generator: 异步生成器
        chunk_timeout: 单个 chunk 超时时间（秒）
        is_sse: 是否为 SSE 格式输出
            - True: 超时/错误时 yield SSE 错误数据并记录日志
            - False: 超时/错误时抛出 StreamTimeoutError/StreamError

    Yields:
        生成器产生的数据项

    Raises:
        StreamTimeoutError: 当 is_sse=False 且 chunk 超时时抛出
        StreamError: 当 is_sse=False 且发生异常时抛出

    Examples:
        # SSE 模式（自动处理错误响应）
        async for chunk in stream_with_chunk_control(gen, chunk_timeout=30.0, is_sse=True):
            yield chunk

        # 非 SSE 模式（业务层自行处理异常）
        try:
            async for chunk in stream_with_chunk_control(gen, chunk_timeout=30.0, is_sse=False):
                yield chunk
        except StreamTimeoutError as e:
            logger.warning("Stream timeout: {timeout_seconds}s", timeout_seconds=e.timeout)
        except StreamError as e:
            logger.error("Stream error, type={error_type}", error_type=type(e.original_error).__name__)
    """
    iterator = generator.__aiter__()

    while True:
        deadline: anyio.CancelScope | None = None
        try:
            with anyio.fail_after(chunk_timeout) as deadline:
                item = await iterator.__anext__()
        except StopAsyncIteration:
            return
        except anyio.get_cancelled_exc_class():
            raise
        except Exception as exc:
            timed_out = isinstance(exc, TimeoutError)
            if not is_sse:
                if timed_out:
                    raise StreamTimeoutError(
                        f"Chunk generation timed out after {chunk_timeout}s",
                        timeout=chunk_timeout,
                    ) from None
                raise StreamError(
                    f"Stream generation error: {exc}", original_error=exc
                ) from exc

            # 上游自身的 TimeoutError 沿用历史响应码，但不能计入本层的单块超时。
            error = errors.StreamTimeout if timed_out else errors.StreamError
            if timed_out and deadline is not None and deadline.cancelled_caught:
                logger.warning(
                    "[Stream Timeout] Chunk generation timed out after {timeout_seconds}s",
                    event="http.stream.timed_out",
                    timeout_seconds=chunk_timeout,
                )
                message = (
                    f"Stream chunk timed out. No data received for {chunk_timeout}s"
                )
            else:
                logger.error(
                    "[Stream Error] type={error_type}",
                    event="http.stream.failed",
                    error_type=type(exc).__name__,
                )
                message = error.get_message("en")
            yield cast(T, wrap_sse_data({"code": error.code, "message": message}))
            return
        yield item
