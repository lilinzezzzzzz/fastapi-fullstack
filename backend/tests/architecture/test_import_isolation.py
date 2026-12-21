"""在干净子进程中检查定义模块。用 pytest -s 可查看尚待拆分的可选依赖。"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

# 在第一次导入项目前开始观察，不让父进程已经缓存的模块掩盖隐式依赖。
_PROBE = """
import importlib
import sys
import threading
from pathlib import Path

module_name = sys.argv[1]
root = Path.cwd()
events = set()

def observe(event, args):
    if event == "open" and isinstance(args[0], str):
        path = Path(args[0])
        if path.name in {".env", ".secrets"} or path.suffix == ".toml":
            events.add("read " + path.name)
            raise PermissionError("unexpected configuration access")
    if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto"}:
        events.add(event)
        raise PermissionError("unexpected network access")

sys.addaudithook(observe)
threads = set(threading.enumerate())
module = importlib.import_module(module_name)
if set(threading.enumerate()) - threads:
    events.add("background thread")
if "libs.logger" in sys.modules and sys.modules["libs.logger"]._logger is not None:
    events.add("logger initialization")
if {"app.infra.celery.application", "examples.apps.celery_tasks.application"}.intersection(sys.modules):
    events.add("Celery runtime")
if module_name.startswith("libs.vectors"):
    for name in ("pymilvus", "libs.vectors.backends.milvus"):
        if name in sys.modules:
            events.add("import " + name)
if module_name.endswith(".auth") or module_name in {"app.main", "app.infra.signature", "app.core.stream"}:
    for name in ("app.services.rag", "app.routers.api.rag", "app.cache.agent_action",
                 "app.services.agents", "pymilvus", "celery", "apscheduler", "oss2", "boto3", "grpc",
                 "libs.identity_provider", "app.dao.external_identity", "app.models.external_identity"):
        if name in sys.modules:
            events.add("import " + name)
if not Path(module.__file__).resolve().is_relative_to(root):
    raise RuntimeError("module was imported outside the isolated copy")
for name in ("tests", "examples", "app"):
    if name in sys.modules and not module_name.startswith(name + "."):
        events.add("import " + name)
observed = sorted({"app.services.rag", "pymilvus"} & sys.modules.keys())
print(module_name, "optional imports:", observed)
if events:
    raise RuntimeError(sorted(events))
"""


def _copy_source(tmp_path: Path, *packages: str) -> None:
    for package in packages:
        for source in (ROOT / package).rglob("*.py"):
            target = tmp_path / source.relative_to(ROOT)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)


@pytest.mark.parametrize(
    "module",
    [
        "app.services.auth",
        "app.routers.api.auth",
        "app.main",
        "app.infra.signature",
        "app.core.stream",
        "tests.support",
        "libs.vectors.contracts",
    ],
)
def test_definition_import_without_runtime_files(tmp_path: Path, module: str) -> None:
    """只提供必要的 Python 包，排除示例、运行配置与凭据。"""
    if module.startswith("tests."):
        _copy_source(tmp_path, "tests/support")
        shutil.copyfile(ROOT / "tests/__init__.py", tmp_path / "tests/__init__.py")
    elif module.startswith("app."):
        _copy_source(tmp_path, "app", "libs")
    else:
        _copy_source(tmp_path, "libs")
    result = subprocess.run(
        [sys.executable, "-B", "-E", "-s", "-c", _PROBE, module],
        cwd=tmp_path,
        env={"HOME": str(tmp_path), "TMPDIR": str(tmp_path), "PATH": os.defpath},
        check=False,
        capture_output=True,
        text=True,
        timeout=45,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    print(result.stdout.strip())


def test_runtime_entrypoint_requires_configuration(tmp_path: Path) -> None:
    _copy_source(tmp_path, "entrypoints", "app", "libs")
    result = subprocess.run(
        [sys.executable, "-B", "-E", "-s", "-c", "import entrypoints.api"],
        cwd=tmp_path,
        env={"HOME": str(tmp_path), "TMPDIR": str(tmp_path), "PATH": os.defpath},
        check=False,
        capture_output=True,
        text=True,
        timeout=45,
    )
    assert result.returncode != 0
    assert "configs/app.toml 文件缺失" in result.stderr, result.stderr


def test_collection_does_not_request_integration_secrets(tmp_path: Path) -> None:
    """即使 integration 用例被排除，也要检查 conftest 和测试模块顶层。"""
    script = """
import os
import pytest

observed = set()
get = os.environ.get
def monitored(key, default=None):
    if key in {"TEST_REDIS_URL", "ALIYUN_API_KEY", "TEST_MILVUS_URI"}:
        observed.add(key)
    return get(key, default)

os.environ.get = monitored
result = pytest.main([
    "--collect-only", "-q", "-p", "no:cacheprovider", "-m", "not integration",
    "tests/llm/test_chat_completions_integration.py",
    "tests/vector/backends/test_milvus_integration.py",
])
assert result == pytest.ExitCode.NO_TESTS_COLLECTED
assert not observed, sorted(observed)
"""
    result = subprocess.run(
        [sys.executable, "-B", "-E", "-s", "-c", script],
        cwd=ROOT,
        env={"HOME": str(tmp_path), "TMPDIR": str(tmp_path), "PATH": os.defpath},
        check=False,
        capture_output=True,
        text=True,
        timeout=45,
    )
    assert result.returncode == 0, result.stderr
