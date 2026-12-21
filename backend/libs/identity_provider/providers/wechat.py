"""微信身份提供方实现。"""

from typing import Any

from libs.http_client import AsyncHttpClient, RequestResult

from ..base import (
    BaseIdentityProvider,
    ExternalIdentityProfile,
    IdentityProviderUnavailable,
)
from ..config import WeChatConfig


class WeChatIdentityProvider(BaseIdentityProvider):
    """通过微信 OAuth2.0 获取外部身份资料。"""

    ACCESS_TOKEN_URL = "https://api.weixin.qq.com/sns/oauth2/access_token"
    USER_INFO_URL = "https://api.weixin.qq.com/sns/userinfo"

    def __init__(self, config: WeChatConfig):
        self.config = config
        self._http_client = AsyncHttpClient(
            base_url="",
            timeout=30,
            headers={"Content-Type": "application/json"},
        )

    async def get_access_token(self, code: str) -> dict[str, Any]:
        params = {
            "appid": self.config.app_id,
            "secret": self.config.app_secret,
            "code": code,
            "grant_type": self.config.grant_type,
        }
        result = await self._http_client.get(self.ACCESS_TOKEN_URL, params=params)

        data = self._response_data(result, "获取微信 access_token 失败")
        token = data.get("access_token")
        if not isinstance(token, str) or not token.strip():
            raise IdentityProviderUnavailable("微信授权响应缺少有效令牌")
        return data

    @staticmethod
    def _response_data(result: RequestResult, failure: str) -> dict[str, Any]:
        # 调用方会记录并展示 ValueError。上游响应和请求异常可能回显凭据。
        if not result.success:
            status = result.status_code
            if not status or status in {408, 429} or status >= 500:
                raise IdentityProviderUnavailable(failure)
            raise ValueError(failure)
        try:
            data = result.json()
        except RuntimeError:
            raise IdentityProviderUnavailable(failure) from None
        if not isinstance(data, dict):
            raise IdentityProviderUnavailable(failure)
        error_code = data.get("errcode", 0)
        if type(error_code) is not int:
            raise IdentityProviderUnavailable(failure)
        if error_code != 0:
            raise ValueError(failure)
        return data

    async def get_user_info(
        self, access_token: str, open_id: str
    ) -> ExternalIdentityProfile:
        params = {
            "access_token": access_token,
            "openid": open_id,
            "lang": "zh_CN",
        }
        result = await self._http_client.get(self.USER_INFO_URL, params=params)

        response_data = self._response_data(result, "获取微信用户信息失败")
        subject = response_data.get("openid")
        if not isinstance(subject, str) or not subject.strip() or len(subject) > 256:
            raise IdentityProviderUnavailable("微信用户资料缺少有效 OpenID")
        for key in ("unionid", "headimgurl", "nickname"):
            value = response_data.get(key)
            if value is not None and not isinstance(value, str):
                raise IdentityProviderUnavailable("微信用户资料字段无效")
        return ExternalIdentityProfile(
            open_id=subject,
            union_id=response_data.get("unionid"),
            avatar=response_data.get("headimgurl"),
            nickname=response_data.get("nickname"),
            raw_data=response_data,
        )

    def get_provider_name(self) -> str:
        return "wechat"

    async def close(self) -> None:
        await self._http_client.close()
