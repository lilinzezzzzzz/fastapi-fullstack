"""单块超时契约独立于开发示例。"""

import asyncio
from collections.abc import AsyncGenerator

import anyio
import pytest

from app.core.errors import StreamError, StreamTimeoutError
from app.core.stream import stream_with_chunk_control


async def _stall_after_first() -> AsyncGenerator[str]:
    yield "first"
    await anyio.sleep_forever()


@pytest.mark.asyncio
async def test_chunk_timeout_stops_stream() -> None:
    stream = stream_with_chunk_control(_stall_after_first(), chunk_timeout=0.05)
    frames = [frame async for frame in stream]
    assert len(frames) == 2
    assert frames[0] == "first" and "40800" in frames[1]


@pytest.mark.asyncio
async def test_non_sse_timeout_raises_with_chunk_budget() -> None:
    stream = stream_with_chunk_control(
        _stall_after_first(),
        chunk_timeout=0.05,
        is_sse=False,
    )
    iterator = aiter(stream)
    assert await anext(iterator) == "first"
    with pytest.raises(StreamTimeoutError) as error:
        await anext(iterator)
    assert error.value.timeout == 0.05


@pytest.mark.asyncio
async def test_non_sse_error_preserves_original_exception() -> None:
    failure = ValueError("upstream failure")

    async def chunks() -> AsyncGenerator[str]:
        yield "first"
        raise failure

    stream = stream_with_chunk_control(chunks(), chunk_timeout=1, is_sse=False)
    iterator = aiter(stream)
    assert await anext(iterator) == "first"
    with pytest.raises(StreamError) as error:
        await anext(iterator)
    assert error.value.original_error is failure
    assert error.value.__cause__ is failure


@pytest.mark.asyncio
async def test_caller_cancellation_propagates_while_waiting_for_chunk() -> None:
    waiting = asyncio.Event()

    async def chunks() -> AsyncGenerator[str]:
        yield "first"
        waiting.set()
        await anyio.sleep_forever()

    async def consume() -> list[str]:
        stream = stream_with_chunk_control(chunks(), chunk_timeout=10)
        return [frame async for frame in stream]

    async with asyncio.timeout(2), asyncio.TaskGroup() as group:
        task = group.create_task(consume())
        await waiting.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task


@pytest.mark.asyncio
async def test_normal_end_has_no_extra_frame() -> None:
    async def chunks() -> AsyncGenerator[str]:
        yield "first"
        yield "last"

    stream = stream_with_chunk_control(chunks(), chunk_timeout=1)
    assert [frame async for frame in stream] == ["first", "last"]
