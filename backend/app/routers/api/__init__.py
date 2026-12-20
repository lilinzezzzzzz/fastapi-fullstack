"""业务路由分组。仅在应用装配时传入需要认证的业务模块。"""

from fastapi import APIRouter

from app.dependencies.auth import AuthenticatedUserDependency
from app.routers.api import auth


def build_router(*protected: APIRouter) -> APIRouter:
    router = APIRouter(prefix="/v1")
    router.include_router(auth.anonymous_router)
    router.include_router(auth.authenticated_router)
    for child in protected:
        router.include_router(child, dependencies=[AuthenticatedUserDependency])
    return router
