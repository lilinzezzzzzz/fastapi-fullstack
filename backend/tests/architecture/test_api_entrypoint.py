"""验证容器 API 入口的工作目录及进程参数，不启动应用或读取运行配置。"""

import os
import subprocess
from pathlib import Path

import pytest
from uvicorn.main import main as uvicorn_cli

ROOT = Path(__file__).resolve().parents[2]


def _run_entrypoint(tmp_path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    python = tmp_path / "python"
    python.write_text(
        "#!/bin/sh\nset -eu\n"
        'test -z "${UVICORN_RELOAD-}${UVICORN_LIFESPAN-}${UVICORN_ENV_FILE-}${WEB_CONCURRENCY-}${UVICORN_WORKERS-}"\n'
        'printf "%s\\n" "$PWD" "$@"\n',
        encoding="utf-8",
    )
    python.chmod(0o700)
    return subprocess.run(
        [str(ROOT / "entrypoints/run_api.sh"), *args],
        cwd=tmp_path,
        env={
            "PATH": f"{tmp_path}{os.pathsep}{os.defpath}",
            "WEB_CONCURRENCY": "4",
            "UVICORN_LIFESPAN": "off",
            "UVICORN_ENV_FILE": "old",
            "UVICORN_WORKERS": "3",
            "UVICORN_RELOAD": "true",
        },
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )


def test_single_worker_from_another_directory(tmp_path: Path) -> None:
    result = _run_entrypoint(tmp_path, "--log-level", "warning")
    assert result.returncode == 0, result.stderr
    cwd, *args = result.stdout.splitlines()
    assert Path(cwd).resolve() == ROOT
    assert args[:3] == ["-m", "uvicorn", "entrypoints.api:app"]
    assert args[args.index("--lifespan") + 1] == "on"
    assert args.count("--workers") == 1
    assert args[args.index("--workers") + 1] == "1"
    assert (ROOT / args[args.index("--log-config") + 1]).is_file()
    assert args[-2:] == ["--log-level", "warning"]


@pytest.mark.parametrize("options,enabled", [((), False), (("--access-log",), True)])
def test_access_log_requires_explicit_opt_in(
    tmp_path: Path, options: tuple[str, ...], enabled: bool
) -> None:
    result = _run_entrypoint(tmp_path, *options)
    assert result.returncode == 0, result.stderr
    _, *args = result.stdout.splitlines()
    # 使用 Uvicorn 本身的 CLI 解析入口参数，验证显式开关可覆盖默认值。
    with uvicorn_cli.make_context("uvicorn", args[2:]) as context:
        assert context.params["access_log"] is enabled


@pytest.mark.parametrize(
    "args",
    [
        ("--workers", "2"),
        ("--workers=2",),
        ("--reload",),
        ("--lifespan", "off"),
        ("--lifespan=off",),
        ("--env-file=old",),
        ("--log-config=old",),
    ],
)
def test_worker_overrides_are_rejected(tmp_path: Path, args: tuple[str, ...]) -> None:
    result = _run_entrypoint(tmp_path, *args)
    assert result.returncode == 2
    assert not result.stdout
