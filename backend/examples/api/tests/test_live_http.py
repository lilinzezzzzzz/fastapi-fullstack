"""真实 HTTP 传输，不用一次性缓冲响应的 ASGI 测试客户端代替。"""

import json
import time
from pathlib import Path

import pytest

from examples.api.tests.support import serve
from libs.security import SignatureAuthHandler

pytestmark = pytest.mark.integration
EVENTS = "/v1/public/test/events"


def _wait_for_cleanup(log: Path, count: int) -> None:
    deadline = time.monotonic() + 3
    while True:
        records = [
            json.loads(line)["record"]["message"]
            for line in log.read_text().splitlines()
        ]
        if records.count("demo.sse.closed result=cancelled") == count:
            return
        if time.monotonic() >= deadline:
            pytest.fail("Stream generator did not release its resources")
        time.sleep(0.05)


def test_stream_and_auth_boundaries(example_project: Path) -> None:
    with serve(example_project, "examples.api.app:create_demo_app") as (
        client,
        process,
        log,
    ):
        hello = "/v1/user/hello-world"
        assert client.get(hello).json()["code"] == 40001
        assert client.get("/v1/public/user/hello-world").status_code == 404
        assert (
            client.get(hello, headers={"Authorization": "invalid"}).json()["code"]
            == 40001
        )
        underage = {"name": "demo", "age": 17, "email": "demo@example.com"}
        assert (
            client.post("/v1/public/test/test_validation_error", json=underage).json()[
                "code"
            ]
            == 40006
        )
        result = client.post(
            "/v1/auth/register",
            json={
                "username": "sample",
                "phone": "13800000001",
                "password": "test-only",
            },
        )
        headers = {"Authorization": result.json()["data"]["token"]}
        assert client.get(hello, headers=headers).json() == {
            "code": 20000,
            "data": None,
            "message": "",
        }
        ping = "/v1/internal/demo/ping"
        timestamp = str(int(time.time()))
        data = {"timestamp": timestamp, "nonce": "sample"}
        signer = SignatureAuthHandler(secret_key="synthetic-signature")
        signed = {
            "X-Timestamp": timestamp,
            "X-Nonce": data["nonce"],
            "X-Signature": signer.generate_signature(data),
        }
        for invalid in ({}, headers, {**signed, "X-Signature": "invalid"}):
            assert client.get(ping, headers=invalid).json()["code"] == 40002
        assert client.get(ping, headers=signed).json()["code"] == 20000
        assert client.post("/v1/auth/logout", headers=headers).json()["code"] == 20000
        assert client.get(hello, headers=headers).json()["code"] == 40001
        start = time.monotonic()
        with client.stream("GET", EVENTS) as response:
            assert response.status_code == 200
            assert response.headers["content-type"].startswith("text/event-stream")
            frames = [
                (line, time.monotonic() - start)
                for line in response.iter_lines()
                if line
            ]
        assert [line for line, _ in frames] == [
            "event: started",
            "data: ready",
            *([": heartbeat"] * 8),
            "event: done",
            "data: complete",
        ]
        first, last = frames[1][1], frames[-1][1]
        beats = [t for line, t in frames if line == ": heartbeat"]
        gaps = [b - a for a, b in zip([first, *beats[:-1]], beats, strict=True)]
        print(f"SSE first={first:.3f}s gaps={gaps} last={last:.3f}s")
        assert first < 1 and 1.8 <= last < 5
        assert all(0.1 < gap < 1 for gap in gaps)
        with client.stream("GET", EVENTS) as response:
            assert next(response.iter_lines()) == "event: started"
        _wait_for_cleanup(log, 1)
        assert client.get("/health/ready").status_code == 200
        with client.stream("GET", EVENTS) as response:
            assert next(response.iter_lines()) == "event: started"
            process.terminate()
            process.wait(timeout=8)
        _wait_for_cleanup(log, 2)
    records = [
        json.loads(line)["record"]["message"] for line in log.read_text().splitlines()
    ]
    assert records.count("demo.sse.closed result=complete") == 1


def test_demo_config_and_session_isolation(example_project: Path) -> None:
    import shutil

    from tests.support.uvicorn import run_cli, server

    root = example_project
    demo = root / "examples/api"
    shutil.copytree(demo / "configs", root / "configs")
    config = root / "configs/app.toml"
    import re

    config.write_text(
        re.sub(
            r"(?m)^name = .*$", 'name = "isolated-core"', config.read_text(), count=1
        )
    )
    shutil.copyfile(demo / ".secrets", root / ".secrets")
    factory = "examples.api.app:create_demo_app"
    with (
        server(root, root / "core.log") as core,
        server(root, root / "demo.log", factory=factory, app_root=demo) as client,
    ):
        payload = {
            "username": "sample",
            "phone": "13800000001",
            "password": "synthetic",
        }
        token = core.post("/v1/auth/register", json=payload).json()["data"]["token"]
        headers = {"Authorization": token}
        assert core.get("/v1/auth/me", headers=headers).json()["code"] == 20000
        assert client.get("/v1/auth/me", headers=headers).json()["code"] == 40001
    broken = demo / "configs/app.toml"
    broken.write_text("invalid=private-marker")
    rejected = run_cli(
        root,
        "uvicorn",
        factory,
        "--factory",
        "--port",
        "0",
        "--log-config",
        "entrypoints/uvicorn_logging.json",
        success=False,
    )
    assert (root / "failure.audit").read_text().splitlines() == [str(broken.resolve())]
    assert "private-marker" not in rejected
    messages = [json.loads(line)["record"]["message"] for line in rejected.splitlines()]
    assert any("http: configs/app.toml" in message for message in messages)
