"""所有内部路由在注册时统一挂载签名认证。"""

from fastapi import APIRouter

from app.dependencies.auth import InternalSignatureDependency


def build_router(*routes: APIRouter) -> APIRouter:
    router = APIRouter(
        prefix="/v1/internal",
        dependencies=[InternalSignatureDependency],
    )
    for child in routes:
        router.include_router(child)
    return router
