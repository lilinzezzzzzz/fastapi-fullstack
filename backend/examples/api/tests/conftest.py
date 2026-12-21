"""示例集成验证使用一次性 PostgreSQL、Redis 和只含目标应用的独立副本。"""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from examples.api.tests.support import isolated_config, isolated_process_env

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def example_project(
    tmp_path: Path,
    postgres_endpoint: tuple[int, str],
    redis_endpoint: tuple[str, int],
) -> Path:
    """固定 HTTP 示例根，仅复制源文件、模板和迁移，不复制开发者配置。"""
    source = ROOT / "examples/api"
    root = tmp_path / "backend"
    target = root / source.relative_to(ROOT)
    for directory in (ROOT / "app", ROOT / "libs", ROOT / "entrypoints", source):
        for file in directory.rglob("*"):
            if "tests" in file.relative_to(directory).parts:
                continue
            if file.suffix not in {".py", ".json", ".ini", ".mako"}:
                continue
            dest = root / file.relative_to(ROOT)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, dest)
    for parent in (source, *source.parents):
        if parent == ROOT:
            break
        if (parent / "__init__.py").exists():
            shutil.copyfile(
                parent / "__init__.py", root / parent.relative_to(ROOT) / "__init__.py"
            )
    shutil.copytree(
        ROOT / "migrations",
        root / "migrations",
        ignore=shutil.ignore_patterns("__pycache__", "exports"),
    )
    pg_port, password = postgres_endpoint
    _, redis_port = redis_endpoint
    config = isolated_config(
        (source / "configs/app.example.toml").read_text(),
        pg_port,
        redis_port,
    )
    (target / "configs").mkdir()
    (target / "configs/app.toml").write_text(config)
    credentials = f"AES_SECRET=\nJWT_SECRET=synthetic-signature\nDB_PASSWORD={password}\nREDIS_PASSWORD=\n"
    (target / ".secrets").write_text(credentials)
    for command in (("upgrade", "head"), ("upgrade", "head"), ("check",)):
        subprocess.run(
            [
                sys.executable,
                "-E",
                "-s",
                "-m",
                "alembic",
                "-c",
                str(target / "alembic.ini"),
                *command,
            ],
            cwd=root,
            env=isolated_process_env(tmp_path),
            capture_output=True,
            check=True,
            timeout=30,
        )
    return root
