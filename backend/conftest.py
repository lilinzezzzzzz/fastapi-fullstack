"""后端和独立示例共享的测试隔离。这里不加载应用配置、ORM 注册表或可选客户端。"""

import asyncio
import os
import shutil
import subprocess
import time
import tomllib
from collections.abc import AsyncGenerator, Callable, Generator
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from libs.database.session import new_async_engine


def pytest_configure(config: pytest.Config) -> None:
    """
    pytest 配置钩子，在测试开始前执行。

    用于注册自定义 markers。
    """
    # 注册自定义 markers
    config.addinivalue_line(
        "markers", "integration: 集成测试，需要 Redis/Celery 等外部服务"
    )
    config.addinivalue_line("markers", "slow: 慢速测试，耗时较长")
    config.addinivalue_line("markers", "unit: 单元测试，不依赖外部服务")


@pytest.fixture(autouse=True)
def isolate_logging() -> Generator[None]:
    """绑定真实 Loguru；每个测试自行配置输出，结束后清理自己添加的 sink。"""
    from loguru import logger

    import libs.logger as logger_module

    # 独立持有日志替身，让用例的 monkeypatch 在应用资源 reset 前恢复数据库等引用。
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(logger_module, "_logger", logger)
        patch.setattr(logger_module, "_logger_manager", None)
        logger.remove()
        try:
            yield
        finally:
            logger.complete()
            logger.remove()
            logger.configure(extra={}, patcher=lambda record: None)


@pytest.fixture(autouse=True)
def isolate_request_context() -> Generator[None]:
    """为每个测试建立独立上下文，离开时恢复调用方原状态。"""
    from libs.request_context import scoped_values

    with scoped_values():
        yield


@pytest.fixture
def anyio_backend() -> str:
    """配置 anyio 后端为 asyncio"""
    return "asyncio"


@pytest_asyncio.fixture
async def db_engine() -> AsyncGenerator[AsyncEngine]:
    """每个测试拥有独立的内存库，表由使用它的应用夹具选择。"""
    engine = new_async_engine(database_uri="sqlite+aiosqlite:///:memory:", echo=False)
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.fixture
def session_factory(db_engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """只创建会话工厂，不隐式引入任何业务表。"""
    return async_sessionmaker(bind=db_engine, expire_on_commit=False, autoflush=False)


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--run-postgresql-migrations",
        action="store_true",
        default=False,
        help="使用 Docker postgres:17 一次性容器验证 Alembic 迁移",
    )


@pytest.fixture
def postgres_endpoint(
    request: pytest.FixtureRequest,
) -> Generator[tuple[int, str]]:
    """仅在集成用例主动申请时创建本地临时库，归还端口和合成密码。"""
    password = "alembic_test%@:/"
    if not request.config.getoption("--run-postgresql-migrations"):
        pytest.skip("需要 --run-postgresql-migrations、Docker 和本地 postgres:17 镜像")
    if shutil.which("docker") is None:
        pytest.skip("需要 Docker CLI")
    endpoint = (
        os.environ.get("DOCKER_HOST")
        or subprocess.run(
            ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        ).stdout.strip()
    )
    if not endpoint.startswith("unix://") or (
        os.environ.get("DOCKER_HOST") and os.environ.get("DOCKER_CONTEXT")
    ):
        pytest.fail("需要无冲突的本地 Docker Unix socket")
    available = subprocess.run(
        ["docker", "info"],
        check=False,
        capture_output=True,
        text=True,
        timeout=15,
    )
    if available.returncode != 0:
        pytest.skip("需要运行中的 Docker daemon")

    container_id = subprocess.run(
        [
            "docker",
            "run",
            "--detach",
            "--rm",
            "--pull=never",
            "--name",
            f"fastapi-fullstack-migrations-{uuid4().hex}",
            "--publish",
            "127.0.0.1::5432",
            "--env",
            "POSTGRES_USER=alembic_test",
            "--env",
            f"POSTGRES_PASSWORD={password}",
            "--env",
            "POSTGRES_DB=alembic_test",
            "postgres:17",
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    ).stdout.strip()
    try:
        binding = subprocess.run(
            ["docker", "port", container_id, "5432/tcp"],
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
        ).stdout.strip()
        assert binding.startswith("127.0.0.1:")
        port = int(binding.rsplit(":", 1)[1])

        # 通过实际发布的宿主机端口完成认证与查询，再交给迁移和进程测试。
        async def wait_for_database() -> None:
            import asyncpg

            deadline = time.monotonic() + 30
            while True:
                try:
                    connection = await asyncpg.connect(
                        host="127.0.0.1",
                        port=port,
                        database="alembic_test",
                        user="alembic_test",
                        password=password,
                        timeout=2,
                    )
                    try:
                        assert await connection.fetchval("SELECT 1", timeout=2) == 1
                    finally:
                        await connection.close(timeout=2)
                    return
                except (
                    OSError,
                    asyncpg.CannotConnectNowError,
                    asyncpg.ConnectionDoesNotExistError,
                ):
                    if time.monotonic() >= deadline:
                        raise
                    await asyncio.sleep(0.2)

        asyncio.run(wait_for_database())
        yield port, password
    finally:
        subprocess.run(
            ["docker", "rm", "--force", "--volumes", container_id],
            capture_output=True,
            check=True,
            timeout=15,
        )


if TYPE_CHECKING:
    from app.config import Settings


@pytest.fixture
def check_template(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Callable[[Path, type[Settings]], None]:
    """对调用方准备的临时文件验证固定来源，不导入任何示例或访问工作区运行配置。"""
    from app import config as config_module
    from app.config import AppSettings
    from libs.config_loader.fixed import ConfigurationError

    def check(root: Path, model: type[Settings]) -> None:
        assert root.resolve().is_relative_to(tmp_path.resolve())
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("APP_ENV", "prod")
        monkeypatch.setenv("BACKEND_CONFIG_DIR", str(tmp_path))
        monkeypatch.setenv("JWT_SECRET", "ignored")
        monkeypatch.setenv("DEBUG", "true")
        (tmp_path / ".env").write_text("APP_ENV=dev")
        (root / ".env").write_text("APP_ENV=test")
        (root / "configs/app.test.toml").write_text("invalid")
        path = root / "configs/app.toml"
        original = path.read_text()
        config = config_module.load_config(root, model)
        assert config.app.environment == "local"
        assert not config.debug
        assert config.secrets.jwt_secret.get_secret_value() == "test-only"
        assert "test-only" not in repr(config)
        assert "secrets" not in config.model_dump()
        template = tomllib.loads(original)
        assert set(template["app"]) == set(AppSettings.model_fields)
        assert (
            template["redis"]["max_connections"] == config.redis.max_connections == 20
        )
        assert (
            template["db"]["slow_query_threshold_seconds"]
            == config.db.slow_query_threshold_seconds
            == 0.5
        )
        path.write_text(
            original.replace('environment = "local"', 'environment = "preview-42"')
        )
        preview = config_module.load_config(root, model)
        assert preview.app.environment == "preview-42"
        assert preview.app.namespace != config.app.namespace
        assert preview.model_dump(
            exclude={"app": {"environment"}}
        ) == config.model_dump(exclude={"app": {"environment"}})
        for invalid in ("", "A", "../a", "a:b", "a b", "-name", "a" * 65):
            path.write_text(
                original.replace('environment = "local"', f'environment = "{invalid}"')
            )
            with pytest.raises(ConfigurationError):
                config_module.load_config(root, model)
        for content in (
            'JWT_SECRET="private-marker"\n' + original,
            'APP_ENV="test"\n' + original,
            original.replace("debug = false", ""),
            original.replace("[db]", "[db]\nunknown=1"),
        ):
            path.write_text(content)
            with pytest.raises(ConfigurationError) as error:
                config_module.load_config(root, model)
            assert "private-marker" not in str(error.value)
        path.write_text(original)
        credentials = root / ".secrets"
        valid = credentials.read_text()
        for content in (
            valid + "\nDEBUG=true",
            valid + "\nAPP_ENV=test",
            valid.replace("JWT_SECRET=test-only", "JWT_SECRET="),
        ):
            credentials.write_text(content)
            with pytest.raises(ConfigurationError):
                config_module.load_config(root, model)
        credentials.write_text(valid)
        for file in (credentials, path):
            saved = file.read_bytes()
            file.unlink()
            with pytest.raises(ConfigurationError, match="文件缺失"):
                config_module.load_config(root, model)
            assert not file.exists()
            file.write_bytes(saved)

    return check


@pytest.fixture
def redis_endpoint(
    postgres_endpoint: tuple[int, str],
) -> Generator[tuple[str, int]]:
    """与 PostgreSQL 共用已核对的本地 Docker 上下文，独立创建 Redis。"""
    container = subprocess.run(
        [
            "docker",
            "run",
            "--detach",
            "--pull=never",
            "--publish",
            "127.0.0.1::6379",
            "redis:7.4-alpine",
        ],
        check=True,
        text=True,
        capture_output=True,
        timeout=30,
    ).stdout.strip()
    try:
        address = subprocess.run(
            ["docker", "port", container, "6379/tcp"],
            check=True,
            text=True,
            capture_output=True,
            timeout=10,
        ).stdout.strip()
        assert address.startswith("127.0.0.1:")
        port = int(address.rsplit(":", 1)[1])
        deadline = time.monotonic() + 15
        while True:
            ping = subprocess.run(
                ["docker", "exec", container, "redis-cli", "ping"],
                check=False,
                capture_output=True,
                text=True,
                timeout=5,
            )
            if ping.returncode == 0 and ping.stdout.strip() == "PONG":
                break
            if time.monotonic() >= deadline:
                pytest.fail("Redis startup timed out")
            time.sleep(0.1)
        yield container, port
    finally:
        subprocess.run(
            ["docker", "rm", "--force", "--volumes", container],
            check=True,
            capture_output=True,
            timeout=30,
        )
