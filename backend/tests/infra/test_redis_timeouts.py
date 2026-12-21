"""业务 Redis 在命令已发送但对端不回复时，必须有界失败且不能重发。"""

import asyncio
from types import SimpleNamespace

import pytest
from redis.exceptions import TimeoutError as RedisTimeout

from app.infra.redis import connection
from libs.redis import RedisOperationError


@pytest.mark.asyncio
@pytest.mark.parametrize("command", ["GET", "SET"])
async def test_business_redis_silent_peer(
    monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    requests: list[bytes] = []
    finished = asyncio.Event()

    async def serve(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            while line := await reader.readline():
                parts = []
                for _ in range(int(line[1:])):
                    length = int((await reader.readline())[1:])
                    parts.append(await reader.readexactly(length))
                    await reader.readexactly(2)
                if parts[0] == b"CLIENT":
                    writer.write(b"+OK\r\n")
                    await writer.drain()
                else:
                    requests.append(parts[0])
        finally:
            writer.close()
            await writer.wait_closed()
            finished.set()

    async with await asyncio.start_server(serve, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        monkeypatch.setattr(
            connection,
            "settings",
            SimpleNamespace(
                redis_url=f"redis://127.0.0.1:{port}/0",
                redis=SimpleNamespace(
                    connect_timeout_seconds=2, socket_timeout_seconds=1
                ),
            ),
        )
        connection.init_async_redis()
        try:
            async with asyncio.timeout(4):
                with pytest.raises(RedisOperationError) as caught:
                    if command == "GET":
                        await connection.redis_client.get_value("probe")
                    else:
                        await connection.redis_client.set_value("probe", "value", ex=30)
                assert isinstance(caught.value.__cause__, RedisTimeout)
                await finished.wait()
                assert requests == [command.encode()]
                assert connection._redis_pool is not None
                assert (
                    connection._redis_pool.connection_kwargs["socket_connect_timeout"]
                    == 2
                )
        finally:
            await connection.close_async_redis()
