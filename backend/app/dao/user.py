import sqlite3
from typing import Literal

from asyncpg import UniqueViolationError
from sqlalchemy import and_, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.infra.database import get_read_session, get_session
from app.models.user import User
from libs.database.dao import BaseDao


class UserDao(BaseDao[User]):
    _model_cls: type[User] = User

    async def get_by_phone(
        self,
        phone: str,
        *,
        session: AsyncSession | None = None,
    ) -> User | None:
        statement = self.select_stmt().where(self.model_cls.phone == phone)
        return await self.fetch_first(statement, session=session)

    async def get_by_username(
        self,
        username: str,
        *,
        password_only: bool = False,
        session: AsyncSession | None = None,
    ) -> User | None:
        """根据用户名查询用户"""
        statement = self.select_stmt().where(self.model_cls.username == username)
        if password_only:
            # 第三方用户的昵称可能与本地用户名相同，不能遮蔽密码账号。
            statement = statement.where(self.model_cls.password_hash.is_not(None))
        return await self.fetch_first(statement, session=session)

    async def registration_conflict(
        self, username: str, phone: str
    ) -> Literal["username", "phone"] | None:
        """只读主库，提前发现冲突。并发写入由唯一索引裁决。"""
        stmt = self.select_stmt().where(
            or_(
                and_(User.username == username, User.password_hash.is_not(None)),
                and_(User.phone == phone, User.phone != ""),
            )
        )
        async with self.session_provider() as session:
            existing = await self.fetch_first(stmt, session=session)
            if existing is None:
                return None
            return "phone" if phone and existing.phone == phone else "username"

    @staticmethod
    def unique_conflict(exc: IntegrityError) -> Literal["username", "phone"] | None:
        cause = exc.orig.__cause__ if exc.orig is not None else None
        if isinstance(cause, UniqueViolationError):
            if cause.constraint_name == "uq_user_active_local_username":
                return "username"
            if cause.constraint_name == "uq_user_active_phone":
                return "phone"
        if isinstance(exc.orig, sqlite3.IntegrityError):
            if str(exc.orig) == "UNIQUE constraint failed: user.username":
                return "username"
            if str(exc.orig) == "UNIQUE constraint failed: user.phone":
                return "phone"
        return None

    async def is_phone_exist(
        self,
        phone: str,
        *,
        session: AsyncSession | None = None,
    ) -> bool:
        # 复用手机号唯一查询，避免额外 COUNT。
        return await self.get_by_phone(phone, session=session) is not None


def new_user_dao() -> UserDao:
    return UserDao(
        session_provider=get_session,
        read_session_provider=get_read_session,
    )
