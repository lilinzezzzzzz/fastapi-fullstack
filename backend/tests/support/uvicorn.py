"""真实 Uvicorn 和缓存，仅使用本轮新建的回环容器与合成配置。"""

import json
import os
import socket
import subprocess
import sys
import time
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

import httpx2
import pytest

# 在实际 Uvicorn 模块入口之前安装文件审计，覆盖导入、启动、请求和退出。
_UVICORN = """
import runpy
import sys
from pathlib import Path

audit = Path(sys.argv.pop(1))
def record(event, args):
    if event == "open" and isinstance(args[0], str):
        path = Path(args[0])
        if path.name in {".env", ".secrets", "app.toml"}:
            with audit.open("a") as log:
                print(path.resolve(), file=log)

sys.addaudithook(record)
runpy.run_module("uvicorn", run_name="__main__")
"""


def run_cli(root: Path, *args: str, success: bool = True) -> str:
    command = ["-m", *args]
    if args[0] == "uvicorn":
        command = ["-c", _UVICORN, "failure.audit", *args[1:]]
    proc = subprocess.run(
        [sys.executable, "-E", "-s", *command],
        cwd=root,
        check=False,
        capture_output=True,
        text=True,
        env={"HOME": str(root), "PATH": os.defpath},
        timeout=30,
    )
    assert (proc.returncode == 0) == success, proc.stderr[-1500:]
    return proc.stdout + proc.stderr


@contextmanager
def server(
    root: Path, log: Path, *, factory: str | None = None, app_root: Path | None = None
) -> Generator[httpx2.Client]:
    target = [factory, "--factory"] if factory else ["entrypoints.api:app"]
    with socket.socket() as sock, log.open("w") as output:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        proc = subprocess.Popen(
            [
                sys.executable,
                "-E",
                "-s",
                "-c",
                _UVICORN,
                str(log.with_suffix(".audit")),
                *target,
                "--fd",
                str(sock.fileno()),
                "--log-config",
                "entrypoints/uvicorn_logging.json",
                "--no-access-log",
            ],
            cwd=root,
            pass_fds=(sock.fileno(),),
            stdout=output,
            stderr=output,
            env={"HOME": str(root), "PATH": os.defpath, "APP_ENV": "ignored"},
        )
        try:
            with httpx2.Client(
                base_url=f"http://127.0.0.1:{port}", timeout=5, trust_env=False
            ) as client:
                deadline = time.monotonic() + 30
                while True:
                    if proc.poll() is not None or time.monotonic() >= deadline:
                        pytest.fail("Uvicorn did not become ready")
                    try:
                        if client.get("/health/ready").status_code == 200:
                            break
                    except httpx2.TransportError:
                        pass
                    time.sleep(0.1)
                yield client
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=12)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                raise
    app_root = app_root or root
    assert log.with_suffix(".audit").read_text().splitlines() == [
        str((app_root / "configs/app.toml").resolve()),
        str((app_root / ".secrets").resolve()),
    ]
    data = log.read_text()
    assert "migration-test" not in data and "private-marker" not in data
    records = [json.loads(line)["record"] for line in data.splitlines()]
    assert all(r["extra"].get("logger_name") != "uvicorn.access" for r in records)
    assert sum(r["message"] == "Application shutdown complete." for r in records) == 1
