"""实验接口由独立 app 装配，常规业务 app 不暴露它们。"""

import pytest
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient

from app.main import register_exception, register_router
from examples.api import app as demo_module
from examples.api.routes import router

VALIDATE = "/v1/public/test/test_validation_error"
DEMO_PATHS = {
    "/v1/user/hello-world": "GET",
    VALIDATE: "POST",
    "/v1/internal/demo/ping": "GET",
    "/v1/public/test/events": "GET",
}


def test_only_demo_app_registers_experimental_routes(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    app = FastAPI()
    register_router(app)
    assert not set(DEMO_PATHS).intersection(app.openapi()["paths"])
    assert "/v1/auth/login" in app.openapi()["paths"]

    from pathlib import Path

    from app.config import Settings, load_config
    from examples.api.tests.support import write_template

    write_template(tmp_path, Path(demo_module.__file__).parent)
    monkeypatch.setattr(demo_module, "__file__", str(tmp_path / "app.py"))
    demo = demo_module.create_demo_app()
    assert demo.state.config == load_config(tmp_path, Settings)
    paths = demo.openapi()["paths"]
    assert paths.keys() - app.openapi()["paths"].keys() == DEMO_PATHS.keys()
    for path, method in DEMO_PATHS.items():
        assert set(paths[path]) == {method.lower()}
    assert "/v1/auth/login" in demo.openapi()["paths"]


@pytest.mark.asyncio
@pytest.mark.parametrize("path", DEMO_PATHS)
async def test_normal_app_does_not_serve_experimental_routes(path: str) -> None:
    app = FastAPI()
    register_router(app)
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        method = DEMO_PATHS[path]
        response = await client.request(method, path)
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_demo_validation_uses_existing_response_envelope() -> None:
    app = FastAPI()
    app.include_router(router, prefix="/v1/public")
    register_exception(app)
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        valid = await client.post(
            VALIDATE,
            json={"name": "demo", "age": 20, "email": "demo@example.com"},
        )
        invalid = await client.post(
            VALIDATE,
            json={"name": "x", "age": -1, "email": "invalid"},
        )
        failure = await client.post(
            VALIDATE, json={"name": "demo", "age": 17, "email": "demo@example.com"}
        )
    assert valid.status_code == 200
    assert valid.json()["code"] == 20000
    assert valid.json()["data"]["name"] == "demo"
    assert invalid.status_code == 200
    assert invalid.json()["code"] == 40000
    assert failure.status_code == 200
    assert failure.json()["code"] == 40006


def test_http_template(tmp_path, check_template) -> None:
    from pathlib import Path

    from app.config import Settings, load_config
    from examples.api.tests.support import write_template

    root = tmp_path / "target"
    write_template(root, Path(demo_module.__file__).parent)
    check_template(root, Settings)
    config = load_config(root, Settings)
    assert config.app.title == "FastAPI Fullstack"
    assert config.app.name == config.otel.service_name == config.db.database == "http"
