"""真实认证与用户服务，使用内存 SQLite，仅在 Redis 命令边界模拟状态。"""

import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from io import StringIO
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import pytest
from asyncpg import InvalidPasswordError
from fastapi import APIRouter, FastAPI
from httpx2 import ASGITransport, AsyncClient, Response
from loguru import logger
from redis.asyncio import Redis
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.cache.auth import AuthCache
from app.config import AccessTokenSettings
from app.dao.user import UserDao
from app.main import register_exception
from app.models.user import User
from app.routers.api import build_router
from app.services.auth import AuthService, new_auth_service
from app.services.user import UserService
from libs.redis import RedisClient, RedisOperationError
from libs.utils.timer import utc_now_naive

pytestmark = pytest.mark.asyncio


def _client(service: AuthService) -> AsyncClient:
    app = FastAPI()
    protected = APIRouter()

    @protected.get("/probe")
    async def probe() -> str:
        return "protected"

    app.include_router(build_router(protected))
    app.dependency_overrides[new_auth_service] = lambda: service
    register_exception(app)
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test/v1/")


def _check_error(response: Response, code: int) -> None:
    assert response.status_code == 200
    body = response.json()
    assert body["code"] == code
    assert body["message"]
    assert body["data"] is None
    assert "private-detail" not in response.text


@pytest.fixture
def session_cache(mock_redis: MagicMock) -> tuple[AuthCache, dict[str, str]]:
    values: dict[str, str] = {}

    def store(key: str, value: str, *, ex: int) -> bool:
        assert ex == 90
        values[key] = value
        return True

    mock_redis.set.side_effect = store
    mock_redis.get.side_effect = values.get
    mock_redis.delete.side_effect = lambda key: int(values.pop(key, None) is not None)
    mock_redis.rpush = AsyncMock(
        side_effect=AssertionError("unexpected session list write")
    )
    mock_redis.lpos = AsyncMock(
        side_effect=AssertionError("unexpected session list read")
    )
    mock_redis.lrem = AsyncMock(
        side_effect=AssertionError("unexpected session list removal")
    )

    @asynccontextmanager
    async def redis_session() -> AsyncGenerator[Redis]:
        yield mock_redis

    return AuthCache(RedisClient(redis_session), namespace="sample:test"), values


async def test_profile_ownership_and_session_lifecycle(
    db_session: async_sessionmaker[AsyncSession],
    session_cache: tuple[AuthCache, dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    log = StringIO()
    logger.add(log, serialize=True)
    access_token = AccessTokenSettings(expire_seconds=90)
    monkeypatch.setattr(
        "app.services.auth.settings",
        SimpleNamespace(auth=SimpleNamespace(access_token=access_token)),
    )
    cache, values = session_cache
    reads = 0

    @asynccontextmanager
    async def replica(autoflush: bool = True) -> AsyncGenerator[AsyncSession]:
        nonlocal reads
        reads += 1
        async with db_session(autoflush=autoflush) as session:
            yield session

    service = AuthService(
        auth_cache=cache,
        user_service=UserService(
            UserDao(session_provider=db_session, read_session_provider=replica),
        ),
    )
    async with _client(service) as client:
        alice = {"username": "alice", "password": "test-only"}
        first = await client.post(
            "auth/register", json={**alice, "phone": "13800000001"}
        )
        other = await client.post(
            "auth/register", json={**alice, "username": "bob", "phone": "13800000002"}
        )
        reads = 0
        login = await client.post("auth/login", json=alice)
        for result in (first, other, login):
            assert result.json()["code"] == 20000
        a, b, current = (result.json()["data"] for result in (first, other, login))
        assert (
            a["user"]
            == current["user"]
            == {
                "id": a["user"]["id"],
                "name": "alice",
                "phone": "13800000001",
            }
        )
        assert set(current) == {"user", "token"}
        assert a["user"]["id"] != b["user"]["id"]
        original = {"Authorization": a["token"]}
        second = {"Authorization": "Bearer " + current["token"]}
        bob = {"Authorization": b["token"]}
        async with db_session.begin() as session:
            user = await session.get(User, UUID(a["user"]["id"]))
            assert user is not None
            user.username, user.phone = "changed", "13800000003"

        updated = {"id": a["user"]["id"], "name": "changed", "phone": "13800000003"}
        me = await client.get(
            "auth/me", headers=second, params={"user_id": b["user"]["id"]}
        )
        assert me.json()["data"] == updated
        logout = await client.post("auth/logout", headers=second)
        assert logout.json()["code"] == 20000
        _check_error(await client.get("auth/me", headers=second), 40001)
        assert (await client.get("auth/me", headers=original)).json()["data"] == updated
        assert (await client.get("auth/me", headers=bob)).json()["data"] == b["user"]

        async with db_session.begin() as session:
            user = await session.get(User, UUID(a["user"]["id"]))
            assert user is not None
            user.deleted_at = utc_now_naive()

        assert f"sample:test:auth:token:{a['token']}" in values
        for path in ("auth/me", "probe"):
            _check_error(await client.get(path, headers=original), 40001)
        assert (await client.get("probe", headers=bob)).json() == "protected"
        values.pop(f"sample:test:auth:token:{b['token']}")
        _check_error(await client.get("auth/me", headers=bob), 40001)
        assert reads == 0

    content = log.getvalue()
    for private in (
        a["token"],
        b["token"],
        current["token"],
        "test-only",
        "13800000001",
        "alice",
    ):
        assert private not in content
    events = [json.loads(line)["record"]["extra"] for line in content.splitlines()]
    assert [
        (entry["event"], entry["user_id"])
        for entry in events
        if entry.get("event", "").startswith("auth.")
    ] == [
        ("auth.registration.succeeded", a["user"]["id"]),
        ("auth.registration.succeeded", b["user"]["id"]),
        ("auth.login.succeeded", current["user"]["id"]),
        ("auth.logout.succeeded", current["user"]["id"]),
    ]


@pytest.mark.parametrize(
    "failure,code",
    [
        ("missing", 40001),
        ("revoked", 40001),
        ("redis", 50300),
        ("database", 50300),
        ("connection", 50300),
    ],
)
async def test_profile_failures_preserve_error_envelope(
    failure: str, code: int
) -> None:
    cache = AsyncMock(spec=AuthCache)
    users = AsyncMock(spec=UserService)
    cache.get_user_metadata.return_value = {"id": UUID(int=1).hex}
    if failure == "revoked":
        cache.get_user_metadata.return_value = None
    users.get_active_user_from_primary.return_value = None
    if failure == "redis":
        cache.get_user_metadata.side_effect = RedisOperationError("private-detail")
    if failure == "connection":
        users.get_active_user_from_primary.side_effect = InvalidPasswordError(
            "private-detail"
        )
    if failure == "database":
        users.get_active_user_from_primary.side_effect = OperationalError(
            "private-detail", {}, OSError()
        )
    async with _client(AuthService(auth_cache=cache, user_service=users)) as client:
        response = await client.get(
            "auth/me", headers={"Authorization": "test-session"}
        )
        _check_error(response, code)
    if failure in {"revoked", "redis"}:
        users.get_active_user_from_primary.assert_not_awaited()


@pytest.mark.parametrize(
    "path,payload",
    [
        ("login", {"password": "private-detail"}),
        ("login", {"username": "alice", "password": "pX!2"}),
        ("register", {"username": "alice", "password": "private-detail"}),
    ],
)
async def test_invalid_credentials_do_not_reach_output(
    path: str, payload: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.middlewares import exceptions

    span = MagicMock()
    log = StringIO()
    logger.add(log, serialize=True)
    monkeypatch.setattr(exceptions.trace, "get_current_span", lambda: span)
    async with _client(AsyncMock(spec=AuthService)) as client:
        response = await client.post(f"auth/{path}", json=payload)
    _check_error(response, 40000)
    assert payload["password"] not in response.text
    assert "Validation failed" in log.getvalue()
    assert payload["password"] not in log.getvalue()
    assert not span.record_exception.called
    assert payload["password"] not in repr(span.mock_calls)


async def test_duplicate_local_identity_checks_primary(
    db_session: async_sessionmaker[AsyncSession],
    session_cache: tuple[AuthCache, dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.services.auth.settings",
        SimpleNamespace(
            auth=SimpleNamespace(access_token=AccessTokenSettings(expire_seconds=90))
        ),
    )
    replica = MagicMock(side_effect=AssertionError("registration must read primary"))
    service = AuthService(
        auth_cache=session_cache[0],
        user_service=UserService(
            UserDao(session_provider=db_session, read_session_provider=replica)
        ),
    )
    body = {"username": "alice", "phone": "13800000001", "password": "private-detail"}
    async with _client(service) as client:
        assert (await client.post("auth/register", json=body)).json()["code"] == 20000
        for change in ({"phone": "13800000002"}, {"username": "other"}):
            response = await client.post("auth/register", json={**body, **change})
            _check_error(response, 40000)
            assert body["phone"] not in response.text
    replica.assert_not_called()


@pytest.mark.parametrize("export_failed", [False, True])
async def test_unexpected_exception_never_exports_raw_detail(
    monkeypatch: pytest.MonkeyPatch,
    export_failed: bool,
) -> None:
    from app.middlewares import exceptions

    span, exporter = MagicMock(), MagicMock()
    log = StringIO()
    logger.add(log, serialize=True)
    monkeypatch.setattr(exceptions.trace, "get_current_span", lambda: span)
    monkeypatch.setattr(
        exceptions._logs, "get_logger", lambda *args, **kwargs: exporter
    )
    if export_failed:
        exporter.emit.side_effect = RuntimeError("private-detail")
    try:
        raise RuntimeError("private-detail")
    except RuntimeError as exc:
        response = exceptions.exception_response(exc, logs_enabled=True)
    assert "Unexpected exception" in log.getvalue()
    assert "private-detail" not in log.getvalue()
    assert b"private-detail" not in response.body
    assert "private-detail" not in repr((span.mock_calls, exporter.mock_calls))
    span.add_event.assert_called_once()
    exporter.emit.assert_called_once()


async def test_legacy_sessions_require_both_keys_and_reject_unknown_versions(
    session_cache: tuple[AuthCache, dict[str, str]], mock_redis: MagicMock
) -> None:
    import json

    cache, values = session_cache
    owner = UUID("abcd0000-0000-7000-8000-000000000999")
    key = "sample:test:auth:token:legacy"
    values[key] = json.dumps({"id": str(owner).upper()})
    mock_redis.lpos = AsyncMock(return_value=None)
    assert not await cache.has_user_token(owner, "legacy")
    mock_redis.lpos.assert_awaited_once_with(
        f"sample:test:auth:token_list:{owner}", "legacy"
    )
    mock_redis.lpos.return_value = 0
    assert await cache.has_user_token(owner, "legacy")
    assert await cache.revoke_user_session(UUID(int=2), "legacy") == 0
    users = AsyncMock(spec=UserService)
    users.get_active_user_from_primary.return_value = User(
        id=owner, username="alice", phone="13800000001"
    )
    service = AuthService(auth_cache=cache, user_service=users)
    async with _client(service) as client:
        headers = {"Authorization": "Bearer legacy"}
        assert (await client.get("auth/me", headers=headers)).json()["data"][
            "id"
        ] == str(owner)
        assert (await client.post("auth/logout", headers=headers)).json()[
            "code"
        ] == 20000
        _check_error(await client.get("auth/me", headers=headers), 40001)
    assert key not in values
    assert not await cache.has_user_token(owner, "legacy")
    values[key] = json.dumps({"id": owner.hex, "session_version": 3})
    assert not await cache.has_user_token(owner, "legacy")


async def test_session_requires_ttl_and_successful_write(
    session_cache: tuple[AuthCache, dict[str, str]], mock_redis: MagicMock
) -> None:
    cache, _ = session_cache
    with pytest.raises(ValueError):
        await cache.save_user_session(UUID(int=1), "new", {}, ex=0)
    mock_redis.set.assert_not_awaited()
    mock_redis.set.side_effect = None
    mock_redis.set.return_value = None
    with pytest.raises(RedisOperationError):
        await cache.save_user_session(UUID(int=1), "new", {}, ex=90)


async def test_registration_session_failure_recovers_by_login(
    db_session: async_sessionmaker[AsyncSession],
    session_cache: tuple[AuthCache, dict[str, str]],
    mock_redis: MagicMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.services.auth.settings",
        SimpleNamespace(
            auth=SimpleNamespace(access_token=AccessTokenSettings(expire_seconds=90))
        ),
    )
    service = AuthService(
        auth_cache=session_cache[0],
        user_service=UserService(
            UserDao(session_provider=db_session, read_session_provider=db_session)
        ),
    )
    credentials = {"username": "alice", "password": "private-detail"}
    body = {**credentials, "phone": "13800000001"}
    async with _client(service) as client:
        with monkeypatch.context() as failure:
            failure.setattr(
                mock_redis.set, "side_effect", RedisOperationError("private-detail")
            )
            response = await client.post("auth/register", json=body)
        _check_error(response, 50300)
        assert "账号已创建" in response.json()["message"]
        _check_error(await client.post("auth/register", json=body), 40000)
        login = await client.post("auth/login", json=credentials)
        assert login.json()["code"] == 20000
        assert login.json()["data"]["token"]
