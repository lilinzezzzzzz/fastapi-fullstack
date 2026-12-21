"""独立 HTTP 示例使用自己的配置和数据库，结构与核心一致。"""

from pathlib import Path

from fastapi import FastAPI

from app import BASE_DIR
from app.config import Settings, load_api_config
from app.main import create_app
from app.routers import api, internal
from examples.api.routes import internal as signed_routes
from examples.api.routes import protected, router


def register_demo_routes(app: FastAPI) -> None:
    app.include_router(api.build_router(protected))
    app.include_router(internal.build_router(signed_routes))
    app.include_router(router, prefix="/v1/public")


def create_demo_app() -> FastAPI:
    return create_app(
        load_api_config(Path(__file__).resolve().parent, Settings, application="http"),
        routes=register_demo_routes,
        history=BASE_DIR / "migrations",
    )
