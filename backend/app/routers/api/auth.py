"""用户认证相关 API 接口"""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.dependencies.auth import (
    AuthenticatedPrincipal,
    AuthenticatedUserDependency,
)
from app.schemas import BaseResponse
from app.schemas.user import (
    UserDetailSchema,
    UserLoginReqSchema,
    UserLoginRespSchema,
    UserLogoutRespSchema,
    UserRegisterReqSchema,
)
from app.services.auth import AuthService, new_auth_service
from libs.api_response import ResponsePayload, success_response

anonymous_router = APIRouter(prefix="/auth", tags=["authentication"])
authenticated_router = APIRouter(
    prefix="/auth",
    tags=["authentication"],
    dependencies=[AuthenticatedUserDependency],
)


@anonymous_router.post(
    "/login", response_model=BaseResponse[UserLoginRespSchema], summary="用户登录"
)
async def login(
    req: UserLoginReqSchema,
    auth_service: Annotated[AuthService, Depends(new_auth_service)],
) -> ResponsePayload:
    """用户登录。

    业务摘要:
        使用用户名和密码完成登录，成功后返回当前用户信息和访问 token。

    权限边界:
        匿名可访问；用户名和密码校验由 Service 层完成，失败返回 `errors.Unauthorized`。

    业务边界:
        会创建带过期时间的 Redis 用户会话；
        不修改用户基础资料，不承担第三方登录。

    Args:
        req: 登录请求体，包含用户名和密码。
        auth_service: 通过依赖注入获取的 `AuthService` 实例。

    Returns:
        `BaseResponse[UserLoginRespSchema]`：成功时返回用户信息和访问 token；
        用户名或密码错误返回 `errors.Unauthorized`。
    """
    login_data = await auth_service.login(username=req.username, password=req.password)
    return success_response(data=login_data)


@authenticated_router.post(
    "/logout", response_model=BaseResponse[UserLogoutRespSchema], summary="用户登出"
)
async def logout(
    auth_service: Annotated[AuthService, Depends(new_auth_service)],
    principal: Annotated[AuthenticatedPrincipal, AuthenticatedUserDependency],
) -> ResponsePayload:
    """用户登出。

    业务摘要:
        撤销当前请求 token 对应的用户会话。

    权限边界:
        需要有效的用户 token（`/v1` 前缀默认认证）；仅能撤销当前用户上下文中的会话。

    业务边界:
        只删除当前令牌的 Redis 会话键；不删除用户账号。

    Args:
        auth_service: 通过依赖注入获取的 `AuthService` 实例。
        principal: Token dependency 返回的认证主体，包含当前 user_id 和原始 token。

    Returns:
        `BaseResponse[UserLogoutRespSchema]`：成功时返回登出结果；
        缺少 token 或用户上下文无效返回 `errors.Unauthorized`。
    """
    await auth_service.logout(
        user_id=principal.user_id,
        token=principal.token,
    )
    return success_response(data=UserLogoutRespSchema(message="登出成功"))


@anonymous_router.post(
    "/register", response_model=BaseResponse[UserLoginRespSchema], summary="用户注册"
)
async def register(
    req: UserRegisterReqSchema,
    auth_service: Annotated[AuthService, Depends(new_auth_service)],
) -> ResponsePayload:
    """用户注册。

    业务摘要:
        使用用户名、手机号和密码创建新用户，成功后自动创建登录会话。

    权限边界:
        匿名可访问；有效密码账号的用户名及有效用户的非空手机号由主库唯一索引保护。

    业务边界:
        会写入用户数据并创建 Redis 用户会话；不发送短信验证码，不绑定第三方账号。

    Args:
        req: 注册请求体，包含用户名、手机号和密码。
        auth_service: 通过依赖注入获取的 `AuthService` 实例。

    Returns:
        `BaseResponse[UserLoginRespSchema]`：成功时返回用户信息和访问 token；
        用户名或手机号已被注册时返回 `errors.BadRequest`。
    """
    login_data = await auth_service.register(
        username=req.username,
        phone=req.phone,
        password=req.password,
    )
    return success_response(data=login_data)


@authenticated_router.get(
    "/me", response_model=BaseResponse[UserDetailSchema], summary="获取当前用户信息"
)
async def get_current_user(
    principal: Annotated[AuthenticatedPrincipal, AuthenticatedUserDependency],
) -> ResponsePayload:
    """返回本次认证已从主库校验的公开资料，不重复查询或刷新会话。"""
    return success_response(data=principal.user)
