"""使用临时 socket 与应用副本，不向 Docker daemon 发送命令。"""

import hashlib
import json
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from entrypoints import deploy
from libs.config_loader.fixed import ConfigurationError
from tests.config.test_config import write_template


def temporary_endpoint(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    for key in ("DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CONFIG"):
        monkeypatch.delenv(key, raising=False)
    path = tmp_path / "d.sock"
    with socket.socket(socket.AF_UNIX) as sock:
        with monkeypatch.context() as local:
            local.chdir(tmp_path)
            sock.bind(path.name)
    return f"unix://{path}"


def assert_release_assembly(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    collision: str,
) -> None:
    endpoint = temporary_endpoint(tmp_path, monkeypatch)
    monkeypatch.setenv("DOCKER_HOST", endpoint)
    monkeypatch.setenv("API_PORT", "9999")
    base = Path(__file__).resolve().parents[2]
    image = tmp_path.resolve() / "image"
    for folder in (
        "app",
        "entrypoints",
        "libs",
    ):
        shutil.copytree(
            base / folder,
            image / folder,
            ignore=shutil.ignore_patterns(
                "configs", ".secrets*", ".env*", "__pycache__", "*.log"
            ),
        )
    root = image
    write_template(root, base)
    config, secrets = root / "configs/app.toml", root / ".secrets"
    secrets.chmod(0o400)
    api = {
        "image": "test:local",
        "command": ["/app/entrypoints/run_api.sh"],
        "ports": [
            {
                "host_ip": "127.0.0.1",
                "published": "8000",
                "target": 8000,
                "protocol": "tcp",
            }
        ],
        "volumes": [
            {
                "source": str(file),
                "target": f"/app/{file.relative_to(image)}",
                "type": "bind",
                "read_only": True,
                "bind": {"create_host_path": False},
            }
            for file in (config, secrets)
        ],
    }
    rendered = json.dumps({"name": "test", "services": {"api": api}}).encode()
    actions: list[str] = []
    execute = subprocess.run

    def docker(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[Any]:
        assert kwargs["env"]["DOCKER_HOST"] == endpoint
        assert "API_PORT" not in kwargs["env"]
        if args[1] == "image":
            assert "io.fastapi-fullstack.application" in args[4]
            if case == "wrong label":
                return subprocess.CompletedProcess(args, 0, "10001:10001 <no value>")
            return subprocess.CompletedProcess(args, 0, "10001:10001 core")
        if args[1] == "run":
            assert "--network=none" in args and "--read-only" in args
            probe = args[args.index("-I") : -2]
            return execute(
                [sys.executable, *probe, str(config), str(secrets)], cwd=image, **kwargs
            )
        assert args[1] == "compose"
        if "config" in args:
            return subprocess.CompletedProcess(args, 0, rendered)
        actions.append("up" if "up" in args else "migrate")
        return subprocess.CompletedProcess(args, 0)

    manifest = tmp_path / "release.toml"
    template = config.read_text()
    release_name = "fastapi-fullstack-backend"
    bad_otel = template.replace(
        'service_name = "' + release_name + '"', 'service_name = "   "'
    )
    cases = {
        "valid": template,
        "wrong label": template,
        "collision": template.replace(
            'docs_path = "/docs"', f'docs_path = "{collision}"'
        ),
        "invalid otel": bad_otel,
    }
    with patch("subprocess.run", side_effect=docker):
        for case, content in cases.items():
            config.write_text(content)
            manifest.write_text(f"""
application = "core"
project = "test"
image = "test:local"
root = "{root}"
name = "{release_name}"
environment = "local"
database = ["127.0.0.1", 5432, "fastapi_fullstack", "postgres"]
redis = ["127.0.0.1", 6379, 0]
config_sha256 = "{hashlib.sha256(config.read_bytes()).hexdigest()}"
secrets_sha256 = "{hashlib.sha256(secrets.read_bytes()).hexdigest()}"
""")
            for action in ("check", "migrate", "up"):
                if case == "wrong label":
                    with pytest.raises(deploy.PreflightError, match="镜像应用"):
                        deploy.run(action, manifest, tmp_path / "env")
                elif case.startswith("invalid"):
                    with pytest.raises(ConfigurationError, match="校验失败"):
                        deploy.run(action, manifest, tmp_path / "env")
                elif case == "collision":
                    with pytest.raises(subprocess.CalledProcessError) as error:
                        deploy.run(action, manifest, tmp_path / "env")
                    assert b"conflicts with an application route" in error.value.stderr
                else:
                    deploy.run(action, manifest, tmp_path / "env")
            assert actions == ["migrate", "up"]
