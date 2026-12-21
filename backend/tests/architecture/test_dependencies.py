"""检查项目内的直接依赖，不导入应用或读取运行配置。"""

import ast
import json
from collections.abc import Iterator
from importlib.util import resolve_name
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNTIME_ROOTS = ("entrypoints", "app", "libs", "migrations", "examples")


def _literal_import(call: ast.Call, package: str) -> str | None:
    """仅解析可静态确定的模块名，不执行导入表达式。"""
    function = ast.unparse(call.func)
    if function not in {"import_module", "importlib.import_module", "__import__"}:
        return None
    keywords = {kw.arg: kw.value for kw in call.keywords}
    name = call.args[0] if call.args else keywords.get("name")
    if not isinstance(name, ast.Constant) or not isinstance(name.value, str):
        return None
    if not name.value.startswith("."):
        return name.value
    if function == "__import__":
        return None
    parent = call.args[1] if len(call.args) > 1 else keywords.get("package")
    if isinstance(parent, ast.Name) and parent.id == "__package__":
        return resolve_name(name.value, package)
    if isinstance(parent, ast.Constant) and isinstance(parent.value, str):
        return resolve_name(name.value, parent.value)
    return None


def _imports(path: Path, source: str) -> Iterator[tuple[int, str]]:
    """提取普通导入、包成员导入和使用字面量的动态导入，包括函数体中的依赖。"""
    package = ".".join(path.parent.parts)
    for node in ast.walk(ast.parse(source, filename=str(path))):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name
        elif isinstance(node, ast.ImportFrom):
            module = resolve_name("." * node.level + (node.module or ""), package)
            for alias in node.names:
                yield node.lineno, f"{module}.{alias.name}"
        elif isinstance(node, ast.Call):
            if target := _literal_import(node, package):
                yield node.lineno, target
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if node.value is None or not any(
                isinstance(name, ast.Name) and name.id == "CELERY_INCLUDE_MODULES"
                for name in targets
            ):
                continue
            # Worker 按模块名发现任务，静态 import 无法覆盖这些字符串。
            for item in ast.walk(node.value):
                if isinstance(item, ast.Constant) and isinstance(item.value, str):
                    yield item.lineno, item.value


def _violation(path: Path, target: str) -> str | None:
    owner = path.parts[0]
    parts = tuple(target.split("."))
    dependency = parts[0]
    if dependency in {"internal", "backend", "pkg"}:
        return "错误的工程导入根"
    if dependency == "tests" or (dependency in RUNTIME_ROOTS and "tests" in parts):
        return "运行时代码依赖测试"
    if owner != "examples" and dependency == "examples":
        return "核心工程依赖示例"
    if owner == dependency == "examples":
        size = 3 if path.parts[1] == "apps" else 2
        if len(path.parts) > size and parts[:size] != path.parts[:size]:
            return "示例跨应用引用"
    if owner == "libs" and dependency in {"app", "entrypoints", "migrations"}:
        return "基础库依赖应用"
    if path.parts[:2] == ("app", "services") and parts[:2] == ("app", "routers"):
        return "业务服务依赖 HTTP 路由"
    return None


def test_runtime_dependencies() -> None:
    violations: list[str] = []
    for name in RUNTIME_ROOTS:
        directory = ROOT / name
        if name == "examples" and not directory.exists():
            continue
        files = sorted(directory.rglob("*.py"))
        assert files, f"未找到 {name} 的源码，请核对扫描范围"
        for file in files:
            path = file.relative_to(ROOT)
            if "tests" in path.parts:
                continue
            for line, target in _imports(path, file.read_text(encoding="utf-8")):
                reason = _violation(path, target)
                if reason:
                    violations.append(f"{path}:{line} {reason} → {target}")
    logging_config = Path("entrypoints/uvicorn_logging.json")
    config = json.loads((ROOT / logging_config).read_text(encoding="utf-8"))
    for handler in config["handlers"].values():
        if target := handler.get("()"):
            if reason := _violation(logging_config, target):
                violations.append(f"{logging_config} {reason} → {target}")
    assert not violations, "\n".join(violations)


@pytest.mark.parametrize(
    ("path", "source", "expected"),
    [
        ("libs/a.py", "import os, app.config as cfg", ["基础库依赖应用"]),
        ("app/main.py", "from pkg import logger", ["错误的工程导入根"]),
        ("libs/a.py", 'import_module("pkg.ids")', ["错误的工程导入根"]),
        ("app/main.py", "import internal.config", ["错误的工程导入根"]),
        ("libs/a.py", "from backend.app import config", ["错误的工程导入根"]),
        ("libs/a.py", "from entrypoints import api", ["基础库依赖应用"]),
        (
            "app/tasks/scheduler.py",
            'CELERY_INCLUDE_MODULES = ["app.tasks.a", "examples.tasks.b"]',
            ["核心工程依赖示例"],
        ),
        ("app/a.py", "from examples.api import app", ["核心工程依赖示例"]),
        (
            "app/tasks/scheduler.py",
            'CELERY_INCLUDE_MODULES: list[str] = ["examples.tasks.probe"]',
            ["核心工程依赖示例"],
        ),
        (
            "app/services/auth.py",
            'importlib.import_module(name="app.routers.api")',
            ["业务服务依赖 HTTP 路由"],
        ),
        (
            "app/services/auth.py",
            'importlib.import_module("..routers.api.auth", __package__)',
            ["业务服务依赖 HTTP 路由"],
        ),
        (
            "libs/a.py",
            'import_module(name=".auth", package="app.services")',
            ["基础库依赖应用"],
        ),
        (
            "app/services/agents/router.py",
            'import_module("...agents.router", package=__package__)',
            [],
        ),
        (
            "entrypoints/api.py",
            'importlib.import_module("examples.api")',
            ["核心工程依赖示例"],
        ),
        ("migrations/env.py", "import tests.support", ["运行时代码依赖测试"]),
        ("examples/api/app.py", "from .tests import data", ["运行时代码依赖测试"]),
        (
            "app/services/auth.py",
            "def load():\n    from app import routers as http",
            ["业务服务依赖 HTTP 路由"],
        ),
        (
            "app/services/agents/__init__.py",
            "from ...routers.api import agent",
            ["业务服务依赖 HTTP 路由"],
        ),
        (
            "app/services/auth.py",
            "from ..routers import auth",
            ["业务服务依赖 HTTP 路由"],
        ),
        (
            "app/services/agents/router.py",
            "from app.agents import router",
            [],
        ),
        ("examples/api/app.py", "from app.main import create_app\nimport libs", []),
        (
            "examples/api/routes.py",
            "from examples.apps.identity_provider import login",
            ["示例跨应用引用"],
        ),
        (
            "examples/apps/identity_provider/app.py",
            "import examples.apps.celery_tasks.application",
            ["示例跨应用引用"],
        ),
        (
            "examples/apps/identity_provider/app.py",
            "from .config import IdentitySettings",
            [],
        ),
        ("app/main.py", "from app.routers import internal", []),
        ("libs/a.py", "from . import database\nimport internal_tools, testsupport", []),
    ],
)
def test_dependency_rules(path: str, source: str, expected: list[str]) -> None:
    file = Path(path)
    assert [
        reason
        for _, target in _imports(file, source)
        if (reason := _violation(file, target))
    ] == expected
