"""ASGI entrypoint for the FastAPI API service."""

from app import BASE_DIR
from app.config import Settings, load_api_config
from app.main import create_app

app = create_app(load_api_config(BASE_DIR, Settings, application="core"))

__all__ = ["app"]
