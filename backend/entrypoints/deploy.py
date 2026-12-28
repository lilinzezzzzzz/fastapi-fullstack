"""仓库部署 CLI。只接受受信发布清单和 Compose 参数文件，预检失败不执行业务操作。"""

import argparse
import hashlib
import json
import os
import stat
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

from app import BASE_DIR
from app.config import RedisSettings, Settings, load_config

ROOT = BASE_DIR.parent


class PreflightError(RuntimeError):
    """只携带不含外部输入的失败原因。"""


def _validate_file(path: Path, root: Path, *, secret: bool) -> None:
    if path.resolve(strict=True) != path or not path.is_relative_to(root):
        raise PreflightError("配置路径越界或包含符号链接")
    info = path.stat()
    if not stat.S_ISREG(info.st_mode):
        raise PreflightError("需要普通文件")
    mode = stat.S_IMODE(info.st_mode)
    if secret and mode & ~0o640:
        raise PreflightError("凭据权限过宽")


def _probe_mounts(
    api: dict[str, Any], env: dict[str, str], release: dict[str, Any]
) -> None:
    """Docker Desktop 的绑定文件 UID 可能不同于宿主机，使用实际非 root 用户检查。"""
    image = api["image"]
    identity = subprocess.run(
        [
            "docker",
            "image",
            "inspect",
            "--format",
            '{{.Config.User}} {{index .Config.Labels "io.fastapi-fullstack.application"}}',
            image,
        ],
        env=env,
        capture_output=True,
        text=True,
        check=True,
        timeout=15,
    )
    if identity.stdout.strip() != "10001:10001 core":
        raise PreflightError("镜像应用或运行用户不匹配")
    args = [
        "docker",
        "run",
        "--rm",
        "--pull=never",
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--entrypoint=python",
    ]
    for volume in api["volumes"]:
        source = volume["source"]
        if any(char in source for char in ',\n"'):
            raise PreflightError("挂载路径包含不支持的字符")
        args.extend(
            ["--mount", f"type=bind,src={source},dst={volume['target']},readonly"]
        )
    probe = """
import hashlib, os, stat, sys
for path in sys.argv[1:]:
    info = os.stat(path)
    if not stat.S_ISREG(info.st_mode) or not os.access(path, os.R_OK):
        raise SystemExit(1)
    if path.endswith(".secrets") and stat.S_IMODE(info.st_mode) & ~0o640:
        raise SystemExit(1)
    with open(path, "rb") as source:
        print(hashlib.file_digest(source, "sha256").hexdigest())
# 与 Uvicorn 使用同一个入口，只装配路由，不启动 lifespan。
sys.path.insert(0, os.getcwd())
from uvicorn.importer import import_from_string
import_from_string("entrypoints.api:app")
"""
    result = subprocess.run(
        [
            *args,
            image,
            "-I",
            "-c",
            probe,
            *(v["target"] for v in api["volumes"]),
        ],
        env=env,
        capture_output=True,
        check=True,
        timeout=30,
    )
    expected = [
        release[
            "secrets_sha256" if v["target"].endswith(".secrets") else "config_sha256"
        ]
        for v in api["volumes"]
    ]
    if result.stdout.decode("ascii").splitlines() != expected:
        raise PreflightError("容器实际挂载与发布摘要不匹配")


def verify_release(release: dict[str, Any], rendered: dict[str, Any]) -> None:
    """配置根、目标和两个发布摘要来自独立受信渠道，不从运行文件推导预期值。"""
    root = Path(release["root"])
    if not root.is_absolute() or root.resolve(strict=True) != root or root == Path("/"):
        raise PreflightError("需要规范化的绝对发布目录")
    services = rendered["services"]
    if set(services) != {"api"} or rendered["name"] != release["project"]:
        raise PreflightError("部署项目或服务不匹配")
    api = services["api"]
    if (
        release.get("application", "core") != "core"
        or api["image"] != release["image"]
        or api["command"] != ["/app/entrypoints/run_api.sh"]
        or api.get("entrypoint") is not None
        or api.get("environment")
        or api.get("user") is not None
        or api.get("privileged")
    ):
        raise PreflightError("应用、镜像或入口不匹配")
    ports = api.get("ports", [])
    if (
        len(ports) != 1
        or ports[0].get("host_ip") != release.get("host", "127.0.0.1")
        or ports[0].get("published") != str(release.get("port", 8000))
        or ports[0].get("target") != 8000
        or ports[0].get("protocol") != "tcp"
    ):
        raise PreflightError("发布地址或端口不匹配")
    mounts = api["volumes"]
    if len(mounts) != 2:
        raise PreflightError("只允许两个文件挂载")
    paths = (root / "configs/app.toml", root / ".secrets")
    for path in paths:
        expected = str(Path("/app") / path.relative_to(root))
        if not any(
            volume["type"] == "bind"
            and volume["source"] == str(path)
            and volume["target"] == expected
            and volume.get("read_only") is True
            and volume.get("bind", {}).get("create_host_path") is False
            for volume in mounts
        ):
            raise PreflightError("展开的挂载不匹配")
        _validate_file(path, root, secret=path.name == ".secrets")
    if paths[0].samefile(paths[1]):
        raise PreflightError("两个挂载不能指向同一文件")
    for path, key in zip(paths, ("config_sha256", "secrets_sha256"), strict=True):
        if hashlib.sha256(path.read_bytes()).hexdigest() != release[key]:
            raise PreflightError("发布摘要不匹配")
    config = load_config(root, Settings)
    if config.db.type != "postgresql" or config.debug:
        raise PreflightError("部署要求 PostgreSQL 且关闭调试")
    if config.log.sql_statements_enabled:
        raise PreflightError("部署要求关闭 SQL 语句日志")
    if (
        config.log.format.value != "json"
        or config.log.file_enabled
        or not config.log.console_enabled
    ):
        raise PreflightError("部署要求仅输出 JSON 控制台日志")
    if (config.app.name, config.app.environment) != (
        release["name"],
        release["environment"],
    ):
        raise PreflightError("应用身份不匹配")
    db = config.db
    database = [db.host, db.port, db.database, db.username]
    # 与运行配置共用 IPv6 字面量规范化，但不修改独立清单。
    host, port, db_index = release["redis"]
    expected_redis = RedisSettings.model_validate(
        {"host": host, "port": port, "db": db_index}, strict=True
    )
    read = config.sqlalchemy_read_database_uri
    replica = [read.host, read.port, read.database, read.username] if read else None
    if (
        database != release["database"]
        or (config.redis.host, config.redis.port, config.redis.db)
        != (expected_redis.host, expected_redis.port, expected_redis.db)
        or replica != release.get("replica")
    ):
        raise PreflightError("资源目标不匹配")


def _rendered_release(data: bytes) -> dict[str, Any]:
    """Compose 将字面量美元符序列化为双写。仅给宿主机文件核验和探针解码一次。"""
    rendered = json.loads(data)
    for mount in rendered["services"]["api"]["volumes"]:
        source = mount["source"]
        if "$" in source.replace("$$", ""):
            raise PreflightError("展开的挂载路径包含未转义变量")
        mount["source"] = source.replace("$$", "$")
    return rendered


def _docker_environment() -> dict[str, str]:
    """只解析一次 Docker 目标，后续进程不继承 shell 中的编排变量。"""
    env = {
        key: os.environ[key] for key in ("HOME", "PATH", "TMPDIR") if key in os.environ
    }
    config = os.environ.get("DOCKER_CONFIG")
    if config is not None:
        if not Path(config).is_absolute() or not Path(config).is_dir():
            raise PreflightError("Docker 配置目录无效")
        env["DOCKER_CONFIG"] = config
    host = os.environ.get("DOCKER_HOST")
    context = os.environ.get("DOCKER_CONTEXT")
    if host is not None and context is not None:
        raise PreflightError("不能同时指定 Docker 主机和上下文")
    if host is None:
        args = [
            "docker",
            "context",
            "inspect",
            "--format",
            "{{.Endpoints.docker.Host}}",
        ]
        if context is not None:
            if not context or context.startswith("-") or context.strip() != context:
                raise PreflightError("Docker 上下文无效")
            args.append(context)
        result = subprocess.run(
            args, env=env, capture_output=True, text=True, check=True, timeout=10
        )
        if result.stderr:
            raise PreflightError("无法确认 Docker 上下文")
        host = result.stdout.removesuffix("\n")
    path = host.removeprefix("unix://")
    if (
        not host.startswith("unix:///")
        or path.startswith("//")
        or any(c in host for c in "\r\n?#%")
        or host.strip() != host
        or not Path(path).is_socket()
    ):
        raise PreflightError("需要有效的本地 Docker Unix socket")
    env["DOCKER_HOST"] = host
    return env


def run(action: str, release_file: Path, env_file: Path) -> None:
    release = tomllib.loads(release_file.read_text(encoding="utf-8"))
    env = _docker_environment()
    command = [
        "docker",
        "compose",
        "--project-directory",
        str(ROOT),
        "--env-file",
        str(env_file),
        "-f",
        str(ROOT / "compose.yaml"),
    ]
    resolved = subprocess.run(
        [*command, "config", "--format", "json"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        check=True,
        timeout=30,
    )
    rendered = _rendered_release(resolved.stdout)
    verify_release(release, rendered)
    _probe_mounts(rendered["services"]["api"], env, release)
    verify_release(release, rendered)
    print("发布预检通过", flush=True)
    if action == "check":
        return
    # 复用已核对的展开结果，禁止第二次读取可能发生变化的编排参数。
    args = {
        "up": ["up", "-d", "--no-build", "--pull", "never", "--wait", "api"],
        "migrate": [
            "run",
            "--rm",
            "--no-deps",
            "-T",
            "--pull",
            "never",
            "api",
            "python",
            "-m",
            "alembic",
            "-c",
            "alembic.ini",
            "upgrade",
            "head",
        ],
    }
    subprocess.run(
        [
            "docker",
            "compose",
            "--project-directory",
            str(ROOT),
            "--env-file",
            os.devnull,
            "-f",
            "-",
            *args[action],
        ],
        input=resolved.stdout,
        cwd=ROOT,
        env=env,
        capture_output=True,
        check=True,
        timeout=600,
    )
    print("操作完成")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("check", "up", "migrate"))
    parser.add_argument("--release", type=Path, required=True)
    parser.add_argument("--env-file", type=Path, default=ROOT / ".env")
    options = parser.parse_args()
    try:
        run(
            options.action,
            ROOT / options.release,
            (ROOT / options.env_file).resolve(strict=True),
        )
    except PreflightError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"部署预检或执行失败 ({type(exc).__name__})", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
