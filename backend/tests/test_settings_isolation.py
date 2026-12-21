"""在独立 pytest 进程中验证配置缓存与路由装配的执行顺序。"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    "preload_auth",
    [False, True],
    ids=["cold_auth", "preloaded_auth"],
)
def test_settings_reset_then_core_routes(
    tmp_path: Path,
    preload_auth: bool,
) -> None:
    project = tmp_path / "project"
    from tests.config.test_config import write_template

    write_template(project, PROJECT_ROOT)
    (tmp_path / ".env").write_text("APP_ENV=dev")
    (project / "configs/app.test.toml").write_text("debug='invalid'")
    arguments = [
        "tests/config/test_config.py::test_get_settings_caches_until_reset",
        "tests/api/test_route_registration.py::test_registered_openapi_excludes_span_demo",
        "-q",
        "--basetemp",
        str(tmp_path / "nested-pytest"),
    ]
    script = f"""
import sys
from pathlib import Path

import pytest
import app.config as config_module

root = Path({str(project)!r})
assert config_module.load_config(root, config_module.Settings).app.environment == "local"

if {preload_auth!r}:
    import app.services.auth
assert ("app.services.auth" in sys.modules) is {preload_auth!r}

class VerifyCollection:
    def pytest_collection_finish(self, session):
        assert [item.nodeid for item in session.items] == {arguments[:2]!r}

    def pytest_runtest_logfinish(self, nodeid, location):
        assert config_module._active is None

raise SystemExit(pytest.main({arguments!r}, plugins=[VerifyCollection()]))
"""
    environment = dict(os.environ)
    for key in ("PYTEST_CURRENT_TEST", "PYTEST_ADDOPTS"):
        environment.pop(key, None)
    environment["APP_ENV"] = "test"
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=PROJECT_ROOT,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "2 passed" in result.stdout
