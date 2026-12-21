"""配置文件和动态规则共享匹配语义，静态配置拒绝未知字段。"""

from collections.abc import Sequence
from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, field_validator

_ANY_METHOD = "*"


class EndpointGuardMatchType(StrEnum):
    """Endpoint guard 支持的路径匹配模式。"""

    EXACT = "exact"
    PREFIX = "prefix"
    GLOB = "glob"
    TEMPLATE = "template"


class EndpointGuardError(StrEnum):
    """Endpoint guard 命中规则后的业务错误类型。"""

    DISABLED = "disabled"
    FORBIDDEN = "forbidden"
    UNAVAILABLE = "unavailable"
    NOT_FOUND = "not_found"


class EndpointGuardRule(BaseModel):
    """Endpoint guard 访问拒绝规则。"""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    id: str
    enabled: bool = True
    methods: tuple[str, ...] = (_ANY_METHOD,)
    path: str
    match_type: EndpointGuardMatchType = EndpointGuardMatchType.EXACT
    error: EndpointGuardError = EndpointGuardError.DISABLED
    message: str = ""
    reason: str = ""
    expires_at: datetime | None = None

    @field_validator("methods", mode="before")
    @classmethod
    def _parse_methods(cls, value: object) -> tuple[str, ...]:
        if value is None:
            return (_ANY_METHOD,)
        if isinstance(value, str):
            return (value,)
        if isinstance(value, Sequence):
            return tuple(str(item) for item in value)
        raise ValueError("methods must be a string or sequence")

    @field_validator("methods")
    @classmethod
    def _validate_methods(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        methods = tuple(method.strip().upper() for method in value if method.strip())
        if not methods:
            raise ValueError("methods cannot be empty")
        if _ANY_METHOD in methods and len(methods) > 1:
            raise ValueError("methods '*' cannot be combined with other methods")
        return methods

    @field_validator("path")
    @classmethod
    def _validate_path(cls, value: str) -> str:
        path = value.strip()
        if not path.startswith("/"):
            raise ValueError("path must start with '/'")
        return path

    @field_validator("expires_at")
    @classmethod
    def _normalize_expires_at(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value

    def is_active(self, *, now: datetime | None = None) -> bool:
        """判断规则当前是否有效。"""
        if not self.enabled:
            return False
        if self.expires_at is None:
            return True
        current = now or datetime.now(UTC)
        return self.expires_at > current
