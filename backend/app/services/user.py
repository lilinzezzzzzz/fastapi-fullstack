from uuid import UUID

from sqlalchemy.exc import IntegrityError

from app.dao.user import UserDao, new_user_dao
from app.models.user import User
from libs.database.audit import AuditActor
from libs.security import Hasher

# 保留 Service 既有的空密码行为；公开请求仍由 schema 执行密码长度校验。
_password_hasher = Hasher(allow_empty=True)


class RegistrationConflict(ValueError):
    """可公开的账号唯一性冲突。"""


_CONFLICT_MESSAGES = {"phone": "手机号已被注册", "username": "用户名已被注册"}


class UserService:
    def __init__(self, dao: UserDao) -> None:
        self._user_dao = dao

    async def get_user_by_phone(self, phone: str) -> User | None:
        # 建议直接传参数，而不是传 request 对象，这样 Service 更纯粹，更容易测试
        return await self._user_dao.get_by_phone(phone)

    async def get_user_by_username(self, username: str) -> User | None:
        """登录时从主库读取凭据，避免使用副本中的旧密码或已删除账号。"""
        async with self._user_dao.session_provider() as session:
            return await self._user_dao.get_by_username(
                username, password_only=True, session=session
            )

    @staticmethod
    async def verify_password(user: User, password: str) -> bool:
        """
        验证用户密码

        Args:
            user: 用户对象
            password: 待验证的密码

        Returns:
            bool: 密码正确返回 True，否则返回 False
        """
        if not user.password_hash:
            return False

        return await _password_hasher.verify(password, user.password_hash)

    async def create_user(
        self, username: str, account: str, phone: str, password: str
    ) -> User:
        """
        创建新用户（带密码加密）

        Args:
            username: 用户名
            account: 账号
            phone: 手机号
            password: 原始密码

        Returns:
            User: 创建的用户对象
        """
        conflict = await self._user_dao.registration_conflict(username, phone)
        if conflict:
            raise RegistrationConflict(_CONFLICT_MESSAGES[conflict])

        # Hasher 统一在线程中执行 bcrypt，避免阻塞事件循环。
        password_hash = await _password_hasher.hash(password)

        # 创建用户
        user = self._user_dao.create(
            audit_actor=AuditActor.system(),
            username=username,
            account=account,
            phone=phone,
            password_hash=password_hash,
        )

        try:
            await self._user_dao.insert(user)
        except IntegrityError as exc:
            conflict = UserDao.unique_conflict(exc)
            if not conflict:
                raise
            raise RegistrationConflict(_CONFLICT_MESSAGES[conflict]) from None

        return user

    async def get_active_user_from_primary(self, user_id: UUID) -> User | None:
        """登录身份与资料读取必须看到主库已提交的更新和软删除。"""
        async with self._user_dao.session_provider() as session:
            return await self._user_dao.query_by_primary_id(user_id, session=session)


def new_user_service() -> UserService:
    return UserService(dao=new_user_dao())
