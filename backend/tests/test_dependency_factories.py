"""轻量依赖只在请求内复用，不能持有上次启动的应用身份。"""

from pathlib import Path
from typing import Annotated
from unittest.mock import AsyncMock, call

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.cache import auth, endpoint_guard
from app.config import Settings, init_settings, load_config, reset_settings
from app.core import AppException, errors
from app.dao.user import new_user_dao
from app.services.auth import AuthService, new_auth_service
from app.services.user import new_user_service
from tests.config.test_config import write_template


@pytest.mark.asyncio
async def test_rebinding_settings_rebuilds_namespaced_dependencies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_template(tmp_path, Path(__file__).resolve().parents[1])
    redis = AsyncMock()
    redis.get_value.return_value = None
    monkeypatch.setattr(auth, "redis_client", redis)
    monkeypatch.setattr(endpoint_guard, "redis_client", redis)
    for name in ("first", "second"):
        config = load_config(tmp_path, Settings)
        config.app.name = name
        init_settings(config)
        try:
            with pytest.raises(AppException) as exc:
                await new_auth_service().verify_token("test-session")
            assert exc.value.error is errors.Unauthorized
            await endpoint_guard.new_endpoint_guard_cache().get_rules_payload("rules")
        finally:
            reset_settings()
    assert redis.get_value.await_args_list == [
        call("first:local:auth:token:test-session"),
        call("first:local:guard:rules"),
        call("second:local:auth:token:test-session"),
        call("second:local:guard:rules"),
    ]


def test_fastapi_dependency_reuse_is_request_scoped(tmp_path: Path) -> None:
    write_template(tmp_path, Path(__file__).resolve().parents[1])
    init_settings(load_config(tmp_path, Settings))
    app = FastAPI()
    seen: list[AuthService] = []

    @app.get("/")
    def probe(
        first: Annotated[AuthService, Depends(new_auth_service)],
        second: Annotated[AuthService, Depends(new_auth_service)],
    ) -> bool:
        seen.append(first)
        return first is second

    with TestClient(app) as client:
        assert client.get("/").json() is True
        assert client.get("/").json() is True
    assert seen[0] is not seen[1]
    assert new_user_service() is not new_user_service()
    assert new_user_dao() is not new_user_dao()
