"""单块超时契约独立于开发示例。"""

from collections.abc import AsyncGenerator

import anyio
import pytest

from app.utils.stream import stream_with_chunk_control


@pytest.mark.asyncio
async def test_chunk_timeout_stops_stream() -> None:
    async def chunks() -> AsyncGenerator[str]:
        yield "first"
        await anyio.sleep_forever()

    stream = stream_with_chunk_control(chunks(), chunk_timeout=0.05)
    frames = [frame async for frame in stream]
    assert len(frames) == 2
    assert frames[0] == "first" and "40800" in frames[1]
