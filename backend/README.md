# fastapi-fullstack

本文中的路径和命令均相对后端工程根。完整仓库中先执行 `cd backend`。
默认 API 仅挂载核心认证和健康检查。[HTTP 示例](examples/api/README.md)独立启动。

## 技术栈

- Python `3.14.x`
- `uv`
- FastAPI + Starlette
- Pydantic v2 + `pydantic-settings`
- SQLAlchemy 2.x Async ORM
- Alembic（PostgreSQL schema 版本管理）
- Redis
- 可选 Celery 客户端和调度工具，不包含任务应用或常驻 Worker
- anyio
- Loguru
- OpenAI Responses API LLM client（另提供可选 Chat Completions 客户端）
- 向量后端：`pymilvus`

## 当前能力

- 进程入口为 `entrypoints/api.py`，应用工厂位于 `app/main.py`。
- 配置加载使用应用根的 `configs/app.toml` 和
  `.secrets`，并严格隔离非敏感配置与凭据字段。
- 数据库：仅支持 PostgreSQL 与 SQLite。PostgreSQL 用于部署、Alembic 迁移和强并发，可配置只读副本；
  SQLite 用于单元测试和轻量本地存储，不提供行锁或只读副本。
- Redis 连接池、业务缓存封装和认证会话。
- Token 认证、内部签名和匿名路由分组。
- 中间件：请求日志、CORS、Endpoint Guard、统一异常处理、GZip。
- 可选公共包提供模型客户端、向量化、队列客户端与调度能力。
- 向量检索：通用 repository / backend 抽象，包含 Milvus backend。
- 基础包：日志、数据库、OSS / S3、第三方登录、加解密、通用工具。

## 环境要求

- Python `3.14.x`
- `uv`
- Redis。新会话使用单键 TTL，兼容旧会话期间仍需 `LPOS` 权限。见[会话升级与回退](../docs/auth/auth_module_guide.md#redis-会话)
- PostgreSQL（当前依赖默认包含 `asyncpg`，仓库配置示例也默认使用 PostgreSQL）

配置层仅接受 `postgresql`、`sqlite` 两种 `db.type`，依赖已包含 `asyncpg` 和 `aiosqlite`。
SQLite 的配置与能力边界见 [数据库迁移指南](../docs/development/database_migrations.md#sqlite-轻量本地存储)。

使用向量集成测试或真实向量检索时，还需要准备对应的 Milvus 后端依赖。

## 快速开始

### 1. 安装依赖

默认只安装核心应用。每个组合在自己的副本中执行，避免 `uv sync` 清理其他组合依赖。
日常开发需要完整工具链时使用最后一条。依赖组合和锁文件校验见 [uv 工作流](../docs/development/uv_use_guide.md)。

```bash
uv sync --locked
uv sync --locked --group dev
uv sync --locked --extra ai
uv sync --locked --all-extras --group dev
```

| 选择 | 用途 |
| --- | --- |
| 默认 | 核心、HTTP 示例、认证、数据库、缓存、迁移和日志追踪 |
| `--extra llm` | OpenAI 兼容客户端及 Embedding |
| `--extra vector` | Milvus 后端，调用在线向量化另选 llm |
| `--extra ai` | 组合 llm 与 vector |
| `--extra identity` | 微信客户端所需 HTTPX2 |
| `--extra celery` | 队列客户端与调度 |
| `--extra aliyun`、`--extra s3` | 单独选择 OSS 或 S3。两者都需要时选 `--extra storage` |
| `--extra chars` | 加载仓库自带的拼音和字形字典，执行字符匹配 |
| `--extra chars-rebuild` | 包含 chars，另装[离线重建拼音字典](libs/README.md#重建拼音字典)所需的转换和中文词频依赖 |
| `--extra grpc` | gRPC 通道与协议编译工具 |
| `--group dev` | 测试和静态检查工具。Starlette TestClient 使用 HTTPX，异步测试使用 HTTPX2 |

每次 `uv run` 都带上所需组合。可在刚同步的干净环境运行
`uv run --no-sync python tests/check_install.py ai` 检查实际安装和本地操作，参数用对应 extra 名，
默认和仅开发组分别写 `core`、`dev`。检查不会自动安装或卸载任何包。

无示例副本安装默认依赖与 dev 后，以下命令选择核心离线测试。包含第三方 SDK 的包和示例测试使用全量环境，
不在收集时动态跳过。

```bash
uv run --locked --group dev python -m pytest -m "not integration" tests/api tests/config tests/infra tests/lifecycle tests/logger tests/middlewares tests/orm tests/security tests/services tests/tracing tests/test*.py tests/architecture
```

### 2. 准备配置

以下命令在 `backend/` 中执行。Git 只跟踪 `configs/app.example.toml` 和 `.secrets.example` 模板。
从旧版升级时，先按[迁移指南](../docs/development/fastapi_fullstack_migration.md#本地配置迁移)核对旧配置。
`APP_ENV` 不再选择配置文件，应用也不会读取仓库根的 `configs/` 或 `.secrets`。

仅在空白副本中从模板创建文件，已有文件请逐项核对。正式使用前填写独立的高熵 JWT 密钥、数据库及缓存凭据。PostgreSQL 要求非空密码，读库未指定密码时继承主库。
`AES_SECRET` 在使用 `ENC(...)` 密码时必填。不要提交运行文件或打印模型内容。

```bash
umask 077
cp -n configs/app.example.toml configs/app.toml
cp -n .secrets.example .secrets
```

应用入口按自身文件位置传入绝对根目录和模型。只读固定的两份文件，不使用环境变量、工作目录、父目录或
按环境命名的文件。凭据按扁平键值解析，格式和失败语义见[固定文件加载](libs/README.md#固定文件加载)。
`app.name` 和 `app.environment` 均为 1 到 64 位小写字母、数字、下划线或连字符，首位为字母或数字。
身份决定日志字段和 Redis 前缀，调试、文档和遥测各有独立开关。相对日志目录和 SQLite 路径基于所属应用根解析。

| 应用根 | 模型 | PostgreSQL 初始历史 |
| --- | --- | --- |
| 当前目录 | `Settings` | `core_0001`，仅用户表 |
| `examples/api` | `Settings` | 复用核心历史，使用独立数据库 |

两者共用的 `core_0002` 迁移增加账号唯一索引。已有 `core_0001` 库请先阅读[升级说明](../docs/development/database_migrations.md#账号唯一性升级)。
`otel.service_name` 即使关闭追踪也须非空。Redis 的主机和端口分开配置，IPv6 可带或不带方括号，
连接前统一成压缩形式。

HTTP 示例在 `examples/api/` 下从自己的模板准备两份文件，使用独立空库和 Redis。一个进程只绑定一个配置实例。
应用工厂接收显式配置、路由注册函数与扩展资源上下文。新版本从空库开始，不接管旧库或旧会话。

#### 业务 Redis 超时与升级

核心和 HTTP 示例分别在各自的 `configs/app.toml` 中配置。以下为已有表的字段摘录，
请保留原有数据库、Redis 地址和认证配置。

```toml
[redis]
connect_timeout_seconds = 2
socket_timeout_seconds = 3
max_connections = 20

[db]
slow_query_threshold_seconds = 0.5
```

- `redis.max_connections` 是每个应用进程的业务 Redis 连接池上限，使用正整数。
- `db.slow_query_threshold_seconds` 是主库和只读副本共用的慢 SQL 告警阈值，使用非负有限数值，单位为秒。
  仅耗时严格超过阈值时告警。设为 0 会记录所有耗时大于零的语句，可能显著增加日志量。
  详见 [SQL 日志与参数保护](../docs/development/database_migrations.md#sql-日志与参数保护)。

以上两个新字段省略时沿用原值 20 和 0.5。请用 TOML 原生数值，字符串和布尔值会被拒绝。
`connect_timeout_seconds` 和 `socket_timeout_seconds` 仍为必填正整数秒，分别限制单次连接等待和套接字读写。
这些值不代表 HTTP 请求的总时限。业务连接池关闭驱动自动重试，避免在响应丢失时重发可能已生效的命令。
超时不能证明写入未执行，调用方仍须按业务状态核对结果。

升级时分别补齐核心与 HTTP 示例的配置。只有核心使用发布目录及部署清单，需同步更新受信清单中的 `config_sha256`，
保留 `redis` 的主机、端口和数据库三项核验，重新执行发布预检。代码与配置一起切换，
回退时使用对应的旧配置，避免旧版拒绝未知字段。

### 3. 初始化全新 PostgreSQL 数据库

先创建空数据库，再让 `configs/app.toml` 的 `[db]` 和 `.secrets` 的 `DB_PASSWORD` 指向它。
在后端工程根目录执行：

```bash
uv run alembic upgrade head
uv run alembic current
uv run alembic check
```

Alembic 创建核心表并通过 `alembic_version` 记录版本。核心和 HTTP 示例共用迁移历史，分别对各自的数据库执行迁移。
API 启动时不会自动迁移。PostgreSQL 只允许从新库初始化或从本应用已登记的版本升级。已有未登记库不自动接管，
不得直接执行 initial revision 或用 `stamp head` 跳过结构差异。

API 启动前只读核对 PostgreSQL 主库 revision，未登记或与代码 head 不一致时
拒绝继续运行，需先核对目标库并独立完成迁移。SQLite 不执行此检查。
运行前还需确保主库可达、运行账号具备 `alembic_version` 的 SELECT 权限，且部署产物包含完整的
`migrations/`；连接、权限或迁移历史加载失败同样会阻止继续运行，需按原始错误排查。

后续结构变更、离线 SQL 与隔离数据库验证见 [数据库迁移指南](../docs/development/database_migrations.md)。

### 4. 启动 API

开发模式：

```bash
uv run uvicorn entrypoints.api:app --lifespan on --reload --host 127.0.0.1 --port 8000 \
  --log-config entrypoints/uvicorn_logging.json --no-access-log
```

非热重载模式：

```bash
uv run uvicorn entrypoints.api:app --lifespan on --host 127.0.0.1 --port 8000 \
  --log-config entrypoints/uvicorn_logging.json --no-access-log
```

`make dev`、`make run` 和容器入口默认使用 `--no-access-log`。应用在 INFO 记录请求完成事件，
将 `[log].level` 调为 `"DEBUG"` 可查看请求开始事件。需要 Uvicorn 访问日志时，将上面命令的
`--no-access-log` 改为 `--access-log`。

`--log-config` 在引导和退出阶段使用同步 JSON 控制台，应用运行中使用目标日志配置。
reload 父进程不读取应用配置。详见[日志部署文档](../docs/logging/log_rotation.md#uvicorn-日志接入)。

开发模板的 `[app]` 配置提供以下入口，无需开启 `debug`：

- `http://127.0.0.1:8000/docs`
- `http://127.0.0.1:8000/redoc`
- `http://127.0.0.1:8000/openapi.json`

三个入口分别由 `app.docs_enabled`、`app.redoc_enabled`、`app.openapi_enabled` 控制，路径分别由
`app.docs_path`、`app.redoc_path`、`app.openapi_path` 指定。只提供 schema 时，将两个页面开关关闭，
保留 `app.openapi_enabled = true`；全部关闭时，以上入口及 Swagger UI 的 OAuth2 回调入口均不注册。

## API 与认证

路由前缀：

| 前缀 | 说明 | 默认认证策略 |
| --- | --- | --- |
| `/v1` | 业务 API | Token |
| `/v1/public` | 公共接口 | 无 |
| `/v1/internal` | 内部接口 | 签名认证 |

当前已挂载的主要接口：

| Method | Path | 说明 |
| --- | --- | --- |
| `POST` | `/v1/auth/login` | 用户登录 |
| `POST` | `/v1/auth/register` | 用户注册 |
| `POST` | `/v1/auth/logout` | 用户登出 |
| `GET` | `/v1/auth/me` | 当前用户信息 |
| `GET` | `/health/live` | 进程存活 |
| `GET` | `/health/ready` | 必需依赖与版本就绪 |

健康路由匿名访问，返回最小状态。就绪失败返回 HTTP 503。核心不提供微信、用户演示、任务或 Agent/RAG 接口。
启动命令与原路径见 [API 演示说明](examples/api/README.md)。

认证规则：

- `/v1/public/**` 直接放行。
- `/v1/internal/**` 通过 Router dependency 使用 `X-Signature`、`X-Timestamp`、`X-Nonce` 做签名认证。
- 其他 `/v1/**` 业务接口通过 Router dependency 校验 `Authorization` token，兼容裸 token 和
  `Bearer <token>`。
- `/v1/auth/login`、`/v1/auth/register` 挂载在匿名 Router。
- 注册已写入主库但会话写入未确认时，返回 `50300` 并提示稍后登录，详见[注册失败边界](../docs/auth/auth_module_guide.md#登录与注册)。
- Token 认证先验证 Redis 会话，再按会话中的用户 ID 查询主库。用户不存在或已软删除时返回业务码
  `40001`，数据库或缓存不可用时返回 `50300`。`/v1/auth/me` 复用本次查询，只返回 `id`、`name` 和 `phone`。
- 启用的 Swagger UI、ReDoc、OpenAPI schema 及 Swagger UI OAuth2 回调入口不经过业务 Router 认证；
  开关与 `debug` 无关，关闭文档不改变业务 API 的认证要求。

动态 Endpoint Guard 仅在同一次应用生命周期内复用缓存和上次有效规则。同一实例重新启动后，
首次匹配要重新读取 Redis。此时若读取失败且没有可用规则，按 `fail_open` 决定是否放行。

统一成功响应结构：

```json
{
  "code": 20000,
  "message": "",
  "data": {}
}
```

## 新增普通业务

以需要登录的 `GET /v1/orders/{order_id}` 为例。以下路径是开发步骤，默认应用未提供订单接口。

1. 在 `app/schemas/orders.py` 定义公开响应，参考[认证模型](app/schemas/user.py)明确可见字段。
   在 `app/services/orders.py` 校验所属用户，通过 DAO 查询。由认证上下文提供用户身份，调用方不能指定其他用户。
2. 在 `app/routers/api/orders.py` 声明前缀 `/orders` 和相对路径 `/{order_id}`，
   参照[认证路由](app/routers/api/auth.py)注入 Service、包装响应。在 [register_router](app/main.py)
   将子路由传给 [api.build_router](app/routers/api/__init__.py)，由分组挂载 Token 依赖。
   HTTP 示例通过 `register_demo_routes` 显式选择业务路由，不会自动挂载这里新增的订单路由。
3. 需要新表时在 [core_tables()](app/models/__init__.py) 登记，按[迁移指南](../docs/development/database_migrations.md)
   核对共享核心表的每套 metadata 和迁移历史。仅在对应的隔离库执行迁移和版本检查。
4. 在 `tests/api/` 和 `tests/services/` 验证匿名拒绝、本人读取、跨用户拒绝、缺失记录和响应字段。
   用 `uv run --locked --group dev python -m pytest tests/api tests/services tests/architecture -m "not integration"`
   检查路由注册、文档路径冲突、分层与认证边界。

轻量 Service、DAO 和缓存访问对象由 `new_*()` 按需构造。相同的 FastAPI 依赖在一次请求内默认复用，
直接调用工厂不会复用上次请求的对象。数据库和 Redis 连接池由所属应用管理，
不要通过重新构造 Service 来重建或关闭连接。需要 OSS、gRPC 或加解密时，从 `libs.oss`、
`libs.utils.grpc` 或 `libs.crypter` 引入，使用方负责可选依赖与资源生命周期。

仅供演示的接口按[独立示例](examples/README.md)装配。通用能力见[新增可选组件](libs/README.md#新增可选组件)。

## 版本迁移

公共包从 `pkg` 迁到 `libs`，保留的工具从 `libs.utils` 子模块导入。旧导入路径已移除。
请按[迁移指南](../docs/development/fastapi_fullstack_migration.md)核对导入、已移除的工具和旧 Agent 协议。
部署升级时请[保留原运行身份](../README.md#现有环境升级)，避免已有会话和动态规则失效。

## 项目结构

HTTP 路由在 `app/routers/`，按 `api/`、`public/` 和 `internal/` 分组。

- `entrypoints/`：FastAPI 入口、Uvicorn 日志配置，以及 API 启动脚本和部署预检。
- `app/`：业务应用代码，包含路由、中间件、配置、服务、DAO、缓存、模型、Schema 和基础认证。
- [`libs/`](libs/README.md) 提供可独立使用的基础包，包含数据库、日志、OSS、第三方登录、加解密、通用工具和向量检索抽象。
- `examples/`：可运行示例代码，不作为生产运行时基础包。
- `configs/`：非敏感 TOML 环境配置。
- `../docs/`：补充文档。
- `tests/`：pytest 测试。
- `migrations/`、`alembic.ini`：PostgreSQL schema 迁移历史与迁移配置。

更细的目录职责和修改约束见各目录下的 `AGENTS.md`；模块级使用说明优先看对应 `README.md`。

## 向量检索

从[向量检索与 RAG 接入指南](../docs/rag/vector_retrieval_guide.md)开始。离线示例可在核心环境运行。
接入 Milvus 时参阅[后端使用手册](libs/vectors/backends/milvus/README.md)，修改组件时核对
[向量检索约束](libs/AGENTS.md#向量检索)。

## 测试与质量检查

在[仓库根目录](../README.md#本地开发)可使用以下快捷命令。测试路径相对于 `backend/`。

```bash
make test-core                         # 核心非集成测试，仅需核心依赖和 dev 组
make test                              # 全部 extras 和 dev 组，排除集成测试
make test ARGS="tests/api/test_auth.py -v"
make test ARGS="-k auth -x"
make lint                              # Ruff 规则检查
make format-check                      # Ruff 格式检查
make typecheck                         # Pyright 类型检查
make check                             # 依次运行以上三项，遇错停止
```

`make lint-fix` 和 `make format` 分别用 Ruff 自动修复和格式化，会修改源码。
下文的 uv 命令在 `backend/` 下执行。

本机 Docker Unix socket 有 `postgres:17` 和 `redis:7.4-alpine` 镜像时，可用
`uv run --locked --all-extras --group dev python -m pytest tests/orm --run-postgresql-migrations -m integration`
在一次性容器中验证初始历史、真实 Uvicorn 与核心认证。

测试使用真实的 `libs.logger`、`libs.request_context` 和 `libs.ids`；根 fixture 按测试隔离日志输出与
请求上下文，API 用例在局部 `conftest.py` 中提供测试身份。需要替身时使用局部 fixture、`monkeypatch`
或 FastAPI `dependency_overrides`，不在收集阶段覆盖 `sys.modules`，也不根据 pytest 命令行选择模块实现。

全量收集和离线回归无需运行文件。需要启动应用的离线用例自行准备临时配置。
真实服务集成测试需另行准备隔离环境，避免连接开发或生产资源。

```bash
uv run --locked --all-extras --group dev python -m pytest -m "not integration"
```

只收集用例时使用 `uv run --locked --all-extras --group dev python -m pytest --collect-only -q`。
以下集成测试使用 Docker Unix socket 和本地已有的 `postgres:17`、`redis:7.4-alpine` 镜像创建专用容器，
排除需要另行指定向量服务和真实模型账号的文件。

```bash
uv run --locked --all-extras --group dev python -m pytest -m integration --run-postgresql-migrations \
  --ignore=tests/vector/backends/test_milvus_integration.py \
  --ignore=tests/llm/test_chat_completions_integration.py
```

- 单独验证向量后端前，设置 `TEST_MILVUS_URI` 指向本轮可丢弃的隔离 Milvus。
  `uv run --locked --all-extras --group dev python -m pytest tests/vector/backends/test_milvus_integration.py`
  会创建和清理测试集合。未提供地址时跳过这组测试。
- [模型集成测试](tests/llm/test_chat_completions_integration.py)需要独立授权、账号和费用预算。

测试默认使用 pytest 的系统临时目录。需要保留或查看测试产物时，可指定仓库内目录：

```bash
uv run --locked --all-extras --group dev python -m pytest -m "not integration" --basetemp=.pytest-tmp
```

`.pytest-tmp/` 已加入 `.gitignore`；使用该参数时，目录会在每次运行首次访问 `tmp_path` 时被清空。

运行单个测试文件：

```bash
uv run --locked --all-extras --group dev python -m pytest tests/api/test_auth.py -v
```

运行 Endpoint Guard 测试：

```bash
uv run --locked --all-extras --group dev python -m pytest tests/middlewares/test_endpoint_guard.py -v
```

静态检查范围由 [pyproject.toml](pyproject.toml) 管理。

- Ruff 规则检查和格式化覆盖所有测试用例，包括 HTTP 示例中的用例。
- Pyright 使用 `basic` 模式，按文件名排除 `**/test_*.py`，保留应用、公共库、示例、迁移和测试基础设施。
  各级 `conftest.py`、[共享测试工具](tests/support/)、[安装验证脚本](tests/check_install.py)
  和 [HTTP 示例测试工具](examples/api/tests/support.py) 继续接受类型检查。
  将跨文件复用的辅助函数放在独立的支持模块中，避免从用例文件导入。
- Pytest 的用例收集和执行范围不受 Pyright 配置影响。

运行检查时启用全部 extras，使可选组件也能解析对应的依赖。
开发组通过 `pyright[nodejs]` 提供 Node.js，无需全局安装。

```bash
uv run --locked --all-extras --group dev ruff check .
uv run --locked --all-extras --group dev ruff format --check .
uv run --locked --all-extras --group dev pyright
```

核心和 HTTP 示例的集成测试无需 Celery Worker 或 Beat。依赖真实服务的测试标记为 `integration`，运行前核对隔离目标。

## Docker

在当前目录运行 `docker build -t fastapi-fullstack-backend:prod .`。运行时需要只读挂载所选 TOML 和凭据。
API 容器通过 `entrypoints/run_api.sh` 显式启动单个 Uvicorn Worker。该脚本拒绝覆盖进程数和开启热重载。
本地热重载请使用上文的 Uvicorn 开发命令。[根 Compose](../README.md#docker-compose) 直接发布 API 端口，
宿主机默认监听 `127.0.0.1:8000`，可通过编排参数 `API_HOST` 和 `API_PORT` 调整。
当前镜像排除 `examples/` 和测试文件。日志默认交给 [Docker local](../docs/logging/log_rotation.md#docker-compose) 轮转。

## 相关文档

- `../docs/README.md`
- [AnyIO 线程任务超时与取消语义](libs/concurrency/README.md)
- `libs/vectors/backends/milvus/README.md`

## License

见仓库根目录的 [LICENSE](../LICENSE)。
