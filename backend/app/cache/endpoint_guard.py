"""Endpoint guard 规则缓存访问。"""

from app.config import settings
from app.infra.redis.connection import redis_client
from libs.redis import RedisClient


class EndpointGuardCache:
    """Endpoint guard 领域的 Redis 缓存访问。"""

    def __init__(self, redis_cli: RedisClient, *, namespace: str) -> None:
        self._namespace = namespace
        self._redis = redis_cli

    async def get_rules_payload(self, key: str) -> str | None:
        """读取 endpoint guard 规则 JSON，未命中返回 None。"""
        return await self._redis.get_value(f"{self._namespace}:guard:{key}")

    async def set_rules_payload(
        self, key: str, payload: str, ex: int | None = None
    ) -> bool:
        """写入 endpoint guard 规则 JSON。"""
        return await self._redis.set_value(
            f"{self._namespace}:guard:{key}", payload, ex=ex
        )


def new_endpoint_guard_cache() -> EndpointGuardCache:
    return EndpointGuardCache(redis_cli=redis_client, namespace=settings.app.namespace)
