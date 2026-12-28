"""只使用临时发布目录，验证预检不会把两份字段合法但来源不同的文件配在一起。"""

import hashlib
import json
import os
from pathlib import Path
from typing import Any

import pytest

from entrypoints.deploy import PreflightError, _rendered_release, verify_release
from tests.support.config import write_template


@pytest.mark.parametrize(
    "fault",
    [
        "none",
        "equivalent ipv6",
        "other project",
        "wrong image",
        "old identity",
        "other root",
        "different database",
        "different redis",
        "different environment",
        "mixed credentials",
        "missing",
        "directory",
        "escape",
        "same inode",
        "permissions",
        "not readonly",
        "create source",
        "wrong mount",
        "wrong app",
        "wrong port",
        "wrong host",
        "extra port",
        "override entrypoint",
        "extra environment",
        "sql statement logging",
        "file logging",
    ],
)
def test_release_pair_and_rendered_mounts(tmp_path: Path, fault: str) -> None:
    root = tmp_path.resolve() / "release"
    write_template(root, Path(__file__).resolve().parents[2])
    config = root / "configs/app.toml"
    secrets = root / ".secrets"
    secrets.chmod(0o400)
    release: dict[str, Any] = {
        "project": "sample",
        "image": "sample:release",
        "root": str(root),
        "name": "fastapi-fullstack-backend",
        "environment": "local",
        "database": ["127.0.0.1", 5432, "fastapi_fullstack", "postgres"],
        "redis": ["127.0.0.1", 6379, 0],
        "config_sha256": hashlib.sha256(config.read_bytes()).hexdigest(),
        "secrets_sha256": hashlib.sha256(secrets.read_bytes()).hexdigest(),
    }
    mounts: list[dict[str, Any]] = [
        {
            "type": "bind",
            "source": str(file),
            "target": f"/app/{file.relative_to(root)}",
            "read_only": True,
            "bind": {"create_host_path": False},
        }
        for file in (config, secrets)
    ]
    api: dict[str, Any] = {
        "ports": [
            {
                "host_ip": "127.0.0.1",
                "published": "8000",
                "target": 8000,
                "protocol": "tcp",
            }
        ],
        "volumes": mounts,
        "image": "sample:release",
        "command": ["/app/entrypoints/run_api.sh"],
    }
    rendered = {"name": "sample", "services": {"api": api}}
    match fault:
        case "equivalent ipv6":
            config.write_text(
                config.read_text().replace(
                    '[redis]\nhost = "127.0.0.1"', '[redis]\nhost = "::1"'
                )
            )
            release["config_sha256"] = hashlib.sha256(config.read_bytes()).hexdigest()
            release["redis"] = ["[0:0:0:0:0:0:0:1]", 6379, 0]
            verify_release(release, rendered)
            return
        case "none":
            verify_release(release, rendered)
            return
        case "wrong image":
            api["image"] = "unexpected:release"
        case "old identity":
            release["name"] = "agent-backend"
        case "other project":
            rendered["name"] = "other"
        case "other root":
            release["root"] = str(tmp_path)
        case "different database":
            release["database"][2] = "other"
        case "different redis":
            release["redis"][2] = 5
        case "different environment":
            release["environment"] = "preview"
        case "mixed credentials":
            secrets.unlink()
            secrets.write_text(
                "JWT_SECRET=other\nAES_SECRET=\nDB_PASSWORD=\nREDIS_PASSWORD=\n"
            )
            secrets.chmod(0o400)
        case "missing":
            secrets.unlink()
        case "directory":
            secrets.unlink()
            secrets.mkdir()
        case "escape":
            outside = tmp_path / "outside"
            secrets.rename(outside)
            secrets.symlink_to(outside)
        case "same inode":
            config.unlink()
            os.link(secrets, config)
        case "permissions":
            secrets.chmod(0o644)
        case "not readonly":
            mounts[0]["read_only"] = False
        case "create source":
            mounts[1]["bind"]["create_host_path"] = True
        case "wrong app":
            release["application"] = "http"
        case "wrong port":
            release["port"] = 9999
        case "wrong host":
            api["ports"][0]["host_ip"] = "0.0.0.0"
        case "extra port":
            api["ports"].append(api["ports"][0])
        case "override entrypoint":
            api["entrypoint"] = ["sh"]
        case "extra environment":
            api["environment"] = {"UVICORN_RELOAD": "1"}
        case "sql statement logging" | "file logging":
            if fault == "sql statement logging":
                old = "sql_statements_enabled = false"
                new = "sql_statements_enabled = true"
                error = "部署要求关闭 SQL 语句日志"
            else:
                old = "file_enabled = false"
                new = 'file_enabled = true\nbase_dir = "logs"'
                error = "部署要求仅输出 JSON 控制台日志"
            config.write_text(config.read_text().replace(old, new))
            release["config_sha256"] = hashlib.sha256(config.read_bytes()).hexdigest()
            with pytest.raises(PreflightError, match=error):
                verify_release(release, rendered)
            return
        case "wrong mount":
            mounts[1]["target"] = "/wrong"
    with pytest.raises((PreflightError, FileNotFoundError)):
        verify_release(release, rendered)


@pytest.mark.parametrize(
    "folder", ["cost$42", "dir with spaces", "cost$$42", "${OTHER}"]
)
def test_compose_json_bind_sources_decode_once(folder: str) -> None:
    source = f"/release/{folder}/.secrets"
    escaped = source.replace("$", "$$")
    data = json.dumps(
        {"services": {"api": {"volumes": [{"source": escaped}]}}}
    ).encode()
    assert _rendered_release(data)["services"]["api"]["volumes"][0]["source"] == source
    assert json.loads(data)["services"]["api"]["volumes"][0]["source"] == escaped


def test_unresolved_mount_is_rejected() -> None:
    with pytest.raises(PreflightError):
        _rendered_release(
            b'{"services":{"api":{"volumes":[{"source":"/release/$ENV"}]}}}'
        )
