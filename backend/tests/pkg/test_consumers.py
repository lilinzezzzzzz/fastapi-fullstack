"""pytest 用完整环境做冷启动回归。直接执行本文件按用例安装隔离依赖。"""

import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
LOG_PACKAGES = "logger lazy_proxy request_context toolkit"
CASES = {
    # 只复制指定 pkg 子包。第三方依赖按锁文件约束解析传递依赖。
    "config": ("config_loader", "pydantic pydantic-settings"),
    "vectors": ("vectors embeddings", "pydantic"),
    "agents": ("agents toolkit ids", "pydantic orjson"),
    "llm": ("llm", ""),
    "embeddings": ("embeddings", ""),
    "storage": ("oss", ""),
    "identity": ("identity_provider", ""),
    "missing_http": (f"identity_provider http_client {LOG_PACKAGES}", "anyio loguru"),
    "database": (
        "database ids toolkit request_context",
        "sqlalchemy[asyncio] aiosqlite orjson",
    ),
    "logger": (LOG_PACKAGES, "loguru"),
    "json": ("toolkit", "orjson"),
    "ids": ("ids", ""),
    "proxy": ("lazy_proxy", ""),
    "context": ("request_context", ""),
    "concurrency": ("concurrency", "anyio"),
    "files": ("files", "anyio"),
    "crypto": ("crypter", "cryptography"),
    "types": ("smart_types toolkit", "pydantic annotated-types"),
    "response": ("api_response toolkit", "pydantic starlette orjson"),
    "chars": ("chars_matcher concurrency", "anyio pypinyin"),
    "tracing": (
        "tracing request_context",
        "opentelemetry-api opentelemetry-sdk opentelemetry-exporter-otlp-proto-http",
    ),
    "security": (f"security concurrency {LOG_PACKAGES}", "anyio loguru pyjwt bcrypt"),
    "redis": ("redis ids toolkit", "anyio redis orjson"),
    "scheduler": (f"scheduler {LOG_PACKAGES}", "apscheduler loguru"),
    "celery": (f"celery_queue concurrency {LOG_PACKAGES}", "celery loguru anyio"),
    "grpc_channel": (LOG_PACKAGES, "grpcio loguru"),
    "http": (f"http_client {LOG_PACKAGES}", "anyio httpx2 loguru"),
    "milvus": ("vectors embeddings concurrency", "pydantic pymilvus grpcio anyio"),
    "openai": ("llm", "openai httpx2 pydantic"),
    "embedder": ("llm embeddings", "openai httpx2 pydantic"),
    "aliyun": ("oss concurrency", "oss2 anyio"),
    "s3": ("oss concurrency", "boto3 botocore anyio"),
    "wechat": (f"identity_provider http_client {LOG_PACKAGES}", "anyio httpx2 loguru"),
}


def run_consumer(name: str, root: Path, *, isolated: bool) -> None:
    packages, requirements = CASES[name]
    target = root / "pkg"
    target.mkdir(parents=True)
    shutil.copyfile(ROOT / "pkg/__init__.py", target / "__init__.py")
    for package in packages.split():
        source = ROOT / "pkg" / package
        for file in source.rglob("*"):
            relative = file.relative_to(source)
            if file.suffix not in {".py", ".json"} or "scripts" in relative.parts:
                continue
            destination = target / package / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, destination)
    shutil.copyfile(Path(__file__).with_name("consumer.py"), root / "consumer.py")
    # SDK 从安装位置向上搜索 .env，干净的空目录不能检出这种隐式读取。
    if name == "milvus":
        (root / ".env").write_text("CONSUMER_DOTENV_MARKER=unexpected")
    python = Path(sys.executable)
    if isolated:
        venv = root / "env"
        subprocess.run(
            ["uv", "venv", "--quiet", "--python", sys.executable, str(venv)],
            check=True,
            cwd=ROOT,
            timeout=60,
        )
        python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        if requirements:
            subprocess.run(
                [
                    "uv",
                    "pip",
                    "install",
                    "--quiet",
                    "--python",
                    str(python),
                    "--constraint",
                    str(root.parent / "constraints.txt"),
                    *requirements.split(),
                ],
                check=True,
                cwd=ROOT,
                timeout=180,
            )
    subprocess.run(
        [str(python), "-B", "-E", "-s", "consumer.py", name, str(int(isolated))],
        cwd=root,
        env={"HOME": str(root), "TMPDIR": str(root), "PATH": os.defpath},
        check=True,
        timeout=60,
    )


@pytest.mark.parametrize("name", CASES)
def test_consumer(name: str, tmp_path: Path) -> None:
    run_consumer(name, tmp_path, isolated=False)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="pkg-consumers-") as temp:
        workspace = Path(temp)
        lock = tomllib.loads((ROOT / "uv.lock").read_text())
        (workspace / "constraints.txt").write_text(
            "".join(
                f"{item['name']}=={item['version']}\n"
                for item in lock["package"]
                if "registry" in item["source"]
            )
        )
        for case in sys.argv[1:] or CASES:
            print(f"Checking {case}", flush=True)
            run_consumer(case, workspace / case, isolated=True)
            print(f"PASS {case}", flush=True)
