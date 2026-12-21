from dataclasses import dataclass, field
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Header, Request

from app.core import AppException, errors
from app.schemas.user import UserDetailSchema
from app.services.auth import AuthService, new_auth_service
from app.infra.signature import get_signature_auth_handler
from libs import request_context as context
from libs.logger import logger
from libs.security import SignatureAuthHandler

OptionalSignatureHeader = Annotated[str | None, Header(alias="X-Signature")]
OptionalTimestampHeader = Annotated[str | None, Header(alias="X-Timestamp")]
OptionalNonceHeader = Annotated[str | None, Header(alias="X-Nonce")]
OptionalAuthorizationHeader = Annotated[str | None, Header(alias="Authorization")]


@dataclass(frozen=True, slots=True)
class AuthenticatedPrincipal:
    """当前请求通过 Token 认证后得到的最小身份信息。"""

    user: UserDetailSchema = field(repr=False)
    token: str = field(repr=False)

    @property
    def user_id(self) -> UUID:
        return self.user.id


def _extract_token(authorization: str | None) -> str | None:
    if authorization is None:
        return None
    if authorization.startswith("Bearer "):
        return authorization[len("Bearer ") :]
    return authorization


async def require_authenticated_user(
    request: Request,
    auth_service: Annotated[AuthService, Depends(new_auth_service)],
    authorization: OptionalAuthorizationHeader = None,
) -> AuthenticatedPrincipal:
    """校验用户 Token，并把用户 ID 写入当前请求上下文。"""
    logger.debug(f"Token auth for path: {request.url.path}")
    token = _extract_token(authorization)
    if not token:
        raise AppException(errors.Unauthorized, message="invalid or missing token")

    user = await auth_service.verify_token(token)
    context.set_user_id(user.id)
    return AuthenticatedPrincipal(user=user, token=token)


AuthenticatedUserDependency = Depends(require_authenticated_user)


async def require_internal_signature(
    request: Request,
    signature_handler: Annotated[
        SignatureAuthHandler,
        Depends(get_signature_auth_handler),
    ],
    x_signature: OptionalSignatureHeader = None,
    x_timestamp: OptionalTimestampHeader = None,
    x_nonce: OptionalNonceHeader = None,
) -> None:
    """校验内部接口签名，不建立登录用户上下文。"""
    logger.debug(f"Internal API access: {request.url.path}")
    if not signature_handler.verify(
        x_signature=x_signature,
        x_timestamp=x_timestamp,
        x_nonce=x_nonce,
    ):
        raise AppException(
            errors.InvalidSignature,
            message="Signature authentication failed",
        )

    logger.debug(f"Internal API signature verified: {request.url.path}")


InternalSignatureDependency = Depends(require_internal_signature)
