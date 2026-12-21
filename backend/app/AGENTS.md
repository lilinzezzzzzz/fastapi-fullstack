# AGENTS.md

`app/` 承载核心应用装配与认证。HTTP 示例由独立入口显式注册，核心不得反向导入示例。

## 分层边界

- Router：声明 HTTP 路由、认证依赖、请求/响应 schema 和响应组装；不直接查询数据库、操作缓存或编排外部服务。
- Service：承载业务规则、权限、幂等、事务以及 DAO / Cache / 外部能力编排；不构造 HTTP 响应信封。
- DAO / Cache：分别封装持久化访问和业务缓存语义，不承担业务状态判断；批量场景使用批量查询和写入，
  避免循环 I/O。
- Schema / DTO：承载传输校验、wire enum 和纯字段映射，不访问数据库、缓存、上下文、配置或外部服务。
- Model：只描述 ORM 映射和持久化字段；字段、索引、约束及默认值与 Alembic 迁移保持一致，
  新模型在 `app/models/__init__.py` 注册。
- Infra：拥有数据库、Redis 等连接生命周期；业务层不自行创建重复连接池。
- Middleware：处理请求上下文、日志、guard 和异常转换；token 与内部签名认证仍由
  `app/dependencies/auth.py` 按 Router 边界执行。

## 应用与 API Contract

- API 资源由 `app.main.lifespan` 编排。模块 import 时不得连接外部服务或启动后台任务。
- Router 按 `/v1`、`/v1/public`、`/v1/internal` 认证边界挂载，正常响应使用现有 response model 和
  `libs.api_response` payload 工厂，业务错误抛 `AppException`。
- 仅在认证、资源归属、副作用、幂等或特殊错误语义无法从签名和 schema 看出时补充 Router docstring；
  不要求固定章节模板。
- 轻量 Service、DAO 和 Cache 由 `new_*()` 按需构造，请求内复用交给 FastAPI 的依赖缓存。
  连接池等共享资源由所属生命周期显式初始化和释放，不按模块名或函数名前缀扫描清理。
- 错误码、HTTP 状态映射、公开字段、DTO 映射、缓存 key/TTL 和任务参数属于兼容性边界。

## 数据、配置与生命周期

- `Settings` 字段必须明确属于非敏感环境配置或 `.secrets`，并同步适用环境文件、provider 和测试；
  保持 `extra="forbid"` 及日志脱敏。入口显式注入所属根、模型与路由，进程内顺序关闭后才能重建。
  业务缓存和队列按校验后的应用名及环境隔离，业务 Redis、broker 和结果存储分别配置。
  健康检查只返回最小状态，就绪检查需有界探测主库版本、主库与 Redis。
- 调用方持有数据库 session 时，DAO 不得擅自 commit、rollback、关闭或切换连接；跨语句原子写入由
  Service 确定事务边界。
- 初始化和清理应可重复调用；取消、连接失败和部分启动失败不能被静默吞掉。
- API 生命周期所有者先结束业务工作与 session，再等待两个数据库池清理后退出；复用现有取消保护。
  只读池关闭失败不能阻断主库清理，错误必须传播；同步 reset 不得丢弃尚未关闭的 engine。
- 日志和错误信息不得包含密码、secret、完整 token、授权 code、连接 URI 或未脱敏业务 payload。

## 认证依赖

- `app/dependencies/` 只声明认证依赖和 guard；Service 依赖在调用方直接声明，不在这里建立 alias。
  认证 alias 优先使用 `Depends(...)`，只有确需同时表达类型与依赖元数据时才用 typed `Annotated`；
  Header/Query/Path/Body 元数据不受此偏好限制。复用既有 `*Dep` / `*Dependency` 名称，不新增平行别名。
- Token 认证建立 `AuthenticatedPrincipal` 并写入用户上下文；内部签名不建立登录用户，不能代替资源归属校验。
  修改时保留 Authorization 解析与稳定错误码，验证 Router 实际挂载、匿名例外和失败分支。
