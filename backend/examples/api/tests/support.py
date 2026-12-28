"""示例测试只使用独立临时根和合成凭据。"""

import os
import socket
import subprocess
import sys
import time
import tomllib
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

import httpx2


def isolated_process_env(root: Path) -> dict[str, str]:
    """旧选择器与双路径参数故意指向不存在的目录，所有入口只能读取自己的应用根。"""
    return {
        "PATH": os.defpath,
        "HOME": str(root),
        "APP_ENV": "ignored",
        "BACKEND_CONFIG_DIR": str(root / "wrong-release"),
        "APP_CONFIG_FILE": str(root / "wrong.toml"),
        "APP_SECRETS_FILE": str(root / "wrong.secrets"),
    }


def write_template(root: Path, source: Path) -> None:
    (root / "configs").mkdir(parents=True)
    (root / "configs/app.toml").write_bytes(
        (source / "configs/app.example.toml").read_bytes()
    )
    lines = (source / ".secrets.example").read_text().splitlines()
    (root / ".secrets").write_text(
        "\n".join(line + "test-only" if line.endswith("=") else line for line in lines)
    )


@contextmanager
def serve(
    root: Path, factory: str
) -> Generator[tuple[httpx2.Client, subprocess.Popen[bytes], Path]]:
    """向 Uvicorn 传入已绑定的回环端口，在进程退出后检查 JSON 日志。"""
    log = root / "server.log"
    with socket.socket() as sock, log.open("w") as output:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        process = subprocess.Popen(
            [
                sys.executable,
                "-E",
                "-s",
                "-m",
                "uvicorn",
                factory,
                "--factory",
                "--lifespan",
                "on",
                "--fd",
                str(sock.fileno()),
                "--log-config",
                "entrypoints/uvicorn_logging.json",
                "--no-access-log",
                "--timeout-graceful-shutdown",
                "1",
            ],
            cwd=root,
            env=isolated_process_env(root),
            pass_fds=(sock.fileno(),),
            stdout=output,
            stderr=output,
        )
        try:
            with httpx2.Client(
                base_url=f"http://127.0.0.1:{port}", timeout=5, trust_env=False
            ) as client:
                deadline = time.monotonic() + 20
                while True:
                    if process.poll() is not None or time.monotonic() >= deadline:
                        raise RuntimeError("Example server did not become ready")
                    try:
                        if client.get("/health/ready").status_code == 200:
                            break
                    except httpx2.TransportError:
                        pass
                    time.sleep(0.1)
                yield client, process, log
        finally:
            if process.poll() is None:
                process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
                raise
    assert "Application shutdown complete." in log.read_text()


def isolated_config(template: str, pg_port: int, redis_port: int) -> str:
    """整体替换连接分组。模板形态不符或包含外部目标时在启动前失败。"""
    import re

    groups = {
        "db": f'type="postgresql"\nhost="127.0.0.1"\nport={pg_port}\nusername="alembic_test"\ndatabase="alembic_test"\necho=false',
        "redis": f'host="127.0.0.1"\nport={redis_port}\ndb=0\nconnect_timeout_seconds=2\nsocket_timeout_seconds=3',
    }
    for key, fields in groups.items():
        template, count = re.subn(
            rf"(?ms)^\[{key}\].*?(?=^\[|\Z)",
            f"[{key}]\n{fields}\n",
            template,
        )
        if count != 1:
            raise ValueError(f"Missing or duplicate group: {key}")
    config = tomllib.loads(template)
    database = config["db"]
    if (
        database["host"] != "127.0.0.1"
        or database["port"] != pg_port
        or database["database"] != "alembic_test"
        or "read_replica" in database
        or config["redis"]
        != {
            "host": "127.0.0.1",
            "port": redis_port,
            "db": 0,
            "connect_timeout_seconds": 2,
            "socket_timeout_seconds": 3,
        }
        or config["otel"]["tracing_enabled"]
        or config["log"]["file_enabled"]
    ):
        raise ValueError("Unsafe example integration target")
    return template
