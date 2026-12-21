"""核对 Docker 目标选择和不含示例的核心预检。"""

import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from entrypoints import deploy
from tests.support.deployment import assert_release_assembly, temporary_endpoint


@pytest.fixture
def endpoint(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    return temporary_endpoint(tmp_path, monkeypatch)


@pytest.mark.parametrize("name", [None, "local-test"])
def test_context(
    endpoint: str, name: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    if name:
        monkeypatch.setenv("DOCKER_CONTEXT", name)
    with patch("subprocess.run") as inspect:
        inspect.return_value.stdout = endpoint + "\n"
        inspect.return_value.stderr = ""
        assert deploy._docker_environment()["DOCKER_HOST"] == endpoint
        assert inspect.call_args.args[0][-1] == (name or "{{.Endpoints.docker.Host}}")
        inspect.return_value.stdout = "ssh://remote"
        with pytest.raises(deploy.PreflightError):
            deploy._docker_environment()


@pytest.mark.parametrize(
    "host,context",
    [
        ("", None),
        ("tcp://localhost", None),
        ("unix://relative", None),
        ("unix:///missing.sock", None),
        (None, ""),
        (None, "--help"),
        ("local", "default"),
    ],
)
def test_invalid_target(
    endpoint: str,
    host: str | None,
    context: str | None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if host is not None:
        monkeypatch.setenv("DOCKER_HOST", endpoint if host == "local" else host)
    if context is not None:
        monkeypatch.setenv("DOCKER_CONTEXT", context)
    with patch("subprocess.run") as command, pytest.raises(deploy.PreflightError):
        deploy._docker_environment()
    command.assert_not_called()


def test_release_assembly(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert_release_assembly(tmp_path, monkeypatch, "/health/ready")


@pytest.mark.parametrize("args", [(), ("ai",), ("http",), ("unknown",)])
def test_invalid_app_stops_before_uv(tmp_path: Path, args: tuple[str, ...]) -> None:
    script = Path(__file__).resolve().parents[3] / "scripts/deploy"
    marker = tmp_path / "called"
    uv = tmp_path / "uv"
    uv.write_text(f"#!/bin/sh\ntouch '{marker}'\n")
    uv.chmod(0o700)
    result = subprocess.run(
        [script, "--app", *args],
        env={"PATH": f"{tmp_path}:/usr/bin:/bin"},
        check=False,
        capture_output=True,
        timeout=5,
    )
    assert result.returncode == 2 and b"Expected --app core" in result.stderr
    assert not marker.exists()
