"""认证服务层"""

import secrets
from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from uuid import UUID

from asyncpg import PostgresError
from sqlalchemy.exc import SQLAlchemyError

from app.cache.auth import AuthCache, new_auth_cache
from app.config import settings
from app.core import AppException, errors
from app.models.user import User
from app.schemas.user import UserDetailSchema, UserLoginRespSchema
from app.services.user import RegistrationConflict, UserService, new_user_service
from libs.logger import logger
from libs.redis import RedisOperationError


@contextmanager
def _auth_storage() -> Generator[None]:
    """屏蔽驱动异常中的连接信息、查询参数与会话凭据。"""
    try:
        yield
    except RedisOperationError as exc:
        logger.error(
            "Session storage failed: {error_type}",
            event="auth.session_storage.failed",
            error_type=type(exc).__name__,
        )
        raise AppException(errors.ServiceUnavailable, "会话暂不可用") from None
    except (SQLAlchemyError, PostgresError, OSError) as exc:
        logger.error(
            "User storage failed: {error_type}",
            event="auth.user_storage.failed",
            error_type=type(exc).__name__,
        )
        raise AppException(errors.ServiceUnavailable, "用户资料暂不可用") from None


class AuthService:
    def __init__(self, *, auth_cache: AuthCache, user_service: UserService):
        self._auth_cache = auth_cache
        self._user_service = user_service

    @staticmethod
    def generate_token() -> str:
        """生成安全的随机 token。"""
        return f"tk_{secrets.token_hex(16)}"

    @staticmethod
    def _public_user(user: User) -> UserDetailSchema:
        return UserDetailSchema(id=user.id, name=user.username, phone=user.phone)

    @staticmethod
    def _build_user_metadata(user: User) -> dict[str, int | str]:
        return {
            "id": user.id.hex,
            "username": user.username,
            "phone": user.phone,
            "created_at": int(datetime.now(UTC).timestamp()),
        }

    async def issue_session(self, user: User) -> UserLoginRespSchema:
        """为已完成身份校验的本地用户签发会话，不接收客户端提供的用户标识。"""
        token = self.generate_token()
        with _auth_storage():
            await self._auth_cache.save_user_session(
                user.id,
                token,
                self._build_user_metadata(user),
                ex=settings.auth.access_token.expire_seconds,
            )

        return UserLoginRespSchema(user=self._public_user(user), token=token)

    async def login(self, *, username: str, password: str) -> UserLoginRespSchema:
        """验证账号密码并创建用户会话。"""
        with _auth_storage():
            user = await self._user_service.get_user_by_username(username)
        if not user:
            raise AppException(errors.Unauthorized, message="用户名或密码错误")

        if not await self._user_service.verify_password(user, password):
            raise AppException(errors.Unauthorized, message="用户名或密码错误")

        result = await self.issue_session(user)

        logger.info(
            "User {user_id} logged in successfully",
            event="auth.login.succeeded",
            user_id=str(user.id),
        )
        return result

    async def register(
        self, *, username: str, phone: str, password: str
    ) -> UserLoginRespSchema:
        """创建用户并创建登录会话。"""
        try:
            with _auth_storage():
                user = await self._user_service.create_user(
                    username=username,
                    account=phone,
                    phone=phone,
                    password=password,
                )
            # 主库事务此时已提交。会话未确认时提示登录，不诱导用户重复注册。
            try:
                result = await self.issue_session(user)
            except AppException as exc:
                if exc.error is errors.ServiceUnavailable:
                    raise AppException(
                        exc.error, "账号已创建，请稍后使用原账号登录"
                    ) from None
                raise
        except RegistrationConflict as exc:
            raise AppException(errors.BadRequest, message=str(exc)) from None
        except ValueError:
            raise AppException(errors.BadRequest, message="注册参数无效") from None
        except AppException:
            raise
        except Exception as exc:
            logger.error(
                "Register user failed: {error_type}",
                event="auth.registration.failed",
                error_type=type(exc).__name__,
            )
            raise AppException(
                errors.InternalServerError, message="注册失败，请稍后重试"
            ) from None

        logger.info(
            "User {user_id} registered and logged in successfully",
            event="auth.registration.succeeded",
            user_id=str(user.id),
        )
        return result

    async def logout(self, *, user_id: UUID | None, token: str | None) -> None:
        """撤销当前用户会话。"""
        if not token:
            raise AppException(errors.Unauthorized, message="缺少认证信息")
        if not user_id:
            raise AppException(errors.Unauthorized, message="无效的用户上下文")

        with _auth_storage():
            deleted_count = await self._auth_cache.revoke_user_session(user_id, token)
        if deleted_count > 0:
            logger.info(
                "User {user_id} logged out successfully",
                event="auth.logout.succeeded",
                user_id=str(user_id),
            )
        else:
            logger.warning(
                "Logout failed: session not found, user_id={user_id}",
                event="auth.logout.session_not_found",
                user_id=str(user_id),
            )

    async def verify_token(self, token: str) -> UserDetailSchema:
        """先校验缓存会话，再从主库确认当前用户。缓存中的历史资料不参与授权或响应。"""
        with _auth_storage():
            try:
                metadata = await self._auth_cache.get_user_metadata(token)
                raw_id = metadata.get("id") if isinstance(metadata, dict) else None
                if not isinstance(raw_id, str):
                    raise AppException(errors.Unauthorized, "无效或过期的会话")
                user_id = UUID(raw_id)
            except ValueError:
                raise AppException(errors.Unauthorized, "无效的会话数据") from None
            user = await self._user_service.get_active_user_from_primary(user_id)
        if user is None:
            raise AppException(errors.Unauthorized, "用户不存在或已删除")
        return self._public_user(user)


def new_auth_service() -> AuthService:
    return AuthService(
        auth_cache=new_auth_cache(),
        user_service=new_user_service(),
    )
