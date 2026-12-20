"""Auth 业务缓存：用户会话 token 与元数据"""

from collections.abc import Mapping
from uuid import UUID

from app.config import settings
from app.infra.redis.connection import redis_client
from pkg.redis import RedisClient, RedisOperationError
from pkg.toolkit.json import orjson_dumps, orjson_loads


class AuthCache:
    """Auth 领域的 Redis 缓存访问。

    只暴露业务语义方法，key 拼接和序列化细节对调用方透明。
    """

    def __init__(self, redis_cli: RedisClient, *, namespace: str) -> None:
        self._namespace = namespace
        self._redis = redis_cli

    # ---------- key 约定 ----------

    def _token_key(self, token: str) -> str:
        return f"{self._namespace}:auth:token:{token}"

    async def get_user_metadata(self, token: str) -> dict[str, object] | None:
        """新会话只需一个带 TTL 的键。旧版双写可能中断，旧记录必须同时命中列表。"""
        raw = await self._redis.get_value(self._token_key(token))
        if raw is None:
            return None
        metadata = orjson_loads(raw)
        if not isinstance(metadata, dict) or not isinstance(metadata.get("id"), str):
            return None
        user_id = UUID(metadata["id"])
        metadata["id"] = user_id.hex
        if "session_version" in metadata:
            version = metadata.pop("session_version")
            return metadata if type(version) is int and version == 2 else None

        legacy_key = f"{self._namespace}:auth:token_list:{user_id}"
        if not await self._redis.list_contains(legacy_key, token):
            return None
        return metadata

    async def has_user_token(self, user_id: UUID, token: str) -> bool:
        metadata = await self.get_user_metadata(token)
        return metadata is not None and metadata["id"] == user_id.hex

    async def save_user_session(
        self, user_id: UUID, token: str, metadata: Mapping[str, object], *, ex: int
    ) -> None:
        """在一次 SET 中写入身份和过期时间，只有写入成功才签发令牌。"""
        if ex <= 0:
            raise ValueError("Session TTL must be positive")
        payload = {**metadata, "id": user_id.hex, "session_version": 2}
        saved = await self._redis.set_value(
            self._token_key(token), orjson_dumps(payload), ex=ex
        )
        if not saved:
            raise RedisOperationError("Session write was not acknowledged")

    async def revoke_user_session(self, user_id: UUID, token: str) -> int:
        """令牌随机生成且不复用，删除会话键后新旧格式都无法继续认证。"""
        if not await self.has_user_token(user_id, token):
            return 0
        return await self._redis.delete_key(self._token_key(token))


def new_auth_cache() -> AuthCache:
    return AuthCache(redis_cli=redis_client, namespace=settings.app.namespace)
