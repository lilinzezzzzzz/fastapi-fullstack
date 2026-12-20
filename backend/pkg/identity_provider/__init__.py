"""外部身份提供方适配层。"""

from typing import TYPE_CHECKING

from .base import (
    BaseIdentityProvider,
    ExternalIdentityProfile,
    IdentityProviderUnavailable,
)
from .config import AlipayConfig, WeChatConfig
from .registry import IdentityProviderRegistry, IdentityProviderType

if TYPE_CHECKING:
    from .providers.wechat import WeChatIdentityProvider


def __getattr__(name: str) -> object:
    if name == "WeChatIdentityProvider":
        from .providers.wechat import WeChatIdentityProvider

        return WeChatIdentityProvider
    raise AttributeError(name)


__all__ = [
    "AlipayConfig",
    "BaseIdentityProvider",
    "ExternalIdentityProfile",
    "IdentityProviderRegistry",
    "IdentityProviderUnavailable",
    "IdentityProviderType",
    "WeChatConfig",
    "WeChatIdentityProvider",
]
