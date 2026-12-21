"""真实 Uvicorn 和缓存，仅使用本轮新建的回环容器与合成配置。"""

import json
import re
import shutil
import subprocess
import time
import tomllib
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx2
import pytest

from app.config import Settings, get_settings, load_config
from app.main import create_app
from app.infra.signature import get_signature_auth_handler
from libs.tracing.otel import get_runtime_provider
from tests.support.uvicorn import run_cli as _run
from tests.support.uvicorn import server as _server

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.integration


def _docker(*args: str) -> str:
    return subprocess.run(
        ["docker", *args],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    ).stdout.strip()


@pytest.fixture
def redis_server(
    postgres_project: Path,
    redis_endpoint: tuple[str, int],
) -> tuple[str, int]:
    _, port = redis_endpoint
    path = postgres_project / "configs/app.toml"
    config, count = re.subn(
        r"(?ms)^\[redis\].*?(?=^\[|\Z)",
        f'[redis]\nhost="127.0.0.1"\nport={port}\ndb=0\nconnect_timeout_seconds=2\nsocket_timeout_seconds=3\n',
        path.read_text(),
    )
    assert count == 1
    assert tomllib.loads(config)["redis"] == {
        "host": "127.0.0.1",
        "port": port,
        "db": 0,
        "connect_timeout_seconds": 2,
        "socket_timeout_seconds": 3,
    }
    path.write_text(config)
    return redis_endpoint


def _copy_runtime(root: Path) -> None:
    folders = ["app", "libs", "entrypoints"]
    for name in folders:
        for file in (ROOT / name).rglob("*"):
            if file.suffix not in {".py", ".json", ".ini"}:
                continue
            target = root / file.relative_to(ROOT)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, target)


@pytest.mark.asyncio
async def test_sequential_lifespan_including_failure(
    postgres_project: Path,
    redis_server: tuple[str, int],
) -> None:
    root = postgres_project
    _copy_runtime(root)
    _run(root, "alembic", "upgrade", "head")

    @asynccontextmanager
    async def fail() -> AsyncGenerator[None, None]:
        raise RuntimeError("synthetic startup failure")
        yield

    for name, failure in (("first", False), ("middle", True), ("last", False)):
        config = load_config(root, Settings)
        config.app.name = name
        config.otel.service_name = name
        config.otel.tracing_enabled = True
        config.secrets.jwt_secret = type(config.secrets.jwt_secret)(name)
        app = create_app(config, resources=fail if failure else None)
        try:
            async with app.router.lifespan_context(app):
                assert not failure
                assert get_settings() is config
                assert get_signature_auth_handler().secret_key == name.encode()
                assert (
                    get_runtime_provider().resource.attributes["service.name"] == name
                )
        except RuntimeError as exc:
            assert failure and str(exc) == "synthetic startup failure"
        assert not app.state.ready
        with pytest.raises(RuntimeError, match="not initialized"):
            get_signature_auth_handler()
        with pytest.raises(RuntimeError, match="not been initialized"):
            get_settings()
        with pytest.raises(RuntimeError, match="not enabled"):
            get_runtime_provider()


def test_core_uvicorn_revision_and_readiness(
    postgres_project: Path,
    redis_server: tuple[str, int],
) -> None:
    root = postgres_project
    container, _ = redis_server
    _copy_runtime(root)
    failure = _run(
        root,
        "uvicorn",
        "entrypoints.api:app",
        "--port",
        "0",
        "--log-config",
        "entrypoints/uvicorn_logging.json",
        success=False,
    )
    assert "Database schema revision is not current" in failure
    _run(root, "alembic", "upgrade", "head")
    with (
        _server(root, root / "a.log") as client,
        _server(root, root / "peer.log") as peer,
    ):
        assert client.get("/health/live").json() == {"status": "live"}
        assert client.get("/health/ready").json() == {"status": "ready"}
        payload = {
            "username": "sample",
            "phone": "13800000001",
            "password": "synthetic",
        }
        registered = client.post("/v1/auth/register", json=payload)
        assert registered.json()["code"] == 20000, registered.json()["code"]
        headers = {"Authorization": registered.json()["data"]["token"]}
        path = "/v1/auth/me?token=private-marker"
        result = peer.get(path, headers=headers)
        assert result.json()["data"]["id"] == registered.json()["data"]["user"]["id"]
        trace = result.headers["traceparent"].split("-")[1]
        assert peer.post("/v1/auth/logout", headers=headers).json()["code"] == 20000
        assert client.get(path, headers=headers).json()["code"] == 40001
        _docker("pause", container)
        try:
            assert client.get("/health/live").status_code == 200
            unavailable = client.get("/health/ready")
            assert unavailable.status_code == 503 and unavailable.json() == {
                "status": "unavailable"
            }
        finally:
            _docker("unpause", container)
        deadline = time.monotonic() + 10
        while client.get("/health/ready").status_code != 200:
            assert time.monotonic() < deadline
            time.sleep(0.1)
    records = [
        json.loads(line)["record"]
        for line in (root / "peer.log").read_text().splitlines()
    ]
    assert any(
        record["extra"].get("trace_id") == trace
        and record["extra"].get("app") == "fastapi-fullstack-backend"
        and record["extra"].get("environment") == "local"
        for record in records
    )


def test_core_login_without_examples(
    postgres_project: Path,
    redis_server: tuple[str, int],
) -> None:
    root = postgres_project
    _copy_runtime(root)
    assert not (root / "examples").exists()
    assert "WECHAT" not in (root / ".secrets").read_text()
    _run(root, "alembic", "upgrade", "head")
    with _server(root, root / "core.log") as client:
        schema = client.get("/openapi.json").json()
        assert schema["info"]["title"] == "FastAPI Fullstack"
        assert set(schema["paths"]) == {
            "/v1/auth/register",
            "/v1/auth/login",
            "/v1/auth/logout",
            "/v1/auth/me",
        }
        assert (
            client.post("/v1/auth/wechat/login", json={"code": "demo-a"}).status_code
            == 404
        )
        assert client.get("/v1/user/hello-world").status_code == 404
        credentials = {"username": "local", "password": "test-only"}
        registered = client.post(
            "/v1/auth/register", json={**credentials, "phone": "13800000001"}
        ).json()["data"]
        signed_in = client.post("/v1/auth/login", json=credentials).json()["data"]
        assert signed_in["user"] == registered["user"]
        headers = {"Authorization": "Bearer " + signed_in["token"]}
        assert (
            client.get("/v1/auth/me", headers=headers).json()["data"]
            == registered["user"]
        )
        assert client.post("/v1/auth/logout", headers=headers).json()["code"] == 20000
        assert client.get("/v1/auth/me", headers=headers).json()["code"] == 40001


@pytest.mark.asyncio
async def test_ready_resolves_history_once_and_rechecks_database(
    postgres_project: Path,
    redis_server: tuple[str, int],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from threading import get_ident

    from sqlalchemy import event, text

    from app.infra.database import connection as database

    root = postgres_project
    _copy_runtime(root)
    _run(root, "alembic", "upgrade", "head")
    config = load_config(root, Settings)
    app = create_app(config)
    history = root / "migrations"
    loop_thread = get_ident()
    resolutions = []
    original = database._migration_head

    def resolve(path: Path) -> str:
        assert get_ident() != loop_thread
        resolutions.append(path)
        return original(path)

    monkeypatch.setattr(database, "_migration_head", resolve)
    async with app.router.lifespan_context(app):
        assert database._engine is not None
        engine = database._engine
        checkouts = []
        event.listen(engine.sync_engine, "checkout", lambda *_: checkouts.append(1))
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app), base_url="http://test"
        ) as client:
            for _ in range(3):
                assert (await client.get("/health/ready")).status_code == 200
            assert len(checkouts) == 3
            async with engine.begin() as conn:
                await conn.execute(
                    text("UPDATE alembic_version SET version_num='other_history'")
                )
            assert (await client.get("/health/ready")).status_code == 503
            assert (await client.get("/health/live")).status_code == 200
            async with engine.begin() as conn:
                await conn.execute(
                    text("UPDATE alembic_version SET version_num=:expected"),
                    {"expected": app.state.expected_head},
                )
            assert (await client.get("/health/ready")).status_code == 200
        assert resolutions == [history]


def test_session_and_guard_follow_runtime_identity(
    postgres_project: Path,
    redis_server: tuple[str, int],
) -> None:
    """同一数据库与 Redis 下，保留旧身份可复用会话，切换身份隔离两类键。"""
    root = postgres_project
    _copy_runtime(root)
    _run(root, "alembic", "upgrade", "head")
    config = root / "configs/app.toml"
    current = config.read_text().replace('source = "settings"', 'source = "redis"')
    # 先只改追踪服务名，再只改应用名，验证 Redis 键只跟随应用身份。
    telemetry_only, count = re.subn(
        r'(?m)^name = "fastapi-fullstack-backend"$',
        'name = "agent-backend"',
        current,
    )
    assert count == 1
    previous, count = re.subn(
        r'(?m)^service_name = "fastapi-fullstack-backend"$',
        'service_name = "agent-backend"',
        telemetry_only,
    )
    assert count == 1
    config.write_text(previous)
    with _server(root, root / "before.log") as client:
        user = {
            "username": "local",
            "phone": "13800000001",
            "password": "test-only",
        }
        result = client.post("/v1/auth/register", json=user).json()
        assert result["code"] == 20000
        headers = {"Authorization": result["data"]["token"]}

    def disable(name: str, path: str) -> None:
        key = f"{name}:local:guard:endpoint_guard:rules"
        payload = json.dumps([{"id": "test", "path": path}])
        assert (
            _docker("exec", redis_server[0], "redis-cli", "SET", key, payload) == "OK"
        )

    login = "/v1/auth/login"
    register = "/v1/auth/register"
    disable("agent-backend", login)
    for log, settings in (
        ("retained.log", previous),
        ("telemetry.log", telemetry_only),
    ):
        config.write_text(settings)
        with _server(root, root / log) as client:
            assert client.get("/v1/auth/me", headers=headers).json()["code"] == 20000
            assert client.post(login, json={}).json()["code"] == 40007
    config.write_text(current)
    disable("fastapi-fullstack-backend", register)
    with _server(root, root / "renamed.log") as client:
        assert client.get("/v1/auth/me", headers=headers).json()["code"] == 40001
        assert client.post(register, json={}).json()["code"] == 40007
        credentials = {"username": user["username"], "password": user["password"]}
        result = client.post(login, json=credentials).json()
        assert result["code"] == 20000
        new_headers = {"Authorization": result["data"]["token"]}
        assert client.get("/v1/auth/me", headers=new_headers).json()["code"] == 20000
    config.write_text(previous)
    with _server(root, root / "rollback.log") as client:
        assert client.get("/v1/auth/me", headers=headers).json()["code"] == 20000
        assert client.get("/v1/auth/me", headers=new_headers).json()["code"] == 40001
        assert client.post(register, json={}).json()["code"] == 40000
        assert client.post(login, json={}).json()["code"] == 40007
