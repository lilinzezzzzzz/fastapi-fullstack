"""从指定应用根读取固定文件。每个运行进程只绑定一个应用实例。"""

import logging
from ipaddress import IPv6Address
from pathlib import Path
from typing import Literal
from urllib.parse import quote, urlunsplit

from pydantic import (
    AnyHttpUrl,
    BaseModel,
    ConfigDict,
    Field,
    PositiveInt,
    PrivateAttr,
    SecretStr,
    StrictInt,
    field_validator,
    model_validator,
)
from sqlalchemy.engine import URL

from app.schemas.endpoint_guard import EndpointGuardRule
from libs.config_loader.fixed import ConfigurationError, FileSettings, load_settings
from libs.crypter.aes import aes_decrypt
from libs.lazy_proxy import lazy_proxy
from libs.logger import LogFormat

# 支持的数据库类型
DBType = Literal["postgresql", "sqlite"]
EndpointGuardSource = Literal["settings", "redis", "settings+redis"]
# 数据库驱动映射
DB_DRIVER_MAP: dict[str, str] = {
    "sqlite": "sqlite+aiosqlite",
    "postgresql": "postgresql+asyncpg",
}


def _build_redis_url(*, host: str, port: int, password: str, db: int) -> str:
    """构造可供 redis-py 和 Celery 使用的 Redis URL。"""
    url_host = host if ":" not in host or host.startswith("[") else f"[{host}]"
    credentials = f":{quote(password, safe='')}@" if password else ""
    netloc = f"{credentials}{url_host}:{port}"
    return urlunsplit(("redis", netloc, f"/{db}", "", ""))


class _ConfigModel(BaseModel):
    """应用配置分组模型，拒绝未知字段。"""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class AppSettings(_ConfigModel):
    name: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$")
    environment: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$")

    @property
    def namespace(self) -> str:
        return f"{self.name}:{self.environment}"

    title: str = Field(min_length=1)
    version: str = Field(min_length=1)
    docs_enabled: bool
    redoc_enabled: bool
    openapi_enabled: bool
    docs_path: str
    redoc_path: str
    openapi_path: str

    @field_validator("title", "version")
    @classmethod
    def validate_metadata(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("application metadata must not be blank")
        return value

    @field_validator("docs_path", "redoc_path", "openapi_path")
    @classmethod
    def validate_documentation_path(cls, value: str) -> str:
        """文档入口必须是无需解码或参数替换的应用内绝对路径。"""
        if (
            not value.startswith("/")
            or "//" in value
            or any(char.isspace() or ord(char) < 32 for char in value)
            or any(char in value for char in "\\?#{}%")
            or any(part in {".", ".."} for part in value.split("/"))
        ):
            raise ValueError("documentation path must be a literal absolute URL path")
        return value

    @property
    def docs_url(self) -> str | None:
        return self.docs_path if self.docs_enabled else None

    @property
    def redoc_url(self) -> str | None:
        return self.redoc_path if self.redoc_enabled else None

    @property
    def openapi_url(self) -> str | None:
        return self.openapi_path if self.openapi_enabled else None

    @property
    def swagger_ui_oauth2_redirect_url(self) -> str | None:
        if not self.docs_enabled:
            return None
        return f"{self.docs_path.rstrip('/')}/oauth2-redirect"

    @model_validator(mode="after")
    def validate_documentation_routes(self) -> AppSettings:
        if (self.docs_enabled or self.redoc_enabled) and not self.openapi_enabled:
            raise ValueError("docs_enabled and redoc_enabled require openapi_enabled")

        seen: dict[str, str] = {}
        for name, path in {
            "openapi_path": self.openapi_url,
            "docs_path": self.docs_url,
            "swagger_ui_oauth2_redirect_url": self.swagger_ui_oauth2_redirect_url,
            "redoc_path": self.redoc_url,
        }.items():
            if path is None:
                continue
            normalized_path = path.rstrip("/") or "/"
            if normalized_path in seen:
                raise ValueError(f"{name} conflicts with {seen[normalized_path]}")
            seen[normalized_path] = name
        return self


class LogSettings(_ConfigModel):
    level: Literal[
        "TRACE", "DEBUG", "INFO", "SUCCESS", "WARNING", "ERROR", "CRITICAL"
    ] = "INFO"
    format: LogFormat
    base_dir: Path | None = None
    file_enabled: bool
    console_enabled: bool
    sql_statements_enabled: bool = False

    @model_validator(mode="after")
    def validate_output(self) -> LogSettings:
        """校验日志至少有一个输出目标，且文件输出必须配置目录。"""
        if not self.file_enabled and not self.console_enabled:
            raise ValueError(
                "log.file_enabled and log.console_enabled cannot both be false"
            )
        if self.file_enabled and self.base_dir is None:
            raise ValueError("log.base_dir is required when log.file_enabled=true")
        return self


class OtelSettings(_ConfigModel):
    tracing_enabled: bool
    operation_spans_enabled: bool
    metrics_enabled: bool
    logs_enabled: bool
    auto_configure: bool
    service_name: str = Field(pattern=r"\S")
    exporter_otlp_traces_endpoint: AnyHttpUrl | None = None
    exporter_otlp_timeout_seconds: PositiveInt

    @field_validator("auto_configure")
    def validate_auto_configure(cls, value: bool) -> bool:
        """当前由 Settings 管理 exporter，禁止框架另从进程环境自动配置。"""
        if value:
            raise ValueError(
                "OTEL_AUTO_CONFIGURE must be false: providers and exporters are "
                "managed by application Settings"
            )
        return value

    @model_validator(mode="after")
    def validate_tracing_exporter(self) -> OtelSettings:
        """启用 tracing 时必须配置真实的 OTLP/HTTP Trace 接收端。"""
        if self.tracing_enabled and self.exporter_otlp_traces_endpoint is None:
            raise ValueError(
                "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT is required when "
                "OTEL_TRACING_ENABLED=true"
            )
        return self


class JwtSettings(_ConfigModel):
    algorithm: str


class AccessTokenSettings(_ConfigModel):
    expire_seconds: PositiveInt


class AuthSettings(_ConfigModel):
    jwt: JwtSettings
    access_token: AccessTokenSettings


class CorsSettings(_ConfigModel):
    origins: list[str]


class DatabaseReadReplicaSettings(_ConfigModel):
    host: str = Field(pattern=r"^\S+$")
    port: int | None = Field(default=None, gt=0, le=65535)
    username: str | None = Field(default=None, pattern=r"\S")
    database: str | None = Field(default=None, pattern=r"\S")


class SQLiteSettings(_ConfigModel):
    busy_timeout_ms: StrictInt = Field(default=5000, gt=0, le=2_147_483_647)
    allow_create: bool = True
    explicit_transactions: bool = False


class DatabaseSettings(_ConfigModel):
    type: DBType
    host: str | None = Field(default=None, pattern=r"^\S+$")
    port: int | None = Field(default=None, gt=0, le=65535)
    username: str | None = Field(default=None, pattern=r"\S")
    database: str
    slow_query_threshold_seconds: float = Field(
        default=0.5,
        strict=True,
        ge=0,
        allow_inf_nan=False,
    )
    sqlite: SQLiteSettings = Field(default_factory=SQLiteSettings)
    read_replica: DatabaseReadReplicaSettings | None = None

    @field_validator("type", mode="before")
    def validate_db_type(cls, value: str) -> str:
        """校验数据库类型。"""
        if not value:
            raise ValueError("DB_TYPE is required and cannot be empty")
        allowed = list(DB_DRIVER_MAP.keys())
        if value not in allowed:
            raise ValueError(f"DB_TYPE must be one of {allowed}")
        return value

    @model_validator(mode="after")
    def validate_backend_options(self) -> DatabaseSettings:
        if self.type == "postgresql":
            if self.host is None or self.port is None or self.username is None:
                raise ValueError("PostgreSQL requires db.host, db.port and db.username")
        elif self.read_replica is not None:
            raise ValueError("SQLite does not support db.read_replica")
        if not self.database.strip():
            raise ValueError("db.database cannot be empty")
        return self


class RedisSettings(_ConfigModel):
    host: str = Field(pattern=r"^[a-zA-Z0-9.\[\]:_-]+$")
    port: int = Field(gt=0, le=65535)
    db: int = Field(ge=0)

    @field_validator("host")
    @classmethod
    def normalize_host(cls, host: str) -> str:
        """主机与端口分别配置。IPv6 在比较目标及生成连接地址前统一表示。"""
        if any(c in host for c in "[]:"):
            if host.startswith("[") and host.endswith("]"):
                host = host[1:-1]
            return IPv6Address(host).compressed
        return host

    @property
    def target(self) -> tuple[str, int, int]:
        """目标比较时统一 IPv4 映射地址，不改变连接使用的协议族。"""
        host = self.host.lower()
        if ":" in host:
            address = IPv6Address(host)
            host = str(address.ipv4_mapped or address)
        return host, self.port, self.db

    def url(self, password: SecretStr) -> str:
        return _build_redis_url(
            host=self.host,
            port=self.port,
            password=password.get_secret_value(),
            db=self.db,
        )


class BusinessRedisSettings(RedisSettings):
    """业务连接池参数，与发布清单中的 Redis 地址校验分开。"""

    connect_timeout_seconds: PositiveInt = Field(strict=True)
    socket_timeout_seconds: PositiveInt = Field(strict=True)
    max_connections: PositiveInt = Field(default=20, strict=True)


class EndpointGuardSettings(_ConfigModel):
    enabled: bool
    source: EndpointGuardSource
    rules: list[EndpointGuardRule]
    redis_key: str
    cache_ttl_seconds: int
    fail_open: bool


class SecretsSettings(_ConfigModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    aes_secret: SecretStr = Field(validation_alias="AES_SECRET")
    jwt_secret: SecretStr = Field(validation_alias="JWT_SECRET")
    db_password: SecretStr = Field(validation_alias="DB_PASSWORD")
    db_read_password: SecretStr | None = Field(
        default=None,
        validation_alias="DB_READ_PASSWORD",
    )
    redis_password: SecretStr = Field(validation_alias="REDIS_PASSWORD")


class Settings(FileSettings):
    """核心应用仅接受通用配置，不包含示例的选项或凭据。"""

    _root: Path = PrivateAttr()
    debug: bool
    app: AppSettings
    log: LogSettings
    otel: OtelSettings
    auth: AuthSettings
    cors: CorsSettings
    db: DatabaseSettings
    redis: BusinessRedisSettings
    endpoint_guard: EndpointGuardSettings
    secrets: SecretsSettings = Field(repr=False, exclude=True)

    @property
    def app_root(self) -> Path:
        return self._root

    @model_validator(mode="after")
    def validate_credentials(self) -> Settings:
        if not self.secrets.jwt_secret.get_secret_value().strip():
            raise ValueError("JWT signing key required")
        aes_key = self.secrets.aes_secret.get_secret_value()
        for field in type(self.secrets).model_fields:
            if not field.endswith("_password"):
                continue
            value = getattr(self.secrets, field)
            if value is None:
                continue
            raw = value.get_secret_value()
            if raw.startswith("ENC("):
                if not raw.endswith(")") or not aes_key or not raw[4:-1]:
                    raise ValueError("Encrypted password requires AES key")
                setattr(self.secrets, field, SecretStr(aes_decrypt(raw[4:-1], aes_key)))
        if self.db.type == "postgresql":
            primary = self.secrets.db_password.get_secret_value()
            replica = self.secrets.db_read_password
            if not primary.strip() or (
                self.db.read_replica is not None
                and replica is not None
                and not replica.get_secret_value().strip()
            ):
                raise ValueError("PostgreSQL password required")
        return self

    @property
    def sqlalchemy_database_uri(self) -> URL:
        """返回原生 URL，直接保留凭据和文件名中的特殊字符。"""
        driver = DB_DRIVER_MAP.get(self.db.type)
        if not driver:
            raise ValueError(f"Unsupported database type: {self.db.type}")

        password = self.secrets.db_password.get_secret_value()

        if self.db.type == "sqlite":
            database = self.db.database
            if database != ":memory:":
                path = Path(database).expanduser()
                database = str(
                    path if path.is_absolute() else (self.app_root / path).resolve()
                )
            return URL.create(drivername=driver, database=database)
        return URL.create(
            drivername=driver,
            username=self.db.username,
            password=password,
            host=self.db.host,
            port=self.db.port,
            database=self.db.database,
        )

    @property
    def sqlalchemy_read_database_uri(self) -> URL | None:
        """返回 PostgreSQL 只读副本的原生 URL。"""
        read_replica = self.db.read_replica
        if read_replica is None:
            return None

        driver = DB_DRIVER_MAP.get(self.db.type)
        if not driver:
            raise ValueError(f"Unsupported database type: {self.db.type}")

        host = read_replica.host
        port = read_replica.port or self.db.port
        username = read_replica.username or self.db.username
        password = (
            self.secrets.db_read_password.get_secret_value()
            if self.secrets.db_read_password is not None
            else self.secrets.db_password.get_secret_value()
        )
        database = read_replica.database or self.db.database

        return URL.create(
            drivername=driver,
            username=username,
            password=password,
            host=host,
            port=port,
            database=database,
        )

    @property
    def redis_url(self) -> str:
        return self.redis.url(self.secrets.redis_password)


def load_config[T: Settings](app_root: Path, model: type[T]) -> T:
    """应用、迁移和 CLI 显式选定模型及根目录，文件路径不依赖工作目录。"""
    secrets_type = model.model_fields["secrets"].annotation
    if not isinstance(secrets_type, type) or not issubclass(
        secrets_type, SecretsSettings
    ):
        raise TypeError("Expected SecretsSettings model")
    config = load_settings(
        app_root=app_root,
        settings_type=model,
        secrets_type=secrets_type,
    )
    config._root = app_root
    if config.log.base_dir is not None and not config.log.base_dir.is_absolute():
        config.log.base_dir = (app_root / config.log.base_dir).resolve()
    return config


def load_api_config[T: Settings](root: Path, model: type[T], *, application: str) -> T:
    """仅进程入口转换为退出状态，审计信息不含文件原文或绝对路径。"""
    try:
        return load_config(root, model)
    except ConfigurationError as exc:
        logging.getLogger("uvicorn.error").critical("%s: %s", application, exc)
        raise SystemExit(1) from None


_active: Settings | None = None


def get_settings() -> Settings:
    if _active is None:
        raise RuntimeError("Application settings have not been initialized")
    return _active


def init_settings(config: Settings) -> None:
    global _active
    if _active is not None:
        raise RuntimeError("Another application is already active")
    _active = config


def reset_settings() -> None:
    global _active
    _active = None


def _require[T: Settings](model: type[T]) -> T:
    current = get_settings()
    if not isinstance(current, model):
        raise RuntimeError(f"Application does not provide {model.__name__}")
    return current


settings = lazy_proxy(get_settings)
