# 第三方登录集成指南

> 历史资料。下文业务路径、命令与结果对应拆分前的本地 4A 快照，当前仓库不再提供该应用。参见[拆分记录](../../plans/completed/BACKEND_PROJECT_SPLIT_AND_SIMPLIFICATION_PLAN.md)。

## 能力边界

核心不加载外部身份模型和微信凭据。下文的路由只在独立身份应用（旧路径 `../../backend/examples/apps/identity_provider/README.md`）注册。

当前脚手架只使用第三方身份完成登录，不代表用户调用第三方 API，也不保存
`access_token`、`refresh_token`、授权 scope 或原始用户信息。微信登录是当前唯一实现，其他提供方可沿用同一身份映射 contract 扩展。

## 身份模型

身份模型（旧路径 `../../backend/examples/apps/identity_provider/models.py`） 使用以下三元组唯一定位外部身份：

```text
(provider, connection_key, subject)
```

- `provider`：认证提供方，例如 `wechat`、`google`、`github`。
- `connection_key`：代码或配置中稳定的连接别名，不包含 client secret。模拟连接使用 `wechat_mock`，真实连接使用微信 App ID 的 SHA-256 摘要。
- `subject`：该连接返回的稳定、大小写敏感用户标识；微信使用 OpenID。

邮箱、昵称、头像和 UnionID 都不是登录主键。当前保存邮箱、昵称、头像和 UnionID 快照，供创建本地用户和后续展示使用；邮箱统一视为未经本系统验证，不能据此自动合并用户或跳过邮箱验证码。

软删除身份再次登录时恢复原记录，不创建新映射或静默转移到其他用户。首次登录的本地用户和身份映射在同一数据库事务中创建；并发首次登录由三元组唯一约束收敛到同一用户。
只有 PostgreSQL 报告该约束的唯一键冲突时才从主库读取获胜记录。其他完整性错误不触发登录恢复。
本地密码登录只匹配有密码的账号，外部昵称不能遮蔽同名密码账号。

## 微信登录流程

```text
POST /v1/auth/wechat/login
  -> WeChatLoginService.wechat_login()
  -> 按配置创建模拟或真实微信提供方，校验授权和资料中的 OpenID，关闭客户端
  -> ExternalIdentityService.get_or_create_user_by_external_identity()
  -> AuthService.issue_session() 签发本地会话
```

第三方 token 只在请求期间用于读取微信用户资料，请求完成后不会持久化。

登录时，微信明确拒绝授权或两个有效 OpenID 不一致返回业务码 `40000`。HTTP 成功但响应无法解析、
缺少登录必需的令牌或 OpenID、资料字段类型异常时返回 `50300`，不创建身份或签发会话。
公共 Provider 仍允许独立调用方仅交换令牌并另行提供 OpenID。

## 配置

默认 `mode = "mock"` 时保留两项微信字段为空。真实模式需单独授权并在 `examples/apps/identity_provider/.secrets` 中配置凭据。

```env
WECHAT_APP_ID=your_wechat_app_id
WECHAT_APP_SECRET=your_wechat_app_secret
```

在身份应用根的 `configs/app.toml` 中配置非敏感授权参数：

```toml
[wechat]
mode = "mock"
grant_type = "authorization_code"
```

不要在编排参数或普通配置中放置微信凭据。

## API 示例

```http
POST /v1/auth/wechat/login
Content-Type: application/json

{
  "code": "demo-a"
}
```

成功响应继续使用项目统一的 `BaseResponse` 信封，`data` 中包含本地用户信息和应用会话 token。

## 扩展新认证连接

扩展其他提供方或新增同一提供方的第二个 client 时，需要同步完成：

1. 实现对应的 `BaseIdentityProvider`，并注册到 `IdentityProviderRegistry`。
2. 为连接分配不可复用的稳定 `connection_key`。
3. 校验提供方响应中的 subject 与授权流程返回的 subject 一致。
4. 将标准化后的 subject 和非身份快照传给
   `ExternalIdentityService.get_or_create_user_by_external_identity()`。

如果未来需要代表用户调用第三方 API，应单独设计加密 credential 存储、scope、过期和刷新并发语义，不向 `external_identity` 增加明文 token 字段。
