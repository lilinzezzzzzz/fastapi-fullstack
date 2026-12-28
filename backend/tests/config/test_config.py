import json
import sys
import tomllib
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import get_origin
from unittest.mock import MagicMock

import pytest
from pydantic import AnyHttpUrl, BaseModel, ValidationError
from redis.asyncio import ConnectionPool
from sqlalchemy import text
from sqlalchemy.engine import URL, make_url

import app.config as config_module
from app.config import (
    AppSettings,
    DatabaseReadReplicaSettings,
    DatabaseSettings,
    LogSettings,
    OtelSettings,
    SecretsSettings,
    Settings,
)
from libs.config_loader.fixed import ConfigurationError
from libs.database import new_async_engine
from tests.support.config import write_template


def test_get_settings_caches_until_reset() -> None:
    first = MagicMock(spec=Settings)
    second = MagicMock(spec=Settings)
    config_module.init_settings(first)
    assert config_module.get_settings() is first
    with pytest.raises(RuntimeError, match="already active"):
        config_module.init_settings(second)
    config_module.reset_settings()
    with pytest.raises(RuntimeError, match="not been initialized"):
        config_module.get_settings()
    config_module.init_settings(second)
    assert config_module.get_settings() is second


def _write_env_file(path: Path, values: dict[str, str]) -> None:
    path.write_text(
        "\n".join(f"{key}={value}" for key, value in values.items()) + "\n",
        encoding="utf-8",
    )


def _toml_literal(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, list):
        return "[" + ", ".join(_toml_literal(item) for item in value) + "]"
    if isinstance(value, dict):
        return (
            "{"
            + ", ".join(f"{key} = {_toml_literal(item)}" for key, item in value.items())
            + "}"
        )
    raise TypeError(f"unsupported TOML test value: {value!r}")


_FIELD_PATHS: dict[str, tuple[str, str]] = {
    "DEBUG": ("", "debug"),
    "APP_NAME": ("app", "name"),
    "APP_ENVIRONMENT": ("app", "environment"),
    "APP_TITLE": ("app", "title"),
    "APP_VERSION": ("app", "version"),
    "APP_DOCS_ENABLED": ("app", "docs_enabled"),
    "APP_REDOC_ENABLED": ("app", "redoc_enabled"),
    "APP_OPENAPI_ENABLED": ("app", "openapi_enabled"),
    "APP_DOCS_PATH": ("app", "docs_path"),
    "APP_REDOC_PATH": ("app", "redoc_path"),
    "APP_OPENAPI_PATH": ("app", "openapi_path"),
    "LOG_LEVEL": ("log", "level"),
    "LOG_FORMAT": ("log", "format"),
    "LOG_BASE_DIR": ("log", "base_dir"),
    "LOG_FILE_ENABLED": ("log", "file_enabled"),
    "LOG_CONSOLE_ENABLED": ("log", "console_enabled"),
    "OTEL_TRACING_ENABLED": ("otel", "tracing_enabled"),
    "OTEL_OPERATION_SPANS_ENABLED": ("otel", "operation_spans_enabled"),
    "OTEL_METRICS_ENABLED": ("otel", "metrics_enabled"),
    "OTEL_LOGS_ENABLED": ("otel", "logs_enabled"),
    "OTEL_AUTO_CONFIGURE": ("otel", "auto_configure"),
    "OTEL_SERVICE_NAME": ("otel", "service_name"),
    "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT": ("otel", "exporter_otlp_traces_endpoint"),
    "OTEL_EXPORTER_OTLP_TIMEOUT_SECONDS": ("otel", "exporter_otlp_timeout_seconds"),
    "JWT_ALGORITHM": ("auth.jwt", "algorithm"),
    "ACCESS_TOKEN_EXPIRE_SECONDS": ("auth.access_token", "expire_seconds"),
    "BACKEND_CORS_ORIGINS": ("cors", "origins"),
    "DB_TYPE": ("db", "type"),
    "DB_HOST": ("db", "host"),
    "DB_PORT": ("db", "port"),
    "DB_USERNAME": ("db", "username"),
    "DB_DATABASE": ("db", "database"),
    "DB_READ_HOST": ("db.read_replica", "host"),
    "DB_READ_PORT": ("db.read_replica", "port"),
    "DB_READ_USERNAME": ("db.read_replica", "username"),
    "DB_READ_DATABASE": ("db.read_replica", "database"),
    "REDIS_HOST": ("redis", "host"),
    "REDIS_PORT": ("redis", "port"),
    "REDIS_DB": ("redis", "db"),
    "REDIS_CONNECT_TIMEOUT": ("redis", "connect_timeout_seconds"),
    "REDIS_SOCKET_TIMEOUT": ("redis", "socket_timeout_seconds"),
    "ENDPOINT_GUARD_ENABLED": ("endpoint_guard", "enabled"),
    "ENDPOINT_GUARD_SOURCE": ("endpoint_guard", "source"),
    "ENDPOINT_GUARD_RULES": ("endpoint_guard", "rules"),
    "ENDPOINT_GUARD_REDIS_KEY": ("endpoint_guard", "redis_key"),
    "ENDPOINT_GUARD_CACHE_TTL_SECONDS": ("endpoint_guard", "cache_ttl_seconds"),
    "ENDPOINT_GUARD_FAIL_OPEN": ("endpoint_guard", "fail_open"),
}


def _field_annotation(path: str):
    model = Settings
    annotation = None
    for part in path.split("."):
        field = model.model_fields.get(part)
        if field is None:
            return None
        annotation = field.annotation
        if isinstance(annotation, type) and hasattr(annotation, "model_fields"):
            model = annotation
    return annotation


def _write_app_config(path: Path, values: Mapping[str, object]) -> None:
    root_lines: list[str] = []
    sections: dict[str, list[str]] = {}
    for key, value in values.items():
        path_parts = _FIELD_PATHS.get(key)
        if path_parts is None:
            section, leaf = None, key
            annotation = None
        else:
            section, leaf = path_parts
            annotation = _field_annotation(".".join(path_parts))
        if isinstance(value, str):
            if annotation is bool:
                normalized = value.lower()
                if normalized not in {"true", "false"}:
                    raise ValueError(f"{key}: expected true/false, got {value!r}")
                value = normalized == "true"
            elif annotation is int:
                value = int(value)
            elif get_origin(annotation) is list:
                value = json.loads(value)
        rendered = f"{leaf} = {_toml_literal(value)}"
        if section:
            sections.setdefault(section, []).append(rendered)
        else:
            root_lines.append(rendered)
    lines = list(root_lines)
    for section, section_lines in sections.items():
        lines.append(f"[{section}]")
        lines.extend(section_lines)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _base_env_values() -> dict[str, str]:
    return {
        "DEBUG": "true",
        "APP_NAME": "sample",
        "APP_ENVIRONMENT": "test",
        "APP_TITLE": "test-agent-backend",
        "APP_VERSION": "0.2.0",
        "APP_DOCS_ENABLED": "true",
        "APP_REDOC_ENABLED": "true",
        "APP_OPENAPI_ENABLED": "true",
        "APP_DOCS_PATH": "/docs",
        "APP_REDOC_PATH": "/redoc",
        "APP_OPENAPI_PATH": "/openapi.json",
        "LOG_FORMAT": "text",
        "LOG_FILE_ENABLED": "false",
        "LOG_CONSOLE_ENABLED": "true",
        "OTEL_TRACING_ENABLED": "false",
        "OTEL_OPERATION_SPANS_ENABLED": "true",
        "OTEL_METRICS_ENABLED": "false",
        "OTEL_LOGS_ENABLED": "false",
        "OTEL_AUTO_CONFIGURE": "false",
        "OTEL_SERVICE_NAME": "agent-backend-test",
        "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT": "http://collector:4318/v1/traces",
        "OTEL_EXPORTER_OTLP_TIMEOUT_SECONDS": "7",
        "JWT_ALGORITHM": "HS256",
        "ACCESS_TOKEN_EXPIRE_SECONDS": "1800",
        "BACKEND_CORS_ORIGINS": '["*"]',
        "DB_TYPE": "postgresql",
        "DB_HOST": "dotenv-db",
        "DB_PORT": "5432",
        "DB_USERNAME": "postgres",
        "DB_DATABASE": "app_test",
        "REDIS_HOST": "dotenv-redis",
        "REDIS_PORT": "6379",
        "REDIS_DB": "0",
        "REDIS_CONNECT_TIMEOUT": "2",
        "REDIS_SOCKET_TIMEOUT": "3",
        "ENDPOINT_GUARD_ENABLED": "true",
        "ENDPOINT_GUARD_SOURCE": "settings",
        "ENDPOINT_GUARD_RULES": "[]",
        "ENDPOINT_GUARD_REDIS_KEY": "endpoint_guard:rules",
        "ENDPOINT_GUARD_CACHE_TTL_SECONDS": "10",
        "ENDPOINT_GUARD_FAIL_OPEN": "true",
    }


def _secret_values() -> dict[str, str]:
    return {
        "AES_SECRET": "test-aes-secret",
        "JWT_SECRET": "test-jwt-secret",
        "DB_PASSWORD": "dotenv-db-password",
        "REDIS_PASSWORD": "dotenv-redis-password",
    }


def _new_settings(app_config_path: Path, secrets_path: Path) -> Settings:
    # 这些用例断言精确的模型诊断。运行入口另测脱敏后的 ConfigurationError。
    from libs.config_loader.fixed import _parse_secrets

    values = tomllib.loads(app_config_path.read_text())
    values["secrets"] = _parse_secrets(secrets_path.read_text())
    Settings(**values)
    root = secrets_path.parent
    (root / "configs").mkdir(exist_ok=True)
    (root / "configs/app.toml").write_bytes(app_config_path.read_bytes())
    return config_module.load_config(root, Settings)


def test_fixed_templates_and_source_isolation(
    tmp_path: Path,
    check_template: Callable[[Path, type[config_module.Settings]], None],
) -> None:
    root = tmp_path / "target"
    write_template(root, Path(__file__).resolve().parents[2])
    check_template(root, config_module.Settings)


def test_resource_limits_from_toml_and_legacy_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_template(tmp_path, Path(__file__).resolve().parents[2])
    path = tmp_path / "configs/app.toml"
    template = path.read_text()
    monkeypatch.setenv("REDIS_MAX_CONNECTIONS", "99")
    monkeypatch.setenv("SLOW_SQL_THRESHOLD", "9")
    path.write_text(
        template.replace("max_connections = 20", "max_connections = 7").replace(
            "slow_query_threshold_seconds = 0.5", "slow_query_threshold_seconds = 0.125"
        )
    )
    configured = config_module.load_config(tmp_path, Settings)
    assert configured.redis.max_connections == 7
    assert configured.db.slow_query_threshold_seconds == 0.125

    path.write_text(
        template.replace("max_connections = 20\n", "").replace(
            "slow_query_threshold_seconds = 0.5\n", ""
        )
    )
    legacy = config_module.load_config(tmp_path, Settings)
    assert legacy.redis.max_connections == 20
    assert legacy.db.slow_query_threshold_seconds == 0.5


@pytest.mark.parametrize("value", [True, "3", 0, -1, 1.5, None])
def test_redis_pool_limit_requires_a_positive_integer(value: object) -> None:
    with pytest.raises(ValidationError, match="max_connections"):
        config_module.BusinessRedisSettings.model_validate(
            {
                "host": "localhost",
                "port": 6379,
                "db": 0,
                "connect_timeout_seconds": 2,
                "socket_timeout_seconds": 3,
                "max_connections": value,
            }
        )


@pytest.mark.parametrize("value", [True, "0.5", -1, float("nan"), float("inf"), None])
def test_slow_query_threshold_requires_finite_nonnegative_seconds(
    value: object,
) -> None:
    with pytest.raises(ValidationError, match="slow_query_threshold_seconds"):
        DatabaseSettings.model_validate(
            {
                "type": "sqlite",
                "database": ":memory:",
                "slow_query_threshold_seconds": value,
            }
        )


def test_shell_environment_cannot_override_explicit_files(
    monkeypatch, tmp_path: Path
) -> None:
    env_path = tmp_path / "app.toml"
    secrets_path = tmp_path / ".secrets"
    _write_app_config(env_path, _base_env_values())
    _write_env_file(secrets_path, _secret_values())

    monkeypatch.setenv("DEBUG", "release")
    monkeypatch.setenv("DB_HOST", "shell-db")
    monkeypatch.setenv("REDIS_PASSWORD", "shell-redis-password")
    monkeypatch.setenv("APP_TITLE", "shell-title")
    monkeypatch.setenv("APP_DOCS_ENABLED", "false")

    settings = _new_settings(env_path, secrets_path)

    assert settings.debug is True
    assert settings.app.title == "test-agent-backend"
    assert settings.app.docs_enabled is True
    assert settings.db.host == "dotenv-db"
    assert settings.secrets.redis_password.get_secret_value() == "dotenv-redis-password"


def test_shell_environment_is_not_a_fallback_for_missing_config(
    monkeypatch, tmp_path: Path
) -> None:
    env_path = tmp_path / "app.toml"
    secrets_path = tmp_path / ".secrets"
    env_values = _base_env_values()
    env_values.pop("REDIS_HOST")
    _write_app_config(env_path, env_values)
    _write_env_file(secrets_path, _secret_values())

    monkeypatch.setenv("REDIS_HOST", "shell-redis")

    with pytest.raises(ValidationError, match=r"redis\.host"):
        _new_settings(env_path, secrets_path)


def test_unknown_configuration_key_is_rejected(tmp_path: Path) -> None:
    env_path = tmp_path / "app.toml"
    secrets_path = tmp_path / ".secrets"
    _write_app_config(env_path, {**_base_env_values(), "DB_HSOT": "typo"})
    _write_env_file(secrets_path, _secret_values())

    with pytest.raises(ValidationError, match="DB_HSOT"):
        _new_settings(env_path, secrets_path)


@pytest.mark.parametrize(
    ("section", "key"),
    [
        ("", "unrecognized_setting"),
        ("db", "DB_PASSWORD"),
        ("db", "db_password"),
        ("db", "password"),
        ("db", "type"),
    ],
)
def test_load_config_validation_errors_hide_values(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    section: str,
    key: str,
) -> None:
    configs_dir = tmp_path / "configs"
    configs_dir.mkdir()
    _write_env_file(tmp_path / ".secrets", _secret_values())

    sensitive_value = "synthetic-config-secret-7821"
    env_values = _base_env_values()
    if (section, key) == ("db", "type"):
        env_values["DB_TYPE"] = sensitive_value
    config_path = configs_dir / "app.toml"
    _write_app_config(config_path, env_values)
    if key != "type":
        config_text = config_path.read_text(encoding="utf-8")
        misplaced_field = f"{key} = {json.dumps(sensitive_value)}\n"
        if section:
            table_header = f"[{section}]\n"
            config_text = config_text.replace(
                table_header,
                table_header + misplaced_field,
                1,
            )
        else:
            config_text = misplaced_field + config_text
        config_path.write_text(config_text, encoding="utf-8")

    with pytest.raises(ValidationError) as exc_info:
        _new_settings(config_path, tmp_path / ".secrets")

    expected_location = (*section.split("."), key) if section else (key,)
    assert expected_location in {error["loc"] for error in exc_info.value.errors()}
    assert sensitive_value not in str(exc_info.value)
    with pytest.raises(ConfigurationError) as safe:
        config_module.load_config(tmp_path, Settings)
    assert sensitive_value not in str(safe.value)
    assert safe.value.__context__ is None


@pytest.mark.parametrize("model_type", [DatabaseSettings, SecretsSettings])
def test_group_validation_errors_hide_values(model_type: type[BaseModel]) -> None:
    sensitive_value = "synthetic-config-secret-7821"

    with pytest.raises(ValidationError) as exc_info:
        model_type.model_validate({"password": sensitive_value})

    assert "password" in str(exc_info.value)
    assert sensitive_value not in str(exc_info.value)


@pytest.mark.parametrize("timeout", [0, -1, 2_147_483_648, True, False, "5000", 1.0])
def test_sqlite_settings_reject_invalid_busy_timeout(timeout: object) -> None:
    with pytest.raises(ValidationError):
        config_module.SQLiteSettings.model_validate({"busy_timeout_ms": timeout})


def test_sqlite_settings_reject_unknown_options() -> None:
    with pytest.raises(ValidationError, match="extra_forbidden"):
        config_module.SQLiteSettings.model_validate({"unknown_option": True})


@pytest.fixture
def app_values() -> dict[str, object]:
    return {
        "name": "sample",
        "environment": "test",
        "title": "test-agent-backend",
        "version": "0.2.0",
        "docs_enabled": True,
        "redoc_enabled": True,
        "openapi_enabled": True,
        "docs_path": "/docs",
        "redoc_path": "/redoc",
        "openapi_path": "/openapi.json",
    }


def test_app_metadata_and_custom_documentation_paths_are_loaded(tmp_path: Path) -> None:
    env_path = tmp_path / "app.toml"
    secrets_path = tmp_path / ".secrets"
    _write_app_config(
        env_path,
        {
            **_base_env_values(),
            "DEBUG": "false",
            "APP_DOCS_PATH": "/reference/swagger",
            "APP_REDOC_PATH": "/reference/redoc",
            "APP_OPENAPI_PATH": "/reference/schema.json",
        },
    )
    _write_env_file(secrets_path, _secret_values())

    settings = _new_settings(env_path, secrets_path)

    assert settings.debug is False
    assert settings.app.title == "test-agent-backend"
    assert settings.app.version == "0.2.0"
    assert settings.app.docs_enabled is True
    assert settings.app.redoc_enabled is True
    assert settings.app.openapi_enabled is True
    assert settings.app.docs_path == "/reference/swagger"
    assert settings.app.redoc_path == "/reference/redoc"
    assert settings.app.openapi_path == "/reference/schema.json"


@pytest.mark.parametrize("field", list(AppSettings.model_fields))
def test_app_configuration_requires_every_field(
    app_values: dict[str, object],
    field: str,
) -> None:
    app_values.pop(field)
    with pytest.raises(ValidationError, match=field):
        AppSettings.model_validate(app_values)


@pytest.mark.parametrize("field", ["title", "version"])
@pytest.mark.parametrize("value", ["", " \t"])
def test_app_metadata_rejects_blank_values(
    app_values: dict[str, object],
    field: str,
    value: str,
) -> None:
    app_values[field] = value
    with pytest.raises(ValidationError, match=field):
        AppSettings.model_validate(app_values)


@pytest.mark.parametrize("field", ["docs_path", "redoc_path", "openapi_path"])
@pytest.mark.parametrize(
    "path",
    [
        "",
        "docs",
        "https://example.test/docs",
        "//example.test/docs",
        "/docs?view=all",
        "/docs#section",
        "/docs/{name}",
        "/docs with spaces",
        "/docs\n",
        "/docs\\schema",
        "/docs//schema",
        "/docs/../schema",
        "/docs/./schema",
        "/docs%2Fschema",
    ],
)
def test_documentation_paths_must_be_literal_absolute_paths(
    app_values: dict[str, object],
    field: str,
    path: str,
) -> None:
    app_values[field] = path
    with pytest.raises(ValidationError, match=field):
        AppSettings.model_validate(app_values)


@pytest.mark.parametrize(
    "docs_enabled,redoc_enabled",
    [(True, False), (False, True), (True, True)],
)
def test_documentation_pages_require_openapi(
    app_values: dict[str, object],
    docs_enabled: bool,
    redoc_enabled: bool,
) -> None:
    app_values.update(
        docs_enabled=docs_enabled,
        redoc_enabled=redoc_enabled,
        openapi_enabled=False,
    )
    with pytest.raises(ValidationError, match="require openapi_enabled"):
        AppSettings.model_validate(app_values)


@pytest.mark.parametrize(
    "field,path",
    [
        ("redoc_path", "/docs"),
        ("redoc_path", "/docs/"),
        ("openapi_path", "/redoc"),
        ("openapi_path", "/docs"),
        ("openapi_path", "/docs/oauth2-redirect"),
        ("redoc_path", "/docs/oauth2-redirect/"),
    ],
)
def test_enabled_documentation_paths_must_not_conflict(
    app_values: dict[str, object],
    field: str,
    path: str,
) -> None:
    app_values[field] = path
    with pytest.raises(ValidationError, match="conflicts with"):
        AppSettings.model_validate(app_values)


def test_disabled_documentation_paths_may_overlap(
    app_values: dict[str, object],
) -> None:
    app_values.update(
        docs_enabled=False,
        redoc_enabled=False,
        openapi_enabled=False,
        docs_path="/reference",
        redoc_path="/reference",
        openapi_path="/reference",
    )
    settings = AppSettings.model_validate(app_values)
    assert settings.openapi_enabled is False


@pytest.mark.parametrize(
    "docs_enabled,redoc_enabled,openapi_enabled,expected_urls",
    [
        (
            True,
            True,
            True,
            ("/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"),
        ),
        (True, False, True, ("/docs", None, "/openapi.json", "/docs/oauth2-redirect")),
        (False, True, True, (None, "/redoc", "/openapi.json", None)),
        (False, False, True, (None, None, "/openapi.json", None)),
        (False, False, False, (None, None, None, None)),
    ],
)
def test_app_settings_resolve_documentation_urls(
    app_values: dict[str, object],
    docs_enabled: bool,
    redoc_enabled: bool,
    openapi_enabled: bool,
    expected_urls: tuple[str | None, str | None, str | None, str | None],
) -> None:
    app_values.update(
        docs_enabled=docs_enabled,
        redoc_enabled=redoc_enabled,
        openapi_enabled=openapi_enabled,
    )
    settings = AppSettings.model_validate(app_values)
    assert (
        settings.docs_url,
        settings.redoc_url,
        settings.openapi_url,
        settings.swagger_ui_oauth2_redirect_url,
    ) == expected_urls
    assert set(settings.model_dump()) == set(app_values)


def test_app_configuration_rejects_unknown_fields(
    app_values: dict[str, object],
) -> None:
    app_values["docs_url"] = "/reference"
    with pytest.raises(ValidationError, match="docs_url"):
        AppSettings.model_validate(app_values)


def test_settings_defaults_are_limited_to_conditional_fields() -> None:
    assert not LogSettings.model_fields["base_dir"].is_required()
    assert not OtelSettings.model_fields["exporter_otlp_traces_endpoint"].is_required()
    assert not DatabaseSettings.model_fields["read_replica"].is_required()
    assert not DatabaseReadReplicaSettings.model_fields["port"].is_required()
    assert not DatabaseReadReplicaSettings.model_fields["username"].is_required()
    assert not DatabaseReadReplicaSettings.model_fields["database"].is_required()


def test_otlp_exporter_config_values_are_loaded(tmp_path: Path) -> None:
    env_path = tmp_path / "app.toml"
    secrets_path = tmp_path / ".secrets"
    _write_app_config(env_path, _base_env_values())
    _write_env_file(secrets_path, _secret_values())

    settings = _new_settings(env_path, secrets_path)

    assert (
        str(settings.otel.exporter_otlp_traces_endpoint)
        == "http://collector:4318/v1/traces"
    )
    assert settings.otel.exporter_otlp_timeout_seconds == 7


def test_telemetry_switches_are_loaded_independently_from_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    env_path = tmp_path / "app.toml"
    secrets_path = tmp_path / ".secrets"
    env_values = _base_env_values()
    env_values.update(
        {
            "OTEL_OPERATION_SPANS_ENABLED": "false",
            "OTEL_METRICS_ENABLED": "true",
            "OTEL_LOGS_ENABLED": "true",
        }
    )
    for name in (
        "OTEL_TRACING_ENABLED",
        "OTEL_OPERATION_SPANS_ENABLED",
        "OTEL_AUTO_CONFIGURE",
    ):
        monkeypatch.setenv(name, "true")
    monkeypatch.setenv("OTEL_METRICS_ENABLED", "false")
    monkeypatch.setenv("OTEL_LOGS_ENABLED", "false")
    _write_app_config(env_path, env_values)
    _write_env_file(secrets_path, _secret_values())

    settings = _new_settings(env_path, secrets_path)

    assert settings.otel.tracing_enabled is False
    assert settings.otel.operation_spans_enabled is False
    assert settings.otel.metrics_enabled is True
    assert settings.otel.logs_enabled is True
    assert settings.otel.auto_configure is False


def test_automatic_exporter_setup_is_rejected_in_settings_managed_mode(
    tmp_path: Path,
) -> None:
    env_path = tmp_path / "app.toml"
    secrets_path = tmp_path / ".secrets"
    env_values = _base_env_values()
    env_values["OTEL_AUTO_CONFIGURE"] = "true"
    _write_app_config(env_path, env_values)
    _write_env_file(secrets_path, _secret_values())

    with pytest.raises(ValidationError, match="OTEL_AUTO_CONFIGURE must be false"):
        _new_settings(env_path, secrets_path)


@pytest.mark.parametrize(
    "name",
    [
        "OTEL_OPERATION_SPANS_ENABLED",
        "OTEL_METRICS_ENABLED",
        "OTEL_LOGS_ENABLED",
        "OTEL_AUTO_CONFIGURE",
    ],
)
def test_telemetry_switches_require_an_explicit_file_value(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
) -> None:
    env_path = tmp_path / "app.toml"
    secrets_path = tmp_path / ".secrets"
    env_values = _base_env_values()
    env_values.pop(name)
    monkeypatch.setenv(name, "false")
    _write_app_config(env_path, env_values)
    _write_env_file(secrets_path, _secret_values())

    with pytest.raises(ValidationError, match=name.removeprefix("OTEL_").lower()):
        _new_settings(env_path, secrets_path)


def test_log_output_config_values_are_loaded(tmp_path: Path) -> None:
    env_path = tmp_path / "app.toml"
    secrets_path = tmp_path / ".secrets"
    env_values = _base_env_values()
    env_values.update(
        {
            "LOG_BASE_DIR": "/var/log/agent-backend",
            "LOG_FILE_ENABLED": "false",
            "LOG_CONSOLE_ENABLED": "true",
        }
    )
    _write_app_config(env_path, env_values)
    _write_env_file(secrets_path, _secret_values())

    settings = _new_settings(env_path, secrets_path)

    assert settings.log.base_dir == Path("/var/log/agent-backend")
    assert settings.log.level == "INFO"
    assert settings.log.file_enabled is False
    assert settings.log.console_enabled is True
    assert settings.log.sql_statements_enabled is False


@pytest.mark.parametrize(
    "level", ["TRACE", "DEBUG", "INFO", "SUCCESS", "WARNING", "ERROR", "CRITICAL"]
)
def test_configured_log_levels(tmp_path: Path, level: str) -> None:
    values = _base_env_values()
    values["LOG_LEVEL"] = level
    config = tmp_path / "app.toml"
    secrets = tmp_path / ".secrets"
    _write_app_config(config, values)
    _write_env_file(secrets, _secret_values())
    assert _new_settings(config, secrets).log.level == level


def test_invalid_log_level_is_rejected() -> None:
    with pytest.raises(ValidationError, match="level"):
        LogSettings.model_validate(
            {
                "level": "VERBOSE",
                "format": "json",
                "console_enabled": True,
                "file_enabled": False,
            }
        )


def test_database_settings_reject_removed_echo_field() -> None:
    with pytest.raises(ValidationError, match=r"echo\s+Extra inputs are not permitted"):
        DatabaseSettings.model_validate(
            {"type": "sqlite", "database": ":memory:", "echo": False}
        )


def test_relative_log_base_dir_is_resolved_from_project_root(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    env_path = tmp_path / "app.toml"
    secrets_path = tmp_path / ".secrets"
    env_values = _base_env_values()
    env_values.update(
        {
            "LOG_BASE_DIR": "logs",
            "LOG_FILE_ENABLED": "true",
        }
    )
    _write_app_config(env_path, env_values)
    _write_env_file(secrets_path, _secret_values())

    settings = _new_settings(env_path, secrets_path)

    assert settings.log.base_dir == tmp_path / "logs"


@pytest.mark.parametrize("field", ["console_enabled", "file_enabled"])
def test_log_output_targets_must_be_explicit(tmp_path: Path, field: str) -> None:
    env_path = tmp_path / "app.toml"
    secrets_path = tmp_path / ".secrets"
    env_values = _base_env_values()
    env_values.pop(f"LOG_{field.upper()}")
    _write_app_config(env_path, env_values)
    _write_env_file(secrets_path, _secret_values())

    with pytest.raises(ValidationError, match=rf"log\.{field}"):
        _new_settings(env_path, secrets_path)


def test_file_logging_requires_base_log_dir(tmp_path: Path) -> None:
    env_path = tmp_path / "app.toml"
    secrets_path = tmp_path / ".secrets"
    env_values = _base_env_values()
    env_values["LOG_FILE_ENABLED"] = "true"
    _write_app_config(env_path, env_values)
    _write_env_file(secrets_path, _secret_values())

    with pytest.raises(
        ValidationError,
        match=r"log\.base_dir is required when log\.file_enabled=true",
    ):
        _new_settings(env_path, secrets_path)


def test_log_output_requires_at_least_one_target(tmp_path: Path) -> None:
    env_path = tmp_path / "app.toml"
    secrets_path = tmp_path / ".secrets"
    env_values = _base_env_values()
    env_values.update(
        {
            "LOG_FILE_ENABLED": "false",
            "LOG_CONSOLE_ENABLED": "false",
        }
    )
    _write_app_config(env_path, env_values)
    _write_env_file(secrets_path, _secret_values())

    with pytest.raises(
        ValidationError,
        match=r"log\.file_enabled and log\.console_enabled cannot both be false",
    ):
        _new_settings(env_path, secrets_path)


def test_tracing_requires_otlp_traces_endpoint(tmp_path: Path) -> None:
    env_path = tmp_path / "app.toml"
    secrets_path = tmp_path / ".secrets"
    env_values = _base_env_values()
    env_values["OTEL_TRACING_ENABLED"] = "true"
    env_values.pop("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")
    _write_app_config(env_path, env_values)
    _write_env_file(secrets_path, _secret_values())

    with pytest.raises(
        ValidationError,
        match="OTEL_EXPORTER_OTLP_TRACES_ENDPOINT is required",
    ):
        _new_settings(env_path, secrets_path)


def test_postgresql_database_urls_preserve_raw_connection_fields(
    tmp_path: Path,
) -> None:
    from sqlalchemy.dialects.postgresql.asyncpg import PGDialect_asyncpg

    env_path = tmp_path / "app.toml"
    secrets_path = tmp_path / ".secrets"
    values = _base_env_values()
    values.update(
        {
            "DB_TYPE": "postgresql",
            "DB_HOST": "primary-db.example",
            "DB_PORT": "5432",
            "DB_USERNAME": "primary@example.com",
            "DB_DATABASE": "primary?raw#数据库",
            "DB_READ_HOST": "replica-db.example",
            "DB_READ_PORT": "5433",
            "DB_READ_USERNAME": "reader@example.com",
            "DB_READ_DATABASE": "replica?raw#数据库",
        }
    )
    secrets = _secret_values()
    secrets.update(
        {
            "DB_PASSWORD": json.dumps("primary@pass:/?[]% #中文", ensure_ascii=False),
            "DB_READ_PASSWORD": json.dumps(
                "reader@pass:/?[]% #中文", ensure_ascii=False
            ),
        }
    )
    _write_app_config(env_path, values)
    _write_env_file(secrets_path, secrets)
    settings = _new_settings(env_path, secrets_path)

    for url, host, port, username, password, database in (
        (
            settings.sqlalchemy_database_uri,
            "primary-db.example",
            5432,
            "primary@example.com",
            "primary@pass:/?[]% #中文",
            "primary?raw#数据库",
        ),
        (
            settings.sqlalchemy_read_database_uri,
            "replica-db.example",
            5433,
            "reader@example.com",
            "reader@pass:/?[]% #中文",
            "replica?raw#数据库",
        ),
    ):
        assert isinstance(url, URL)
        assert url.drivername == "postgresql+asyncpg"
        assert not url.query
        args, kwargs = PGDialect_asyncpg().create_connect_args(url)
        assert not args
        assert kwargs["host"] == host
        assert kwargs["port"] == port
        assert kwargs["user"] == username
        assert kwargs["password"] == password
        assert kwargs["database"] == database


def test_postgresql_read_url_inherits_main_fields(tmp_path: Path) -> None:
    env_path = tmp_path / "app.toml"
    secrets_path = tmp_path / ".secrets"
    values = _base_env_values()
    values.update({"DB_READ_HOST": "replica.example"})
    _write_app_config(env_path, values)
    _write_env_file(secrets_path, _secret_values())
    settings = _new_settings(env_path, secrets_path)
    primary = settings.sqlalchemy_database_uri
    replica = settings.sqlalchemy_read_database_uri
    assert isinstance(primary, URL)
    assert isinstance(replica, URL)
    assert replica.host == "replica.example"
    assert replica.port == primary.port
    assert replica.username == primary.username
    assert replica.password == primary.password
    assert replica.database == primary.database


def test_redis_url_escapes_password_and_supports_ipv6(tmp_path: Path) -> None:
    env_path = tmp_path / "app.toml"
    secrets_path = tmp_path / ".secrets"
    env_values = _base_env_values()
    env_values.update(
        {
            "REDIS_HOST": "2001:db8::1",
            "REDIS_PORT": "6380",
            "REDIS_DB": "4",
        }
    )
    secret_values = _secret_values()
    secret_values["REDIS_PASSWORD"] = "redis@pass:/?#[]%"
    _write_app_config(env_path, env_values)
    _write_env_file(secrets_path, secret_values)

    settings = _new_settings(env_path, secrets_path)

    assert settings.redis_url == (
        "redis://:redis%40pass%3A%2F%3F%23%5B%5D%25@[2001:db8::1]:6380/4"
    )
    pool = ConnectionPool.from_url(settings.redis_url)
    assert pool.connection_kwargs["host"] == "2001:db8::1"
    assert pool.connection_kwargs["port"] == 6380
    assert pool.connection_kwargs["password"] == "redis@pass:/?#[]%"
    assert pool.connection_kwargs["db"] == 4


@pytest.mark.parametrize("db_type", ["mysql", "mariadb", "oracle", "mssql"])
def test_unsupported_database_type_is_rejected(tmp_path: Path, db_type: str) -> None:
    env_path = tmp_path / "app.toml"
    secrets_path = tmp_path / ".secrets"
    env_values = _base_env_values()
    env_values.update(
        {
            "DB_TYPE": db_type,
            "CELERY_IDEMPOTENCY_ENABLED": "false",
        }
    )
    _write_app_config(env_path, env_values)
    _write_env_file(secrets_path, _secret_values())

    with pytest.raises(ValidationError, match="DB_TYPE must be one of"):
        _new_settings(env_path, secrets_path)


@pytest.mark.parametrize("database", [":memory:", "local.sqlite3", "absolute"])
def test_sqlite_configuration_uses_database_path_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    database: str,
) -> None:
    if database == "absolute":
        database = str(tmp_path / "nested.sqlite3")
    env_path = tmp_path / "app.toml"
    secrets_path = tmp_path / ".secrets"
    values = _base_env_values()
    values.update(
        {
            "DB_TYPE": "sqlite",
            "DB_DATABASE": database,
        }
    )
    _write_app_config(env_path, values)
    _write_env_file(secrets_path, _secret_values())
    settings = _new_settings(env_path, secrets_path)
    url = make_url(settings.sqlalchemy_database_uri)
    expected = (
        database if database == ":memory:" else str((tmp_path / database).resolve())
    )
    assert url.drivername == "sqlite+aiosqlite"
    assert url.database == expected
    assert url.username is None
    assert url.password is None
    assert url.host is None
    assert settings.sqlalchemy_read_database_uri is None


def test_sqlite_does_not_require_network_database_fields() -> None:
    database = config_module.DatabaseSettings(
        type="sqlite",
        database=":memory:",
    )
    assert database.host is None
    assert database.port is None
    assert database.username is None


def test_sqlite_rejects_read_replica() -> None:
    with pytest.raises(
        ValidationError, match="SQLite does not support db.read_replica"
    ):
        config_module.DatabaseSettings(
            type="sqlite",
            database=":memory:",
            read_replica={"host": "replica.example"},
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("relative", [False, True], ids=["absolute", "relative"])
@pytest.mark.parametrize(
    "filename",
    [
        "local?tenant=demo.sqlite3",
        "local#fragment.sqlite3",
        "local%3F&+= space.sqlite3",
        "缓存 ?timeout=0&mode=ro#片段.sqlite3",
    ],
)
async def test_sqlite_special_character_path_creates_and_reopens_exact_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    relative: bool,
    filename: str,
) -> None:
    if sys.platform == "win32" and "?" in filename:
        pytest.skip("Windows 文件名不允许问号")
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    expected = data_dir / filename
    env_path = tmp_path / "app.toml"
    secrets_path = tmp_path / ".secrets"
    values = _base_env_values()
    values.update(
        {
            "DB_TYPE": "sqlite",
            "DB_DATABASE": (
                str(expected.relative_to(tmp_path)) if relative else str(expected)
            ),
        }
    )
    _write_app_config(env_path, values)
    _write_env_file(secrets_path, _secret_values())
    settings = _new_settings(env_path, secrets_path)
    connection_info = settings.sqlalchemy_database_uri

    engine = new_async_engine(database_uri=connection_info, echo=False)
    try:
        async with engine.begin() as connection:
            await connection.execute(
                text("CREATE TABLE path_probe (value TEXT NOT NULL)"),
            )
            await connection.execute(
                text("INSERT INTO path_probe (value) VALUES (:value)"),
                {"value": "expected-database"},
            )
            database_list = await connection.execute(text("PRAGMA database_list"))
            actual = next(
                row["file"] for row in database_list.mappings() if row["name"] == "main"
            )
            assert Path(actual) == expected.resolve()
    finally:
        await engine.dispose()

    assert expected.is_file()
    assert {path.name for path in data_dir.iterdir()} == {filename}
    url = make_url(connection_info)
    assert url.database == str(expected.resolve())
    assert not url.query

    reopened = new_async_engine(
        database_uri=settings.sqlalchemy_database_uri,
        echo=False,
    )
    try:
        async with reopened.connect() as connection:
            assert (
                await connection.scalar(text("SELECT value FROM path_probe"))
                == "expected-database"
            )
    finally:
        await reopened.dispose()


def test_credentials_decrypted_and_invalid_ciphertext_hidden(tmp_path: Path) -> None:
    from libs.crypter.aes import aes_encrypt, aes_generate_key

    write_template(tmp_path, Path(__file__).resolve().parents[2])
    key = aes_generate_key()
    cipher = aes_encrypt("synthetic-private-marker", key)
    path = tmp_path / ".secrets"
    path.write_text(
        f"AES_SECRET={key}\nJWT_SECRET=valid\nDB_PASSWORD=ENC({cipher})\nREDIS_PASSWORD=\n"
    )
    config = config_module.load_config(tmp_path, config_module.Settings)
    assert config.secrets.db_password.get_secret_value() == "synthetic-private-marker"
    assert "synthetic-private-marker" not in repr(config)
    path.write_text(path.read_text().replace(cipher, "invalid-synthetic-marker"))
    with pytest.raises(ConfigurationError) as exc:
        config_module.load_config(tmp_path, config_module.Settings)
    assert key not in str(exc.value)
    assert "invalid-synthetic-marker" not in str(exc.value)
    assert exc.value.__context__ is None


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("host", '""'),
        ("username", '" "'),
        ("port", "0"),
        ("port", "65536"),
        ("password", ""),
    ],
)
@pytest.mark.parametrize("replica", [False, True])
def test_no_driver_environment_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    key: str,
    value: str,
    replica: bool,
) -> None:
    from sqlalchemy.dialects.postgresql.asyncpg import PGDialect_asyncpg

    write_template(tmp_path, Path(__file__).resolve().parents[2])
    for name in ("PGHOST", "PGUSER", "PGPASSWORD", "PGDATABASE", "PGPORT"):
        monkeypatch.setenv(name, "untrusted-marker")
    path = tmp_path / "configs/app.toml"
    data = path.read_text()
    if replica:
        data += (
            '\n[db.read_replica]\nhost = "reader"\nport = 5432\nusername = "reader"\n'
        )
        path.write_text(data)
    config = config_module.load_config(tmp_path, config_module.Settings)
    target = (
        config.sqlalchemy_read_database_uri
        if replica
        else config.sqlalchemy_database_uri
    )
    assert target is not None
    _, params = PGDialect_asyncpg().create_connect_args(target)
    assert params["user"] == ("reader" if replica else "postgres")
    assert params["host"] == ("reader" if replica else "127.0.0.1")
    assert params["port"] == 5432 and params["database"] == "fastapi_fullstack"
    assert params["password"] == "test-only"
    if key == "password":
        secrets = tmp_path / ".secrets"
        content = secrets.read_text()
        if replica:
            content += "\nDB_READ_PASSWORD=\n"
        else:
            content = content.replace("DB_PASSWORD=test-only", "DB_PASSWORD=")
        secrets.write_text(content)
    else:
        table = "[db.read_replica]" if replica else "[db]"
        prefix, fields = data.split(table, 1)
        old = next(line for line in fields.splitlines() if line.startswith(key + " = "))
        path.write_text(prefix + table + fields.replace(old, f"{key} = {value}", 1))
    with pytest.raises(ConfigurationError):
        config_module.load_config(tmp_path, config_module.Settings)


@pytest.mark.parametrize("option", ['method="GET"', 'match_type="private-marker"'])
def test_static_guard_fails_before_resource_creation(
    tmp_path: Path, option: str
) -> None:
    write_template(tmp_path, Path(__file__).resolve().parents[2])
    path = tmp_path / "configs/app.toml"
    rule = 'rules = [{id="test", path="/v1/test", ' + option + "}]"
    path.write_text(path.read_text().replace("rules = []", rule))
    with pytest.raises(ConfigurationError) as exc:
        config_module.load_config(tmp_path, config_module.Settings)
    assert "private-marker" not in str(exc.value)


@pytest.mark.parametrize("enabled", [True, False])
def test_service_name_must_be_nonblank_even_without_tracing(enabled: bool) -> None:
    with pytest.raises(ValidationError, match="service_name"):
        OtelSettings(
            tracing_enabled=enabled,
            operation_spans_enabled=True,
            metrics_enabled=False,
            logs_enabled=False,
            auto_configure=False,
            service_name="   ",
            exporter_otlp_traces_endpoint=AnyHttpUrl("http://collector:4318"),
            exporter_otlp_timeout_seconds=10,
        )


@pytest.mark.parametrize("host", ["cache:6379", "[::1]:6379", "[::1", "[]", "[cache]"])
def test_redis_host_does_not_accept_an_embedded_port(host: str) -> None:
    with pytest.raises(ValidationError):
        config_module.RedisSettings(host=host, port=6379, db=0)


@pytest.mark.parametrize("field", ["connect_timeout_seconds", "socket_timeout_seconds"])
@pytest.mark.parametrize("value", [None, 0, -1, True, "3"])
def test_business_redis_requires_positive_integer_timeouts(
    field: str, value: object
) -> None:
    values: dict[str, object] = {
        "host": "127.0.0.1",
        "port": 6379,
        "db": 0,
        "connect_timeout_seconds": 2,
        "socket_timeout_seconds": 3,
    }
    if value is None:
        values.pop(field)
    else:
        values[field] = value
    with pytest.raises(ValidationError, match=field):
        config_module.BusinessRedisSettings.model_validate(values)
