# 后端脚手架与通用基础库架构重构方案及实施计划

本计划允许破坏性变更，阶段进度见第 5 节。前后端同仓，`backend/` 是可独立复制的完整 Python 工程，
`frontend/` 先保留 README。优先交付可直接使用的后端应用和可跨项目复用的基础库。
所有后端示例统一放在 `backend/examples/`，与 `backend/app/`、`backend/pkg/` 同级。实施进度只在第 5 节记录。

完成重构需要分别证明三件事。

1. **核心可以独立运行。** 单独复制 `backend/` 并排除其中的 `examples/` 后，仅安装核心依赖、提供核心配置，
   从空库完成迁移、启动 API、注册、登录、访问受保护接口并登出。添加测试工具后能独立收集并运行核心测试。
2. **基础库可以独立使用。** 最小消费者只带目标包及其依赖，没有 `backend/app/`、示例代码、应用配置或测试夹具，
   仍能完成一次有可断言结果的操作。选用单个后端时不必安装其他后端。
3. **示例可以独立验收。** 仅复制完整的 `backend/`，按各示例 README 选择依赖、配置和启动入口，运行各自的业务与测试。
   同一台开发机上各应用分进程运行，身份、状态、任务与数据库互不干扰。

## 1. 设计决策与范围

### 1.1 以新版本为起点

可以重新设计 Python 导入路径、HTTP 路径与字段、配置键、Redis key、任务名、队列名、表和持久化格式。
直接建立新基线，不提供旧接口转发、DTO 别名、配置转换、混合库升级链、旧消息消费或旧 checkpoint 恢复。
阶段 0 记录现有实现是为了盘点有价值的能力与测试，不要求重构前后的结构或输出逐项相同。

新版本内仍须保障认证授权、数据可见性、事务、幂等、取消、恢复和错误语义。新建的运行必须能在同版进程
重启后安全恢复，无法判明副作用结果时停止自动重试。新基线采用新的 revision 标识，拒绝误连旧库。
所有建库与演练使用新建隔离资源，本计划不包含清空已有数据库、缓存或队列。

**配置采用方案 C。** 每个应用只读自己的 `configs/app.toml` 和 `.secrets`，环境身份由 TOML 声明。
取消 `APP_ENV` 选文件。部署只指定 `BACKEND_CONFIG_DIR`，预检后派生两份只读挂载。第 3.1 节定义应用契约，第 3.4 节定义部署方式，阶段 3 同步切换所有消费者。

**本轮容器部署只覆盖 Docker Compose。** `api` 直接发布容器端口 8000，默认仅监听宿主机回环地址。
每容器一个 Uvicorn Worker，Docker `local` 负责日志轮转。流量入口和负载均衡由具体项目决定。
第 3.5 节定义部署边界，第 6.4 节用两个直连端口验证多实例一致性。

### 1.2 能力归属

| 范围 | 包含的能力 | 默认行为 |
| --- | --- | --- |
| 核心后端 | FastAPI 装配、配置、日志与追踪接入、异常与响应、请求上下文、数据库、Redis、基础用户、Token 和内部签名 | 安装核心即可使用。默认仅注册最小用户认证业务，保留匿名与内部签名分组的扩展能力 |
| 可选工程能力 | 外部身份映射、作用域操作锁、Celery、LLM、Embedding、向量后端、对象存储等 | 按消费者引入。未选择时，不注册模型、任务或路由，不要求对应 SDK、配置、凭据或表 |
| 完整应用示例 | AI 助手、异步任务、第三方登录 | 各自拥有应用入口、配置、业务实现、测试及所需数据库结构 |
| 独立技术示例 | Hello World、HTTP 校验与异常、SSE、Function Calling、MCP 等 | 按示例说明单独运行，轻量示例无需复制完整应用结构 |

保留简单的水平分层。业务增长时在所属包内按职责拆分，不统一引入领域框架、依赖注入容器或微服务。
本轮不发布独立 Python 包，不以重构为由更换核心技术栈或扩展 AI 算法。

## 2. 目标结构与调用边界

仓库根负责跨工程协作、文档与部署编排。下图是目标布局。文中源码链接随迁移更新，旧路径保留在迁移对照表及历史记录中。
后端内部的 Python 导入以 `backend/` 为工程根。

```text
backend/
    app/
        main.py                      核心应用工厂
        config.py                    核心配置入口
        routers/{api,public,internal}/
        dependencies/  middlewares/
        services/  schemas/
        dao/  cache/  models/
        infra/  tasks/  core/  utils/
    pkg/                             可复用 Python 基础库
    examples/
        README.md                    示例索引与依赖选择
        apps/
            ai_assistant/            Agent、订单、支付与 RAG
            celery_tasks/            任务 API、Worker、Beat、状态管理
            identity_provider/       微信登录与外部身份映射
        api/  llm/                   独立技术示例
    entrypoints/                     核心 API 与部署入口，任务入口归任务应用
    configs/
        app.example.toml             完整非敏感模板
        app.toml                     本地运行配置，Git 忽略
    .secrets                         本地凭据，Git 忽略
    migrations/                      核心数据库迁移
    conftest.py                      核心和示例共享的最小测试夹具
    tests/                           核心、公共包和架构测试
        conftest.py                  仅后端通用测试使用的夹具
    pyproject.toml  uv.lock  .python-version  alembic.ini
    .gitignore  Dockerfile  .dockerignore  .secrets.example  README.md
frontend/
    README.md                        前端定位与协作边界
docs/  plans/                        跨工程资料与实施计划
compose.yaml  .env.compose.example   API 端口发布、只读挂载和容器日志
scripts/                             后端命令入口与后续部署预检
.gitignore  README.md
```

| 当前路径 | 目标路径与迁移方式 |
| --- | --- |
| `internal/`、`internal/app.py` | 应用代码移到 `backend/app/`，工厂移到 `backend/app/main.py`。默认 ASGI 入口 `backend/entrypoints/api.py` 从 `app.main` 导入 `create_app` |
| `pkg/`、`examples/` | 分别整体移动到 `backend/pkg/`、`backend/examples/`。已有 API 和 LLM 示例随工程迁移，散落在应用内的示例业务在阶段 4 归位 |
| 根目录下的 Python 工具链、启动与部署文件 | Python 清单、锁文件、版本文件、`entrypoints/`、`migrations/`、`alembic.ini`、Docker 构建文件及后端脚本移入 `backend/`。Compose 和跨工程脚本留在仓库根，示例专用的编排文件按需随示例维护 |
| 旧日志部署资产 | 阶段 1A 移除 `deploy/journald/agent-backend.conf`、`scripts/verify_journald.sh` 和当前引用。清理 Compose、模板、README、[日志文档](../../docs/logging/log_rotation.md)和相关长期规则。历史记录保留原语境，不修改宿主机或已有日志 |
| `configs/app.{环境}.toml`、`.secrets.example` | 1A 只迁移版本库基线并保护未提交的本地调整。阶段 3 改用 `backend/configs/app.example.toml` 和 `backend/.secrets.example` 两份基础模板。各完整示例在自己的根目录维护同名模板，禁止将本地实值拷入模板 |
| `tests/` | 后端通用测试进入 `backend/tests/`，示例专属测试与夹具随示例放在各自的 `tests/` 中。仓库根仅在出现跨工程用例时新增对应测试 |

`frontend/README.md` 说明未来通过公开 HTTP API 和 OpenAPI 协作。本轮不引入前端框架、Node.js 工具链、
前端构建或静态托管。核心后端和示例均可在没有 `frontend/` 及仓库根编排文件时运行。
未来前端示例归 `frontend/examples/`，后端示例归 `backend/examples/`，全栈场景通过根目录文档和启动编排关联。
等前端正式初始化时再添加自己的忽略规则和实际用到的目录。

### 2.1 依赖方向

- 在 `backend/` 内允许 `examples → app → pkg` 和 `examples → pkg`。禁止反向导入，包括包级导出、
  工厂内导入、动态任务注册和配置中的模块路径。独立示例不互相引用业务实现。运行时代码不依赖测试代码。
- `backend/pkg/` 提供协议、实现和显式构造参数。应用在 `backend/app/infra/` 中选择实现、注入配置、分配资源并负责关闭。
  横向公共包的 `__init__.py` 保持轻量。包含多种 SDK 的包只在选择具体后端时加载对应实现。
- HTTP、Task、CLI 和 Agent Tool 复用 Service。Router 负责请求校验、可信身份注入、统一响应和流式传输。
  Service 决定资源归属、业务规则、事务和副作用，不接收 FastAPI `Request` 或返回 HTTP 响应对象。
- ORM 查询放在 DAO，缓存键、过期与失效规则放在 Cache，向量记录映射放在专用 Repository。
  复杂持久化可由 Storage 协调。多表操作共享调用方事务，保留主库读取、锁顺序、用户范围与软删除条件。

### 2.2 Python 工程与示例入口

- `backend/` 统一维护一份 `pyproject.toml` 和 `uv.lock`，完整示例按需选用声明的依赖组合。示例有独立应用入口与配置，
  无需为引用同工程的 `app`、`pkg` 额外发布或安装本地包。核心依赖和构建元数据不得引用必须存在的示例文件。
- 统一使用 `app.*`、`pkg.*`、`examples.*` 导入。后端命令从 `backend/` 执行，根目录脚本先切换到该目录。
  示例通过可导入的模块入口启动，例如 `examples.apps.ai_assistant.app:create_app` 配合 Uvicorn 工厂模式。
  禁止手动改写 `sys.path`、要求设置 `PYTHONPATH` 或混用 `backend.app.*` 和 `app.*`。
- 每个示例 README 标明工作目录、依赖选择、配置位置、迁移与启动方式及测试命令。应用根由入口显式指定，
  不能因 Python 工作目录相同而误读默认应用的配置。示例测试使用独立模块名，避免多个 `tests/` 同名文件收集冲突。

### 2.3 测试夹具的作用域

`backend/tests/` 与 `backend/examples/` 是兄弟目录。迁移前的[公共夹具](../../backend/tests/conftest.py)需要按使用范围拆分。
仅将它们移到 `backend/tests/conftest.py` 会让示例测试失去请求上下文等依赖，即使收集成功，执行时仍会失败。

| 位置 | 提供的能力 | 隔离要求 |
| --- | --- | --- |
| `backend/conftest.py` | 日志隔离、`isolate_request_context`、通用数据库引擎与会话工厂辅助函数 | 仅依赖核心测试环境，不导入示例、可选 SDK 或任何应用的完整模型集合 |
| `backend/tests/conftest.py` 及下级目录 | 核心配置、模型与会话、应用工厂、局部 API 身份 | 认证验收走真实依赖，测试身份只在明确需要的用例中注入 |
| `backend/examples/apps/<应用名>/tests/conftest.py` | 示例自己的配置、模型集合、`db_session`、身份与外部依赖替身 | 使用通用辅助函数创建隔离会话，不依赖其他示例或核心测试目录的导入顺序 |

消除[当前会话夹具](../../backend/tests/conftest.py#L72)对进程内已导入模型的隐式依赖。按第 3.3 节的应用表清单建表，
验证实际表集合。以[受管理运行恢复测试](../../backend/examples/apps/ai_assistant/tests/test_agent_execution.py)为回归样例，
分别单跑、仅跑所在示例、与核心一起跑，断言请求上下文隔离、单次执行和终态消息唯一。
全量收集不能替代这三种执行验证。

**先验证导入，再执行夹具。** [认证分组](../../backend/app/routers/api/__init__.py)由[应用入口](../../backend/app/main.py)
显式传入受保护的业务路由。只导入认证模块不加载任务、RAG 或示例。横向包避免批量导入，常量和任务声明不求值配置。
应用选好配置后才构建路由表、[调度表](../../backend/examples/apps/celery_tasks/tasks/scheduler.py)和 Celery 实例。
区分可安全导入的定义模块与执行启动的薄入口。测试模块顶层不创建应用、不配置日志、不连接服务。
需要启动的用例在夹具中先提供临时应用根和合成配置，再显式构造应用。

### 2.4 Router 与数据模型

将 `internal/controllers/` 一次性移到 `backend/app/routers/`，使用函数和 `APIRouter`，不增加中间转发层。
继续用 `api/`、`public/` 和 `internal/` 区分业务、匿名、内部签名三组。认证由实际注册依赖决定。
核心默认采用 `/v1/auth/` 下的注册、登录、登出和当前用户四个接口，前两项匿名，后两项要求 Token。
新增示例路由也要经过认证分组和文档路径冲突检查。业务 Agent 的路由选择与 HTTP 包改名分开处理。

**当前用户以主库的有效用户记录为准。** Token 校验确定可信用户 ID，Service 经 DAO 读取该用户的最新公开资料。
[认证服务](../../backend/app/services/auth.py)将 `username` 映射为 `name`，`/me` 复用本次查询。不得从请求指定用户或用登录时的旧快照
覆盖最新资料。删除或不存在的用户即使缓存尚有会话也应拒绝访问。若模型提供禁用状态，同样拒绝。
数据库不可用时返回依赖失败，不误报为无效凭据。登出时撤销当前会话，不影响其他用户。

取消统一的 `*DTO` 命名和逐层复制要求。每个业务在迁移时处理自己的类型，按下表判断。

| 数据形态 | 处理方式 | 必须验证 |
| --- | --- | --- |
| 公开请求 | Router 用 Pydantic 校验。简单用例传显式参数，单一消费者的内聚请求可以传 Schema | 用户、租户和授权范围由可信调用方单独传入 |
| 同义返回结构 | Service 可直接返回 Schema，Router 统一封装。[认证模型](../../backend/app/schemas/user.py)直接复用 `UserDetailSchema` 和 `UserLoginRespSchema` | 登录只输出允许字段，明确用户名映射，不直接序列化 ORM 或暴露密码散列 |
| 含派生值的结果 | 在所属业务定义一次计算规则，移除机械的 `to_schema()` | [任务响应](../../backend/examples/apps/celery_tasks/schemas.py)的任务标识、状态和是否首次创建与实际记录一致 |
| 内部状态与事件 | 使用有独立语义的类型，如 `ManagedRunState`、`ConversationContext`、`RetrievalResult` | [运行状态](../../backend/examples/apps/ai_assistant/schemas/agent/managed_run.py)与公开视图分离，原始 checkpoint、幂等摘要和内部异常不可外泄 |
| 多消费者结果 | 按输出对象明确选取字段，保留必要转换 | [RAG 数据](../../backend/examples/apps/ai_assistant/schemas/rag.py)区分普通回答、工具结果、内部评测和检索证据，分别验证上下文裁剪 |

## 3. 独立装配与资源隔离

### 3.1 应用装配与固定配置文件（方案 C）

默认入口 `entrypoints.api:app` 只装配核心。完整示例各有 `app.py` 和 `config.py`，显式提供应用根、配置模型、
路由和资源初始化步骤，复用[应用工厂](../../backend/app/main.py)的中间件、异常处理和生命周期。
所有路由挂载完成后统一检查文档路径冲突。禁止扫描 `backend/examples/` 或修改共享 Router 来启用示例。

#### 从进程启动到关闭

[Uvicorn 日志配置](../../backend/entrypoints/uvicorn_logging.json#L6)会调用[日志工厂](../../backend/app/infra/logging.py#L9)。
如果日志工厂先读默认 Settings，示例还没有机会传入自己的应用根。以下三个步骤适用于核心和各示例。

1. **引导。** 使用无需 Settings 的最小同步 JSON 控制台日志。禁止在导入、日志处理器或回退路径中加载核心配置。
   此时允许尚无业务 Trace ID。
2. **初始化。** 目标入口确定应用根，校验两份文件并将同一配置实例交给正式日志、应用工厂和生命周期。
   进入服务前完成资源预检。错误只报告所属应用、相对路径和脱敏原因，失败时清理已取得的资源。
3. **关闭。** 在途请求收尾后刷新正式日志，退出阶段恢复同步控制台输出。
   [退出处理](../../backend/app/infra/logging.py)不重新加载 Settings，确保同一日志事件只记录一次。

验收须走实际日志配置和目标工厂入口。仅提供示例配置时可启动，故意损坏示例配置且核心配置有效时
只报告示例错误。用文件访问记录确认启动和退出均未触碰核心运行文件，不能用替换配置加载器的测试代替。

#### 文件与应用根

核心应用根为 `backend/`，完整示例根为 `backend/examples/apps/<应用名>/`。入口根据自身文件位置确定应用根，
交给配置加载器。下表路径相对各自的应用根，工作目录变化不影响解析。独立技术示例只在确实复用应用装配时采用该规则。

| 相对路径 | Git | 用途 |
| --- | --- | --- |
| `configs/app.example.toml` | 提交 | 每个应用一份完整的非敏感开发模板。按需另附 `configs/app.prod.example.toml` 作为生产参考，所有模板均按对应模型校验 |
| `configs/app.toml` | 忽略 | 唯一实际运行配置，包含应用身份、普通参数与显式功能开关 |
| `.secrets.example` | 提交 | 只列本应用支持的密钥字段与占位符，说明启用条件 |
| `.secrets` | 忽略 | 唯一实际凭据文件，沿用扁平键值形式，禁止普通参数和环境选择字段 |

首次配置只在空白副本中由使用者从模板创建两个运行文件，填写所需服务与凭据，再独立执行迁移并启动应用。
已有文件不得覆盖。切换部署目标时成对更换运行文件或使用独立运行目录，校验后重启相应进程。
应用不得自动生成配置、按环境拼接文件名、向父目录查找或在文件缺失时回退到模板。

#### 身份与行为

以下仅展示 TOML 的身份字段，其余必填字段由完整模板提供。

```toml
[app]
name = "agent-backend"
environment = "local"
```

- 使用 `settings.app.name` 和 `settings.app.environment`。名称是稳定应用标识，与展示标题分开。
  两个字段均必填，建议限定为 1 至 64 位小写字母、数字、下划线或连字符，首字符为字母或数字。
  允许 `staging`、`uat`、`preview-42` 等名称，拒绝空白、路径符和 Redis 分隔符。移除四环境枚举。
- 身份用于日志、追踪、Redis 命名空间和部署核对，不参与配置文件选择。调试、文档、日志输出及追踪由
  独立配置项控制。集成测试或危险操作仍需核对真实资源目标，环境名称不能单独证明资源可安全使用。
- 启动诊断仅输出应用名、环境标识、应用内相对路径、数据库类型和必要的功能状态。
  成功和失败路径均不得回显凭据、完整连接串或原始配置。[应用配置](../../backend/app/config.py)与
  [健康检查](../../backend/examples/apps/celery_tasks/worker/health.py)只允许脱敏诊断。

#### 统一加载与失败处理

1. 在 `backend/pkg/config_loader/` 复用已有通用读取能力（`b0f85dd:backend/pkg/config_loader/__init__.py`），
   由调用方显式传入 `app_root`、Settings 类型和 SecretsSettings 类型。公共包不导入具体应用或读取全局配置。
   密钥文件按明确格式解析，不能依靠 `.secrets` 的扩展名猜测格式。拒绝畸形行和重复键，禁用环境变量插值。
2. 应用端组合通用和专属模型。保留 Pydantic 强类型、`extra="forbid"`、字段来源隔离、跨组校验和必要的凭据解密。
   通过 `settings_customise_sources()` 限制来源，确保 TOML 和凭据各解析一次。未知字段、错放字段、
   文件缺失或不可读、必填值缺失、启用能力缺少必要凭据时，在创建连接与启动后台任务前失败。
3. 移除旧环境选择器、`settings.app_env`、应用 `.env` 读取及按环境选择 TOML 的代码。
   进程中的 `APP_ENV`、配置路径变量及普通业务字段均不影响模型。文件中遗留的 `APP_ENV` 按未知字段拒绝。
   根 `.env` 仅由 Compose 读取，容器只通过固定路径获得两份文件。
4. API、Worker、Beat、在线 Alembic 与业务 CLI 复用各自所属应用的同一加载入口，禁止各自推断路径。
   离线 SQL 与迁移图检查继续无需真实配置或凭据。配置由应用工厂注入，进程内可复用，应用关闭或初始化失败后释放。
   客户端超时由装配方明确提供，[LLM 工厂](../../backend/examples/apps/ai_assistant/infra/llm/client.py)不读取 Agent 策略。
   AI 示例校验模型调用、取消预算和向量维度，核心不需要模型密钥。

示例默认监听回环地址，模型、第三方登录及外部副作用默认使用可控替身。真实集成单独说明服务、授权、开销和清理范围。

**进程与资源生命周期**采用每个进程只承载一种应用配置的约定。核心 API、各示例 API、Celery Worker 与 Beat
分进程启动，允许同一应用有多个实例。本轮不要求同一个解释器并发托管不同配置的完整应用。
追踪（`b0f85dd:backend/pkg/tracing/otel.py#L92`）、日志、签名处理器、后台任务和连接池均需明确初始化和释放责任。
同进程测试先创建并完全关闭 A，再创建 B。覆盖 A 初始化中途失败的场景，检查 B 使用自己的
签名配置、追踪服务名和资源。并发隔离另用两个进程验证，关闭 A 后 B 仍应能处理请求。

### 3.2 Redis 与队列

[认证缓存](../../backend/app/cache/auth.py)按应用身份、token 和用户 ID 构造键，[认证服务](../../backend/app/services/auth.py)
依赖元数据和用户令牌列表，Redis 需允许 `LPOS`。共享缓存时仍须隔离应用身份。
元数据自然过期后列表成员仍会保留。后续调整会话键时一并评估过期索引清理、分步写入失败和撤销一致性。

- 以校验后的 `app.name` 和 `app.environment` 构造业务缓存前缀，例如 `ai_assistant:test:auth:token:…`。
  同一应用的 API 与 Worker 使用相同前缀。不同应用或环境不得共用前缀，不从请求参数取值。
- 统一覆盖会话元数据、用户令牌列表、[确认动作与幂等结果](../../backend/examples/apps/ai_assistant/cache/agent_action.py)、
  锁和 [Endpoint Guard 规则](../../backend/app/cache/endpoint_guard.py)。写入、读取、过期、撤销、续约和释放走同一键生成规则。
  锁按所有者原子释放。前缀用于防止误用，有独立访问控制需求时隔离实例与凭据。
- 任务示例分别配置业务 Redis、broker 和结果存储。由[任务入口](../../backend/examples/apps/celery_tasks/application.py)通过[应用装配](../../backend/examples/apps/celery_tasks/worker/application.py)向
  [Celery 工厂](../../backend/examples/apps/celery_tasks/worker/factory.py)分别传入地址，解除三者对同一个 `redis_url` 的绑定。限定队列、订阅、调度源和结果范围。
- 用同一隔离 Redis、相同用户 ID 和相同业务键做双应用测试。A 签发的会话在 A 有效、在 B 被拒绝。
  B 不得撤销 A 的会话、消费其确认令牌、命中其幂等结果、释放其锁或覆盖其规则。再验证同应用多实例能协作。

### 3.3 数据库与版本预检

旧初始迁移 `20261104_0001` 混合了多种业务表，已由[核心候选历史](../../backend/migrations/versions/core_0001.py)和各应用候选历史取代。
目标采用**一个独立数据库、一套自包含的 Alembic 历史、一个版本表、一个 head**。共享 ORM 定义和迁移工具，
不叠加核心与示例两套版本表。各应用首次建库均从空 PostgreSQL 开始。

| 应用 | 表范围 | 迁移归属 |
| --- | --- | --- |
| 默认后端 | 基础用户表及核心必需结构 | `backend/migrations/` |
| AI 助手 | 所用核心表、会话、运行、步骤、尝试、checkpoint 和审计 | `backend/examples/apps/ai_assistant/migrations/` |
| 任务应用 | 所用核心表、任务记录与幂等约束 | `backend/examples/apps/celery_tasks/migrations/` |
| 身份应用 | 用户与外部身份映射 | `backend/examples/apps/identity_provider/migrations/` |

仅复用核心表的轻量示例可以使用核心历史，连接自己的隔离库。操作锁表只进入实际使用它的应用。
各应用显式声明模型集合，避免[全局模型注册](../../backend/app/models/__init__.py)污染其他应用的 metadata。
共享模型变动时逐个比较受影响的空库结构并补齐各自增量，检查表、列、索引和唯一约束，防止独立历史漂移。

迁移 CLI、API 和 Worker 使用同一应用声明的历史目录和预期版本。迁移独立执行，不在启动时自动升级或
`stamp`。API 在提供服务前只读核对主库版本。依赖数据库的 Worker 在订阅队列前完成预检，
失败时退出且不消费消息。预检连接在创建子进程前关闭，禁止跨进程复用。保留必要的任务级复核，
[当前任务执行时检查](../../backend/examples/apps/celery_tasks/worker/execution.py)不能代替消费前预检。Beat 只在依赖业务库时检查。
SQLite 限于轻量使用和单元测试，行锁、并发与任务状态机在 PostgreSQL 验收。

### 3.4 文件保护与部署装配

#### 在阶段 1A 移动文件前建立保护

仅迁移版本化代码和模板。真实运行配置、凭据、虚拟环境与日志不得复制到新项目或验收副本。
根 [.gitignore](../../.gitignore#L136) 管理仓库级文件和 Compose 参数。新增 `backend/.gitignore`，
独立覆盖各层 `**/configs/app.toml`、`**/.secrets`、`**/.env`、缓存和日志，保留模板可跟踪。
迁移期间保留原位置的保护。对已跟踪且有本地修改的环境配置，先保留用户改动，不能靠忽略规则覆盖或删除它。

在同仓和仅复制 `backend/` 后新初始化的临时 Git 仓库中，用合成文件分别验证核心与嵌套示例。
从后端工程根运行下列命令，逐个检查匹配结果，并用 `git status --short --untracked-files=all` 复核。
运行文件应命中后端自己的规则，模板应可跟踪。只在空白临时副本中创建探针。

```bash
git check-ignore --no-index -v -n configs/app.toml configs/app.example.toml .secrets .secrets.example
git check-ignore --no-index -v -n examples/apps/ai_assistant/configs/app.toml examples/apps/ai_assistant/configs/app.example.toml
git check-ignore --no-index -v -n examples/apps/ai_assistant/.secrets examples/apps/ai_assistant/.secrets.example
```

#### 单目录选择与双文件只读挂载

部署方只指定 `BACKEND_CONFIG_DIR`。仓库根 `.env` 仅用于 Compose 编排。
[部署模板](../../.env.compose.example)的本地示意为 `BACKEND_CONFIG_DIR=./backend`。
相对路径以仓库根解析，外部部署可以指定绝对目录。此参数不注入应用，不改变第 3.1 节的固定路径。

| 从同一目录派生的宿主机文件 | 核心容器目标 | 约束 |
| --- | --- | --- |
| `${BACKEND_CONFIG_DIR}/configs/app.toml` | `/app/configs/app.toml` | 只读挂载单个普通文件 |
| `${BACKEND_CONFIG_DIR}/.secrets` | `/app/.secrets` | 只读挂载单个普通文件，限制读取权限 |

不挂载整个目录。示例选择自己的配置根，挂载目标按示例容器中实际的应用根派生。
不提供两个独立的路径覆盖入口。目录变量缺失或为空时 Compose 解析失败，绑定挂载禁用自动创建源路径。

#### 部署与在线迁移的预检

由仓库根部署脚本在启动、更新副本或执行部署环境的在线迁移前运行同一套检查。单目录降低错配概率，
`docker compose config` 只能提供解析结果，文件存在性、归属和部署目标由预检负责。

1. 依据部署方确认的目标清单或发布记录确定预期应用、环境、配置根及数据库和缓存目标。
   预期值不能由待验 TOML 自行生成。清理无关的同名 shell 覆盖，核对 Compose 最终展开的路径。
2. 规范化目录并逐一检查两个文件。拒绝文件缺失、目录冒充文件、路径逃出配置根、指向同一文件或运行用户不可读。
   核对挂载为只读且目标匹配入口。检查通过后使用同一发布目录，更换文件须重新预检。
3. 用所属应用的加载器验证字段和凭据，核对 `app.name`、`app.environment`、数据库主机与库名、
   Redis 目标及任务队列归属。字段合法不能证明凭据归属，需与受信凭据版本或受控交付记录核对。
   同一应用的 API、Worker、Beat 和在线迁移使用同一对文件。无法确认配对或发生目标冲突时停止部署与在线迁移。
4. 只输出脱敏断言，失败返回非零，不启动业务容器、不投递消息、不执行 DDL。应用端仍独立校验配置，
   后续版本检查按第 3.3 节执行。离线 SQL、迁移图检查与普通测试无需生产部署资料。

| 资产 | 改造与验收 |
| --- | --- |
| [Compose](../../compose.yaml) 和部署模板 | 构建上下文为 `./backend`。移除环境选文件、旧密钥路径参数及可调的 Uvicorn 进程数。派生两份只读挂载，设置 `create_host_path: false` |
| [Dockerfile](../../backend/Dockerfile) 和 [.dockerignore](../../backend/.dockerignore) | 迁入 `backend/`，修订 COPY 和运行路径，预留挂载目录。排除所有实际配置、凭据和 `.env` 文件，核心镜像排除整个示例目录。用合成标记核对构建上下文和镜像 |
| [API 脚本](../../backend/entrypoints/run_api.sh) 和 [Celery Worker 脚本](../../backend/examples/apps/celery_tasks/run_celery_worker.sh) | 以脚本位置确定工程根，验证应用模块、日志、队列和退出信号。[Worker 初始化](../../backend/examples/apps/celery_tasks/worker/lifecycle.py)读取新身份字段，[数据库版本提示](../../backend/app/infra/database/connection.py#L125)指向相同应用根的迁移命令 |
| 端口与示例入口 | `api` 直接发布端口。每个示例选择独立的镜像、配置根、迁移与宿主机端口。`API_HOST`、`API_PORT` 仅用于编排，不参与应用配置加载 |

阶段 1A 迁移工程路径并切换容器进程和日志策略，保持该阶段的读取端和挂载端一致。阶段 3 在一次变更中切换应用、模板、
脚本和挂载契约，禁止长期保留两套加载模式。阶段 5 对最终产物运行以下三个场景。

1. 用本地合成目录核对 Compose 解析结果、预检结果和逐副本实际挂载。验证启动身份、文件权限与资源目标。
2. 依次测试目录变量空缺、文件缺失、越界链接、权限不足、同名变量指向错误环境、同目录混入其他发布的凭据。
   即使 Compose 解析成功，预检也应拒绝错配，断言未发生启动或写入。
3. 使用获准的外部隔离目录，设置干扰用的旧环境变量和双路径变量，验证它们无效。核对 API、任务进程和在线迁移
   使用相同的部署目标，示例只读取自己的配置。

### 3.5 Docker Compose 直连、多实例与日志

#### 端口、健康检查与退出

- 核心及示例的每个 FastAPI 容器通过 `exec` 启动 Uvicorn，显式指定 `--workers 1`。
  清理 `API_WORKERS`，拒绝额外参数覆盖进程数或开启热重载，验证遗留环境变量不会增加进程。
  允许负责信号转发的 init 进程。Celery Worker 的进程池和并发独立配置，每套任务调度只启动一个活跃 Beat。
- 根 Compose 只交付 `api` 服务。Uvicorn 在容器内监听 `0.0.0.0:8000`，通过 `API_HOST` 与 `API_PORT`
  设置宿主机绑定，默认 `127.0.0.1:8000`。需要对外开放时显式选定地址，由具体项目负责访问控制、TLS 和流量分配。
- 同一主机上的固定地址和端口无法直接用 `--scale api=2`。需要两个实例时用不同的 Compose 项目名与端口，
  例如 A 用 8000、B 用 8001。客户端明确选择目标，实例间不自动切换流量。相同应用与环境共享业务库和缓存，
  验证两边访问同一组数据，迁移与 Beat 不随 API 重复启动。不同应用仍按第 3.2 节隔离。
- 阶段 1A 保留 TCP 健康检查。阶段 3 增加 `GET /health/live` 与 `GET /health/ready`。
  前者只判断进程能否响应，后者在启动、主库版本检查和必需依赖的有界探测通过后返回 200。
  依赖不可用或正在退出且仍能响应时返回 503。拒绝连接或超时也按未就绪处理。直连端口可访问这些路径，
  只允许返回最小状态，不暴露配置、连接信息或管理操作。健康状态本身不负责阻断或转移流量。
- 按下游分别计算容量。主库、读库各按峰值副本数乘以每副本连接池上限（含溢出），再加 Celery、
  迁移、其他客户端峰值和运维余量。峰值副本数包括滚动发布时的新旧实例。Redis、模型请求并发及 CPU、内存
  同步核算。扩容前记录可用额度和实测峰值，缺少数据时不直接给出生产副本上限。
- 正常停机时先停 API，再撤除依赖。核心脚手架使用 Uvicorn 的请求等待和 lifespan 的资源清理机制，
  在宽限期内尽力完成在途请求、后台任务收尾、连接释放和日志刷新。超时允许取消请求。
  Compose 的 `stop_grace_period` 应覆盖正常退出预算并留有余量。Uvicorn 负责超时取消请求，
  AI 助手仅在释放资源前限时等待在途请求退出。执行现场的持久化与恢复由示例自行管理。
  当前连接不会自动迁移到其他实例，不自动重放结果未知的写请求或已经开始的流。

#### 部署产物与验收入口

| 部署组合 | 构建与装配 | 实际验证 |
| --- | --- | --- |
| 默认核心 | 核心镜像排除 `examples/`，Compose 直接发布 API 端口 | 认证、健康检查、配置、日志和多实例一致性。断言核心精简后不存在演示和流式业务路由 |
| HTTP 示例 | 独立示例构建目标仅加入[HTTP 示例](../../backend/examples/api/routes.py)及所需依赖，通过覆盖文件替换 API 镜像与入口 | 普通 SSE 首事件及时到达、心跳、超时与断连 |
| AI 助手 | 选择 `ai` 依赖和助手示例源码，挂载自己的配置并使用独立迁移与数据库。模型默认使用确定性替身 | 直接连接应用，执行中断后由另一实例恢复同一 run，验证已提交步骤与副作用不重复 |

示例使用独立 Compose 项目和各自的直连端口。提供可单独运行的构建、迁移、启动和清理说明。
示例构建使用独立上下文或专用 Dockerfile 的排除规则，避免沿用核心的示例排除项导致构建缺文件。
所有产物都排除运行配置和凭据。后端独立副本继续支持直接运行示例，容器验收额外使用仓库根的编排资产。

#### 日志输出与留存

容器中的应用及 Uvicorn 启动、访问、异常、退出日志统一以结构化 JSON 写入 stdout/stderr，默认关闭文件输出。
保留请求和任务的 Trace ID、应用和环境标识，验证脱敏与无重复输出。示例遵循同一约定。
Compose 管理的容器默认显式配置 [Docker local](https://docs.docker.com/engine/logging/drivers/local/)，
以下为每个服务的目标片段，不更改 Docker 守护进程的全局设置。

```yaml
logging:
  driver: local
  options:
    max-size: "20m"
    max-file: "5"
    compress: "true"
```

每容器按压缩前约 100 MB 估算，宿主机总量按同机容器数累加，另留元数据、轮转和查询解压空间。
实际可查时长取决于输出速率。区分重启原容器和删除重建。删除或重建后不能依靠新容器查询旧容器日志。
长期检索或审计留存按需在容器删除前接入集中采集，单独验证采集链路。

## 4. 基础库与示例迁移清单

### 4.1 基础库按最小消费者验收

用独立进程与干净依赖环境运行以下检查。先测试不带具体后端，再单独安装一种实现。
未启用的实现不参与导入，显式选用但缺依赖时给出明确错误，禁止吞掉初始化失败或静默降级。

| 检查范围 | 现有入口与改造重点 | 最小使用验证 |
| --- | --- | --- |
| 配置加载 | 通用读取工具（`b0f85dd:backend/pkg/config_loader/__init__.py`）只依赖调用方提供的应用根和模型 | 使用临时目录和最小模型读取固定文件，验证来源隔离、禁用插值及脱敏失败，不依赖真实应用 |
| 向量协议 | 公共导出（`b0f85dd:backend/pkg/vectors/__init__.py`）和后端注册（`b0f85dd:backend/pkg/vectors/backends/__init__.py`）按需加载 Milvus | 无 `pymilvus` 时构造 `SearchHit` 并验证序列化。选择 Milvus 后独立验证后端创建和关闭 |
| Agent 与 LLM | 检查 Agent 运行时（`b0f85dd:backend/pkg/agents/__init__.py`）和客户端导出（`b0f85dd:backend/pkg/llm/__init__.py`），区分协议与供应商实现 | 无模型 SDK 时用确定性动作执行一次工具调用和结束步骤。选用客户端时用模拟传输验证请求与失败处理 |
| 对象存储 | 存储注册（`b0f85dd:backend/pkg/oss/__init__.py`）按选择导入阿里云或 S3 实现 | 两个独立环境各只安装一个后端，解析并使用对应实现，不加载另一 SDK |
| 身份提供商 | 检查公共类型和具体提供商（`b0f85dd:backend/pkg/identity_provider/__init__.py`）的导入边界 | 只用基础模型构造身份资料，另测所选提供商的模拟响应和关闭行为 |
| 数据库、日志、工具 | 检查 数据库（`b0f85dd:backend/pkg/database/__init__.py`）、日志（`b0f85dd:backend/pkg/logger/__init__.py`）和工具（`b0f85dd:backend/pkg/toolkit/__init__.py`）的依赖与资源所有权 | 独立 SQLite 事务提交与回滚、日志输出与清理、JSON 往返。均不读取应用配置 |

记录各包的直接依赖、必要的同仓库依赖、可选安装方式、最小调用和关闭责任。优先按真实导入路径解除耦合，
不为每个包统一增加注册框架。基础库测试放在 `backend/tests/pkg/`，不随业务示例迁走。

### 4.2 安装组合

以下是 `backend/pyproject.toml` 的目标分组，阶段 2 核对实际导入与依赖，阶段 5 实施并锁定。
运行时可选能力使用 extras，开发工具使用 dev 依赖组。保持默认不自动安装开发组。

| 组合 | 依赖范围 | 最小验证 |
| --- | --- | --- |
| 默认 | 核心 API、用户认证、数据库、Redis 及必要的工程能力 | 无示例目录、无可选 SDK 仍能启动 |
| `llm` | 选用的语言模型客户端 | 模拟调用、失败和关闭 |
| `vector` | Embedding 和向量检索实现 | 通用协议不要求具体后端，所选实现可以初始化 |
| `celery` | 任务客户端、Worker 与 Beat | 独立启动任务应用和消费者 |
| `storage` | 对象存储实现 | 分别验证单一后端，必要时拆为更细的实现组合 |
| `identity` | 第三方登录的额外依赖 | 身份示例独立运行，核心无需第三方凭据 |
| `ai` | 聚合 AI 助手实际使用的 `llm`、`vector` 等能力 | 完成一次模拟问答与工具执行 |
| `dev` | pytest、类型检查、格式化与静态检查工具 | 只加开发工具后可运行核心测试，检查是否意外带入可选 SDK |

下列是实施后的目标命令，每行分别在全新的 `backend/` 副本执行。测试单个组合时，运行命令沿用相同选项。
开发环境全量安装不能替代单项安装验证。若某能力无新增依赖，记录依据并省略空分组。

```bash
uv sync --locked
uv sync --locked --extra ai
uv sync --locked --extra celery
uv sync --locked --all-extras --group dev
```

### 4.3 业务迁移批次

下列链接指向规划时的实现。实施时同步修订有效链接、测试引用、说明和相关长期约束。

| 批次 | 迁移对象 | 新版应提供的能力 |
| --- | --- | --- |
| 4A　HTTP 与身份 | [Hello World](../../backend/examples/api/hello.py)、[微信登录](../../backend/examples/apps/identity_provider/login.py)、[外部身份操作](../../backend/examples/apps/identity_provider/identity.py) | Hello World 进入 `backend/examples/api/`，明确挂在受保护分组。微信流程和选用的外部身份映射进入身份示例。核心创建 UserService 不再要求外部身份 DAO |
| 4B　异步任务 | [任务 API](../../backend/examples/apps/celery_tasks/routes.py)、[任务服务](../../backend/examples/apps/celery_tasks/service.py)、[调度表](../../backend/examples/apps/celery_tasks/tasks/scheduler.py)、[APScheduler](../../backend/examples/apps/celery_tasks/scheduler/__init__.py) | 迁出所有演示任务、状态表、DAO、幂等、取消和超时收敛。示例 API、Worker、Beat 复用同一任务定义。核心不注册示例、不自动投递任务 |
| 4C　AI 助手 | [定义与工具](../../backend/examples/apps/ai_assistant/agents/registry.py)、[执行](../../backend/examples/apps/ai_assistant/services/agents/execution.py)、[存储](../../backend/examples/apps/ai_assistant/services/agents/storage.py)、[RAG](../../backend/examples/apps/ai_assistant/services/rag.py)、[向量映射](../../backend/examples/apps/ai_assistant/rag/repositories/chunk_vector.py) | 合并到同一完整应用。迁入订单与支付服务、会话、确认、审计、检索和配套 API、缓存、表及测试。通用 ReAct 与向量协议留在 `backend/pkg/` |

4C 内先准备检索与订单用例，再装配工具与 Agent 定义，最后接入执行、持久化及路由。关联改动一起交付，
防止核心反向引用示例。普通对话、流式对话和可恢复运行分别声明会话、断连及终态语义。
示例要说明[当前元数据实现](../../backend/examples/apps/ai_assistant/dao/rag.py)和配置允许范围的局限，不将演示策略表述为完整的文档级授权。

## 5. 七阶段实施与进度

第 0 阶段先建立测试，后续每批改动同步补充对应检查并运行已适用的约束。
每项完成时记录变更版本、环境、命令和结果。仅部分覆盖或跳过必需验证时保持未勾选。

每阶段收尾时对该阶段最终变更做一次独立 Review，阶段 1A、1B 分开审阅。结合实际入口、未改动的调用方、
异常路径及阶段验收证据复核，记录发现、修正和复验结果。涉及既有阶段的改动同时复查受影响的契约。
仅阻止依赖未解决问题的切换，其他无关工作可以继续。

### 阶段 0　确定能力范围与验证基线

能力清单、配置读取方、隔离方法、验证证据和已知失败见[阶段 0 基线](BACKEND_ARCHITECTURE_PHASE_0_BASELINE.md)。基线版本为 `f3d8716` 加本次架构测试。
本阶段完成的是观测与约束建立。无配置收集失败和隐式依赖已分配给 1B、2、3，尚未修改应用实现。

- [x] 核对第 1 节能力归属，列出核心和各示例的入口、可选依赖、资源、模型、测试和验收行为。
- [x] 盘点旧配置字段和读取方，包括四份环境 TOML、[密钥模板](../../backend/.secrets.example)、进程入口、扩容参数、日志驱动、部署脚本、测试和文档。区分普通参数、凭据、部署参数及废弃字段，清单不得包含本地实值。
- [x] 在无真实配置的隔离副本中记录导入、测试收集、离线回归和实际启动四类结果。记录现有失败及责任阶段，不用开发者凭据补齐基线。
- [x] 在当前工程新增 `tests/architecture/`，阶段 1 随后端测试迁入 `backend/tests/architecture/`。检查反向导入、运行时依赖测试代码、业务层依赖 Router 等违规情况。用违规与合法样例验证判定。
- [x] 建立独立进程和临时副本检查，记录认证导入 RAG、向量协议加载 Milvus 等耦合的复现方法与负责解决的阶段。

独立 Review 发现 1 项中优先级问题。静态检查漏掉带类型的任务模块清单、关键字动态导入及相对动态导入。
已修正解析并补充 5 组正反例。独立复验 22 项全部通过，另核对 7 组输入的模块名和判定。

### 阶段 1　建立后端工程、调整 Router 与精简认证

#### 1A　迁移工程结构

这一批调整布局、运行路径与容器部署约定，保留现有业务逻辑。先落实第 3.4 节的防护，再迁入文件。

- [x] 建立 `backend/.gitignore` 和构建排除规则。用合成文件验证同仓及独立 Git 仓库均忽略核心和嵌套示例的实际 TOML 与凭据，两类模板仍可跟踪。
- [x] 按第 2 节建立 `backend/` 工程根。迁入工具链、`app/`、`pkg/`、`examples/`、测试和启动资产，同批完成 `internal/controllers/ → backend/app/routers/` 及 Python 引用替换，避免中间包名。
- [x] 同步模块字符串、测试替身路径、Celery 注册与启动命令、Alembic 和配置定位。从仓库根和 `backend/` 两种入口验证命令使用同一工程。
- [x] 迁移第 3.4 节部署资产。按第 2 节清单移除旧日志配置、专用脚本和相关引用，无用途的目录无需保留。核对模板、部署文档、约束和构建上下文。
- [x] Compose 仅由 `api` 发布端口，验证默认 `127.0.0.1:8000` 及自定义绑定、单 Uvicorn Worker、Docker `local`、配置与凭据只读挂载。
- [x] 按第 2.3 节拆出共享夹具，移除测试路径注入。用阶段 0 同样的隔离条件和合成配置验证，区分已记录的导入问题与新引入的失败。
- [x] 为 `frontend/` 添加定位说明。检查后端安装、测试收集和 API 启动均无需前端目录或前端依赖。
- [x] 验证路由分组、匿名例外、内部签名、未知路径及文档入口冲突。确认 HTTP 包改名未误改内部签名分组和业务 Agent 路由。

**1A 已实施并完成独立复核。** 对照 `f3d8716` 加阶段 0 的架构测试，验收对象为本批工作区。
工程入口见[后端说明](../../backend/README.md)，部署见[仓库说明](../../README.md#docker-compose)。
工程搬迁保留原 11 张表和 DTO。运行命令以 `backend/` 为根，仍使用 `APP_ENV` 选择 TOML。
Celery 注册标识随模块改为 `app.tasks.*`，生产者、Worker 与 Beat 使用同版代码和隔离队列。
根目录未提交的本地配置保留原处，后端配置使用提交基线。没有迁移开发者的运行凭据。

| 检查 | 实测结果与限制 |
| --- | --- |
| 文件与入口 | 合成文件在同仓及独立 Git 仓库均正确忽略，两类模板可跟踪。核对旧版文件去向、四份 TOML 解析内容、依赖清单、锁文件与版本文件。`uv sync --offline --locked --group dev` 在后端独立安装。`./scripts/backend run` 和后端目录的 `uv run` 均使用后端虚拟环境 |
| 隔离回归 | Python 3.14.7、uv 0.13.15，隔离副本使用测试 TOML 与合成凭据。第 6.1 节的收集和离线选择在迁移前为 1,194 项、1,162 通过，迁移后为 1,200 项、1,168 通过，均排除 32 项集成测试。新增 6 项覆盖旧导入根与容器启动参数。两套 OpenAPI 排序后逐字节一致，分别 22、28 条路径 |
| 无配置与夹具 | `python -m pytest -q tests/architecture` 通过 28 项。全量收集和离线命令仍因阶段 0 的相同 6 个模块退出 2，归 1B。临时示例夹具探针单独运行 1 项、与事务及 Agent 恢复联合运行 19 项通过 |
| PostgreSQL | `python -m pytest tests/orm/test_migrations_integration.py --run-postgresql-migrations -q` 在本机一次性 PostgreSQL 17 容器通过 11 项。首轮发现日志夹具延长了用例替身的生命周期，调整为独立作用域后，数据库释放和版本检查均通过 |
| Compose 直连复验 | 本机 Docker Desktop 隔离项目。编排模板、未指定地址与端口的配置均解析为 `127.0.0.1:8000`，显式覆盖解析为 `127.0.0.2:8123`。实际运行的 A、B 分别绑定回环地址的 8000、8001，均只发布 API 端口，TCP 健康，非 root、两个只读挂载、单 Worker 和 `local` 参数符合预期 |
| 常规质量 | 全量 Ruff lint 通过。按路径归一并忽略行号移动后，mypy 仍为 61 个文件的 475 项既有诊断。Ruff format 与 Black 待格式化集合仍为 40、63 个文件，未扩大范围 |

**直连复验。** 在专用 Docker 网络中新建 PostgreSQL 17 和 Redis 7.4，用合成配置执行一次 Alembic 升级。
两个独立 Compose 项目共用该网络内的测试资源，只有测试覆盖文件指定此网络。两端 OpenAPI 内容一致，均有 22 条路径。
A 注册并登录，B 持同一令牌查到相同用户 ID 并登出，A 再查询返回未授权业务码 `40001`。
停止 A 时日志记录关闭完成，B 的 OpenAPI 仍返回 200，重启 A 后原端口恢复访问。
此次未验证带在途请求的退出、SSE 恢复、实际日志轮转或应用级就绪检查。当时仅核对用户 ID，资料字段另见 1B。

直连修订后复跑架构测试 28 项通过，隔离离线回归 1,168 项通过、32 项排除。独立复核检查了部署文件、
端口默认值与覆盖值、文档和计划，未发现阻塞问题。按反馈补充测试参数文件的显式选择与旧入口端口占用检查。

**历史记录。** 1A 首版曾由 HAProxy 发布端口，在隔离 SQLite 配置中验证过 OpenAPI 访问。
当时的独立审查处理了来源头信任和超时两项问题，测试包含模拟上游延迟 124 秒返回 200。
按后续决定已移除该服务、镜像引用、配置、专用网络和信任参数。上述结果仅对应旧版，不作为直连验收证据。

#### 1B　精简核心应用

- [x] 合并核心登录与用户 DTO，按第 2.4 节让 `/v1/auth/me` 返回当前有效用户的真实公开资料，验证字段、归属与错误信封。
- [x] 先在单实例上用真实认证 Service、隔离数据库和缓存完成双用户回归。用测试夹具更新资料，覆盖令牌失效及用户删除。阶段 6 再通过两个不同端口跨实例复测。
- [x] 解除[服务包](../../backend/app/services/__init__.py)、[缓存包](../../backend/app/cache/__init__.py)和测试工厂（现见[依赖隔离回归](../../backend/tests/test_dependency_factories.py)）的无关导入。分别导入认证路由与服务，均不加载 RAG、Milvus 或示例。
- [x] 分离任务声明和调度装配，清理收集阶段的配置读取与日志初始化。无真实配置时通过定义模块导入、收集和离线回归，保留实际启动缺配置时明确失败的反例。
- [x] 将依赖具体示例的认证断言与通用分组测试分开。内部签名用测试专用路由验证，避免核心测试依赖 RAG。

**1B 已实施并完成独立复核。** 验收对象为 `f3d8716` 上叠加阶段 0、1A、1B 的工作区，
与 1A 结束时的后端副本对照。Python 3.14.7，使用锁定的 dev 组，新增 `asyncpg-stubs` 用于检查驱动异常类型。
运行配置仍按 `APP_ENV` 选择。示例 DTO 在阶段 4 随所属业务处理。

- **认证。** 删除 `AuthUserDTO` 和 `UserLoginDTO`。登录和令牌校验走主库，后者校验元数据及列表成员后读取有效用户。
  [会话回归](../../backend/tests/api/test_auth_sessions.py)使用真实 Service、DAO、内存 SQLite 和 Redis 命令替身，
  覆盖身份归属、资料更新、多会话、用户缺失与软删除、拒绝副本读、依赖故障和公开字段。
- **真实服务。** 临时副本使用合成配置和随机回环端口。对新建 PostgreSQL 17 执行 `alembic upgrade head`，
  启动单 Worker 的 `uvicorn entrypoints.api:app` 和隔离 Redis 7.4。OpenAPI 有 22 条路径。
  两人分别注册并登录产生四个会话，夹具更新用户名和手机后立刻可见，传入对方 ID 无效。登出只撤销当前会话，
  验证 180 秒测试 TTL 并缩短其中一枚令牌的 TTL 触发实际过期。软删除后旧令牌访问当前用户和 Hello World 均为
  `40001`。分别停止数据库和缓存后查询均为 `50300`。双端口资料复测留到阶段 6。
- **装配。** [冷导入与启动反例](../../backend/tests/architecture/test_import_isolation.py) 7 项通过，
  认证路由与服务分别导入均未加载 RAG、Milvus 或示例。缺少环境选择时 API、Celery 入口明确失败。
  Worker、Beat 的 CLI 装配使用合成配置，另以真实单进程 Worker 和隔离 Redis 运行
  [投递测试](../../backend/examples/apps/celery_tasks/tests/test_celery_tasks_integration.py)中的 `test_celery_client_submit` 和
  `test_number_sum_async_execution`，两项通过，无跳过。未运行持续调度的 Beat。
- **无配置回归。** 按第 6.1 节在无运行文件的副本执行，监测配置读取、网络和初始化调用。
  分别收集认证 30 项、任务 63 项，全量收集 1,212 项，无真实配置读取、日志初始化或 Celery 运行入口导入。
  `pytest -m "not integration"` 通过 1,180 项，排除 32 项。单独导入向量协议仍会加载 Milvus，归阶段 2。
- **静态检查。** `ruff check .` 通过。与 1A 相比，`mypy .` 从 475 个错误降至 471 个，按文件与诊断比对无新增。
  Ruff 格式检查和 Black 分别仍报告 40、63 个文件，两份待格式化清单均未增加。未批量重排其他文件。
- **独立复核。** 首轮在独立副本禁用运行配置、网络、RAG、Milvus 和 Celery 运行入口，认证与任务测试 40 项通过。
  按建议更新导入链、资料来源、Redis 命令要求及索引残留风险。另将工厂清理改为在测试结束时显式调用，
  配置缓存单独重置。补充驱动连接异常用例后，最终独立复验 41 项通过，并验证用户和认证服务工厂清理后均重建实例。
  两轮均未发现阻塞问题。

### 阶段 2　公共基础库解耦

- [x] 在 `backend/pkg/config_loader/` 准备固定文件读取、模型注入与脱敏校验，独立测试通过后交给阶段 3 接入。
- [x] 形成各包最小依赖清单，核对第 4.2 节的安装组合，解除向量协议、存储注册等公共入口对未选 SDK 的强制导入。
- [x] 逐项完成第 4.1 节的独立使用验证，覆盖缺依赖、选择单一后端和资源释放。
- [x] 用仅含所测 `backend/pkg/` 模块及必要依赖的最小消费者验证关键包，记录依赖组合和可运行示例。

**阶段 2 已实施并完成独立复核，当时累计完成 22/53 项。** 对照 `f3d8716` 上叠加阶段 0、1A 和 1B 的未提交工作区。
按 `backend/` 内 Git 可见文件相对路径排序、逐文件计算 SHA-256 后对清单再取 SHA-256，
起点为 `339743391ccc9fe92ca07856f7e5ea5325b10754ce4a9caa944f23958c582614`，
本阶段后端为 `21e2b60cb3e94c8dd630c2d71553018de1502b0e278c549961fc75d104153d1a`。
基础库说明（`b0f85dd:backend/pkg/README.md`）列出直接依赖、同仓依赖、最小操作与资源所有权。

- **配置。** 固定文件加载器（`b0f85dd:backend/pkg/config_loader/fixed.py`）只接受显式绝对应用根和模型，
  TOML 与扁平密钥各读取一次。拒绝额外来源、重复键、畸形行、字段错放和模型错误，异常不包含原始输入。
  独立用例（`b0f85dd:backend/tests/pkg/test_fixed_settings.py`）覆盖冲突环境、缺失或不可读文件、插值字面量和跨组校验失败。
  应用仍使用原有 `APP_ENV` 入口，方案 C 切换与专属模型留到阶段 3。
- **最小消费者。** Python 3.14.7、uv 0.13.15。从 `backend/` 的工程副本运行
  `uv run --no-sync --group dev python tests/pkg/test_consumers.py`。按安装清单（`b0f85dd:backend/tests/pkg/test_consumers.py`）
  在独立环境只复制目标包及必要同仓包，按锁文件版本约束安装。32 个场景覆盖 25 个子包，全部通过。
  预热缓存后设置 `UV_OFFLINE=1` 重跑。子进程无应用、示例和夹具，监测配置文件和 Python socket 调用。
  验证未选 SDK 不可发现、选择缺失实现时明确失败，以及自建连接与注入连接的关闭责任。
- **行为边界。** 运行示例（`b0f85dd:backend/tests/pkg/consumer.py`）执行 SearchHit JSON 往返、无模型工具调用和结束、
  SQLite 提交与回滚、日志输出和移除、工具 JSON 往返。阿里云和 S3 分开安装真实 SDK 并本地签名。
  Milvus 使用真实后端和替身客户端，检查关闭、初始化失败和最终停用。OpenAI、Embedding 和微信使用模拟 HTTP，
  Redis 使用命令替身，Celery 只创建内存 broker 配置。未调用真实远端服务，未验证部署或任务消费。
- **第 4.2 节核对。** `llm` 需 OpenAI，`vector` 的 Milvus 实现可独立安装，使用 OpenAI 向量化时还需模型客户端。
  `ai` 需组合两者，`storage` 建议按阿里云和 S3 分开。微信需要 HTTPX2 及日志，身份资料本身只需标准库。
  `celery` 客户端需要 Celery、AnyIO 与日志，实际任务还要对应 broker 和调度依赖。
  [当前应用装配](../../backend/app/main.py)仍注册 Agent、RAG 和任务路由，
  [向量映射](../../backend/examples/apps/ai_assistant/rag/repositories/chunk_vector.py)仍选择 Milvus。默认安装和 dev 仍共享完整工程依赖，
  阶段 4 迁出示例后由阶段 5 固化并验证组合，未修改项目依赖或锁文件。
- **第 6.1 节回归。** 无运行凭据或环境选择的独立副本保留版本化测试 TOML，使用锁定 dev 环境。
  1B 起点复测收集 1,212 项，离线 1,180 通过、32 排除。阶段 2 冷导入与启动反例 7 项通过，
  向量协议不再导入 Milvus。分别收集 `tests/api/test_*auth*.py tests/services/test_auth_wechat.py` 30 项、
  `tests/tasks tests/celery` 63 项。全量收集 1,268 项，离线 1,236 通过、32 排除。
  先执行 `uv sync --locked --group dev`，随后用 `uv run --no-sync --group dev` 运行第 6.1 节的选择范围。
  收集和离线测试由审计脚本调用 `pytest.main`，清空继承环境并监测源工作区访问、运行文件和 Python 层外连，
  未记录违规。审计不覆盖所有原生库和孙进程。仓库根 `./scripts/backend run` 与后端 `uv run` 的工作目录及解释器环境一致。
- **静态检查。** `ruff check .` 通过。`mypy --no-incremental .` 报告 60 个文件的 470 项错误。
  与 1B 的 471 项逐文件去掉行号比对，仅减少超时测试直接导入 pymilvus 的缺类型声明诊断。
  Ruff 格式检查和 Black 分别从 40、63 个待格式化文件降至 39、62 个，仅移除 `pkg/oss/__init__.py`。
  既有类型和格式问题仍未清零。
- **独立只读复核。** 首轮复现 TOML 别名覆盖凭据、嵌套模型忽略未知键和 SDK 自动读取父目录 `.env`。
  修订中又复现了类型别名隐藏环境来源，以及重复执行后置校验。固定加载器现校验来源和模型声明，
  仅构造一次。Milvus 入口仅在导入期间禁用自动读取并恢复原值。合成 `.env` 与缺 SDK 反例均通过。
  独立复验相关测试 56 项通过，另核对 90 个公开导出及自定义存储优先级。首次选择 Milvus 应在并发启动前完成，
  外部代码提前直接导入 SDK 不受该入口保护。
- **微信日志复核。** 普通 HTTP 请求日志已移除查询参数，微信失败不向调用方转发远端错误正文。
  独立复验相关测试 31 项通过，模拟业务拒绝、连接异常、HTTP 502、非法 JSON 和 URL 内嵌查询参数，
  未发现合成敏感标记泄露或未关闭传输。第三方 HTTPX2 日志、代理、流式和下载链路不在本项保证内。
  最终独立复核未发现阻塞项。

### 阶段 3　切换方案 C，统一应用装配与数据边界

- [x] 完成显式应用工厂及各自的 Settings 组合。验证同进程顺序重建、初始化中途失败清理和独立进程并发运行。
- [x] 将 API、Worker、Beat、在线迁移与业务 CLI 接入同一加载入口。移除应用环境选择器和四套配置的维护要求，按第 3.4 节保护本地文件。离线 SQL 导出和迁移图检查不要求运行配置。
- [x] 将部署参数收敛到 `BACKEND_CONFIG_DIR`，实现第 3.4 节的部署和在线迁移共用预检，连同 Compose、只读挂载、模板、说明和工程约束一起切换。
- [x] 实现独立于 Settings 的引导日志，走真实 Uvicorn 日志入口验证仅有目标应用配置时可启动，启动失败与退出均不回读核心配置。
- [x] 验证结构化日志、Trace ID 关联和退出刷新。实现第 3.5 节存活与就绪接口，替换仅检查 TCP 的健康检查，直连验证依赖故障、恢复、最小输出和优雅退出。
- [x] 改写[环境冲突测试](../../backend/tests/config/test_config.py)和[配置隔离测试](../../backend/tests/test_settings_isolation.py)，使用独立临时应用根，验证残留变量、父目录文件、旧文件名与不同工作目录均不改变实际配置。
- [x] 调整[迁移测试](../../backend/tests/orm/test_migrations_integration.py)和[模型集成测试](../../backend/examples/apps/ai_assistant/tests/test_live_provider.py)，移除按环境拼接文件名及直接调用旧选择器的逻辑。普通回归不得读取开发者凭据。
- [x] 建立应用级 Redis 隔离和独立队列配置。通过第 3.2 节跨应用拒绝与同应用协作两组测试。
- [x] 确定各应用的模型清单、独立迁移目录和版本预检入口。用测试应用验证错误版本在接收请求或消费消息前被拒绝。
- [x] 完成核心模板和示例配置共用规则。用合成凭据逐一校验模板、缺失文件、未知键、缺少必填项、错放凭据和脱敏，复查新增路径受 1A 规则保护。

**阶段 3 已实施并完成独立复核，当时累计完成 32/53 项。** 以 `f3d8716` 上阶段 2 未提交工作区为起点，已按上一节的摘要核对。
本阶段后端文件清单 SHA-256 为 `cbb86fd347ed8406d0c56a74966404b1b5b19fda4eb5c584d522fa6e7af26192`。
核心只注册四个认证接口及匿名健康探针。业务示例保留原模块与测试，完整 HTTP 入口及 DTO 迁出留给阶段 4。
为实际验证版本不匹配，已从旧结构拆出四套可执行的候选历史。各自使用独立空库，阶段 4 按示例需求调整，
阶段 5 统一审阅后再确定正式基线。旧库不在升级范围内。

- **配置和入口。** [加载入口](../../backend/app/config.py)及[模板测试](../../backend/tests/config/test_config.py)
  覆盖核心、HTTP、任务、身份、AI 五个根。移除四环境选择、配置回显和双路径部署。显式托管配置生命周期，
  校验来源、身份、跨组约束和解密。模型客户端超时由上层显式传入。离线 SQL 与迁移图不读取运行文件。
- **资源隔离。** [真实进程测试](../../backend/tests/orm/test_application_integration.py)覆盖顺序创建、初始化失败清理、
  签名与追踪重建、共享 Redis 的跨应用拒绝、同应用协作、过期参数和按所有者释放锁。
  会话仍分步写入，校验要求元数据和列表同时命中。自然过期或部分失败可能留下不再有效的索引，
  详见[会话说明](../../docs/auth/auth_module_guide.md#redis-会话)。命名空间无法代替访问控制。
- **版本与队列。** 使用一次性 PostgreSQL 17 和 Redis 7.4。未迁移的 API 拒绝启动。
  Worker 连接核心历史时在消费前退出，队列哨兵仍在。连接任务历史后真实 solo Worker 计算 2 + 3，
  结果 5 写入独立结果库，另一命名空间的同名队列保持不变。Beat 仅核对 CLI 装配，未持续调度。
- **部署。** [仓库部署脚本](../../scripts/deploy)共用[发布预检](../../backend/entrypoints/deploy.py)，检查独立清单、
  两份摘要、最终展开路径、资源目标和运行用户权限。核心 Compose 仅发布一个 API 端口。
  真实合成发布在 Docker Desktop 上完成检查、迁移与启动，运行用户为 `10001:10001`，两份挂载只读，
  健康检查通过。停止主库后存活仍为 200，就绪为 503。独立 Uvicorn 验证暂停 Redis 后失败、恢复后重新就绪。
  最终镜像检查不含核心运行文件、测试和示例。实际进程按 SIGTERM 关闭，解析 41 行 JSON，
  请求日志具备 Trace ID、应用名和环境，退出完成事件仅一次，未见合成凭据或完整连接串。
  本批未验证真实模型、微信、外部部署、压缩轮转、在途流式请求收尾或完整示例业务。

**复现与证据。** Python 3.14.7、uv 0.13.15，使用阶段 2 同一锁文件及 dev 环境。
临时工作副本仅包含 Git 可见工程文件，源工程的虚拟环境仅供解释器和依赖使用。
从副本 `backend/` 运行 `uv run --no-sync --group dev`，后接以下命令。

| 检查 | 实测结果 |
| --- | --- |
| `python -m pytest -q tests/architecture` | 53 项通过。冷导入、缺配置启动和集成凭据收集反例另跑 8 项通过。普通收集不查询模型密钥、测试 Redis 地址或 Milvus URI |
| 第 6.1 节无配置收集与离线测试 | 先分别收集认证 30 项、任务 63 项。全量收集 1,300 项，离线 1,261 通过、排除 39 项。清空继承环境，通过审计脚本调用相同参数的 `pytest.main`，未发现开发者运行文件读取或主进程 Python socket 外连。该钩子不覆盖所有原生库和子进程 |
| `python -m pytest -q tests/orm --run-postgresql-migrations -m integration` | 18 项通过，无跳过。其中四套候选历史分别验证全新 PostgreSQL、重复升级、结构比较与版本边界。HTTP 示例另外复用核心历史。真实 Uvicorn 启动至退出的文件审计只观察到所属应用的两次运行文件打开，示例配置损坏时不回退 |
| `ruff check .`、`mypy --no-incremental .`、`ruff format --check .`、`black --check .` | Ruff lint 通过。对照阶段 2 副本，mypy 从 470 降到 436 项，仍涉及 59 个文件。Ruff 格式待处理 39 个文件，Black 从 62 降到 58 个。去掉行号后未新增诊断或待格式化路径 |

**文件与部署反例。** 同仓及独立后端的临时 Git 仓库各验证 5 个应用根、15 个忽略路径和 10 个可跟踪模板。
Docker Compose v5.8.1，回环地址及专用项目。从仓库根执行 `./scripts/deploy check`、`migrate`、`up`，
各自带 `--release` 和 `--env-file` 指向隔离发布清单与编排文件。空缺及空值目录被拒绝，
同名 shell 覆盖不改变目标，凭据摘要不匹配时三个操作均失败，未启动业务容器。
[发布反例](../../backend/tests/architecture/test_release.py)另测同文件、越界、目录、权限、挂载及目标错配。
本轮容器、项目网络和临时发布目录均按本次创建范围清理。

**独立只读审查。** 首轮发现 5 项问题，修订后独立复验 271 项相关离线测试通过，未发现剩余阻塞项。

- PostgreSQL 连接字段为空时可能由驱动从环境补齐。拒绝空主机、用户名、无效端口及空有效密码，验证主从库实际驱动参数。
- 静态访问规则可能忽略未知字段或延迟到启动后才失败。移入严格配置模型，Redis 动态规则仍保留原有兼容性。
- 向量仓库曾固定使用 1,024 维。现将模型配置维度传至集合，复验 768 维输入。
- 将三个集成凭据变量的读取推迟到对应 fixture 执行，补充无凭据收集测试。
- 容器入口显式开启 lifespan，拒绝覆盖生命周期、环境文件与日志配置。排除通过关闭 lifespan 绕过版本预检的路径。

### 阶段 4　将示例业务迁入 `backend/examples/` 并简化各自模型

- [x] **4A** 完成 HTTP 与身份示例。验证微信模拟登录、并发首登只创建一份关联，以及核心不配置微信也能登录。
- [x] **4B** 完成异步任务示例及 DTO 简化。提供独立 Worker、Beat 和 API 入口，验证状态表、任务路由、调度与幂等结果。
- [x] 拆开 Celery 集成测试的环境预检与业务断言。用错误结果和等待超时分别验证测试会失败，按第 6.3 节补齐端到端用例。
- [x] **4C** 完成 AI 助手及 DTO 简化。分别验证普通应答、SSE、受管理运行、工具确认和检索证据边界。
- [x] 为 4A 的 HTTP 示例和 4C 的 AI 助手各交付独立流式入口、合成场景及可重复的断连测试，记录首事件、心跳、取消和恢复的预期行为。
- [x] 每个完整示例交付自己的 `configs/app.example.toml` 和 `.secrets.example`，从独立临时应用根启动。清理示例代码和说明中对 `APP_ENV` 及应用 `.env` 的依赖。
- [x] 每批同时交付所属模型、可从空库执行的候选迁移、独立测试和 README。验证默认路由、任务、调度、模型与公共工厂均不再引用示例。
- [x] 在排除 `backend/examples/` 的副本中运行核心测试。在完整副本按第 2.3 节执行单用例、单示例与联合测试，比较各应用表集合和身份隔离结果。

**4A 已实施并完成独立复核，当时累计 33/53 项。** 以 `f3d8716` 上的阶段 3 未提交工作区为起点，
已核对上节摘要。按相同算法计算的本批后端清单 SHA-256 为
`b1fc517baa7034bf8f1a822465eead6b1ed194246f7ca4ca8dce747d510c10ba`。
[HTTP 示例](../../backend/examples/api/README.md)复用核心历史，单独注册受保护的 Hello World、匿名实验与合成 SSE。
[身份示例](../../backend/examples/apps/identity_provider/README.md)独立拥有微信配置、路由、服务、DAO、表清单和候选历史。
核心只接收已验证的本地用户签发会话。身份示例默认模拟，真实微信未调用。
跨批次的流式、配置、模型和联合验收项保留未勾选，待 4B、4C 补齐相应范围。

**4A 验收。** Python 3.14.7、uv 0.13.15。完整副本和排除 `examples/` 的副本仅复制 Git 可见工程文件，
复用已安装的锁定 dev 环境。以下命令以副本的 `backend/` 为根，使用 `uv run --no-sync --group dev`。
[示例索引](../../backend/examples/README.md)给出启动说明和测试入口。

| 检查 | 实测结果与范围 |
| --- | --- |
| 独立与联合执行 | 单跑 `tests/services/test_agent_execution.py::test_resume_completes_run_and_replays_same_request_key` 通过。用 `python -m pytest -m "not integration"` 单跑 `examples/api` 和 `examples/apps/identity_provider` 分别通过 11、24 项。再按身份、HTTP、Agent 执行、核心会话的顺序联合运行，62 项通过，3 项集成排除 |
| 无配置回归 | 按第 6.1 节的选择范围经审计脚本调用 pytest。完整副本收集 1,320 项，离线 1,277 通过、43 排除。精简副本收集 1,274 项，离线 1,234 通过、40 排除。两者均未观测到工作区运行文件读取或主进程 Python socket 外连。首次精简回归发现 8 个测试依赖示例文件，已将相应模板、CLI 和迁移断言移至示例侧，完整回归继续执行 |
| 真服务 | `python -m pytest -q -m integration --run-postgresql-migrations tests/orm examples/api examples/apps/identity_provider` 在本机一次性 PostgreSQL 17、Redis 7.4 和真实 Uvicorn 下 22 项通过，无跳过。另从无示例副本执行核心注册、密码登录、查询与登出，1 项通过。未迁移数据库的启动拒绝测试曾一次未匹配预期诊断，原因未确定。随后加强宿主机端口查询探测，单跑和整组复验均通过，保留原断言 |
| 质量 | `ruff check .` 通过。按文件及诊断去掉行号对比，`mypy --no-incremental .` 从 436 降为 431 项，涉及 57 个文件。Ruff 格式和 Black 分别由 39、58 降至 38、56 个文件，均未新增待处理路径。未修改依赖与锁文件 |

- **身份。** [并发首登](../../backend/examples/apps/identity_provider/tests/test_identity_app.py)使用屏障让两个真实事务均查无映射后再写入。
  唯一约束冲突恢复一次，最终一个用户、一份关联、两个独立有效会话。授权拒绝、未知码与 OpenID 不一致均不创建用户、
  映射或会话。同昵称不同 OpenID 不合并，同名本地密码账号仍能登录。核心仅有用户表，身份应用另有外部身份表。
  模拟连接与真实微信连接按独立标识隔离，真实提供方的网络边界使用模拟 HTTP 传输验证。
- **HTTP。** 登录前及登出后 Hello World 均返回 40001，登录后返回 20000，匿名分组无绕过路径。
  [真实流式测试](../../backend/examples/api/tests/test_live_http.py)单跑观测到首事件约 2 毫秒、8 次心跳间隔约 250 至 252 毫秒、
  末事件约 2.007 秒。另验证单块超时 40800、客户端断开、服务收到终止信号后超过 1 秒测试预算取消及生成器退出。
  合成流无持久化，重连从头开始。未验证 Compose 多副本、AI 运行恢复或生产时延。
- **独立审查。** 首轮发现两项中优先级问题。真实微信提供方原将连接失败、限流和 5xx 归为授权失败，
  已区分暂不可用 50300 与授权拒绝 40000。集成夹具原依赖模板端口写法，已整体注入隔离连接、核对解析值和模拟模式，
  并处理 Redis 尚未就绪时探测返回非零的情况。独立复验 276 项离线测试及 14 种模拟上游失败场景，
  另核对取消、配置反例和离线迁移，未发现剩余阻塞项。一次性容器及临时副本均按本轮创建范围清理。

**4B 已实施并完成独立复核，当时累计 35/53 项。** 在 `f3d8716` 的未提交工作区核对 4A 的文件清单摘要与验收记录后继续。
本批后端 426 个 Git 可见文件，沿用相对路径含 `./` 的清单算法，SHA-256 为
`ca592bea5544f7338ca0f404517a598bcd3afe4d413dd6466eb253645f73e9ac`。

[异步任务示例](../../backend/examples/apps/celery_tasks/README.md)独立拥有受保护的 API、配置、任务声明、Worker、Beat、
APScheduler 演示、DAO、状态机和模型。复用阶段 3 的 `celery_tasks_0001` 候选历史，仅含用户和任务记录，
未改写 revision。保留 `app.tasks.*` 消息名，按新模块路径发现任务。每 15 分钟的加法由 Beat 显式指定
`cron_queue`，原先以调度条目名匹配任务的规则无法生效。Service 直接返回公开 Schema，统一取记录的
`task_id`。核心不装配任务，任务生产者随示例 lifespan 关闭。

**验证环境。** Python 3.14.7、uv 0.13.15。按第 6.1 节从 Git 可见文件制作完整和无示例副本，
复用锁定 dev 环境。下列命令在副本 `backend/` 以 `uv run --no-sync --group dev` 运行。
仓库根 `./scripts/backend run` 核对了工程目录和 Python 版本，Worker 脚本通过 `bash -n`。

| 检查 | 实测结果 |
| --- | --- |
| 冷导入、收集与离线回归 | 在清空继承环境的进程先导入认证、任务定义，再用审计脚本调用 pytest。认证收集 27 项、任务 130 项。完整副本收集 1,335 项，离线 1,290 通过、45 排除。无示例副本收集 1,159 项，离线 1,130 通过、29 排除。主进程 Python 审计未见工作区运行文件读取或 socket 外连，不覆盖全部原生库和子进程 |
| 独立与联合 | 单跑第 2.3 节的 Agent 恢复用例通过。任务示例离线 117 项通过，与身份、HTTP、Agent 执行和核心认证会话联合 179 项通过。任务表清单为 `user`、`celery_task_record`，核心仅 `user` |
| 实际服务 | 本机 Docker Unix socket、临时 PostgreSQL 17、Redis 7.4 的三个独立逻辑库、真实 Uvicorn 和 solo Worker。复核前 `python -m pytest examples/apps/celery_tasks tests/orm -m integration --run-postgresql-migrations` 32 项通过。修正后重跑任务目录 13 项通过，含空库升级、重复升级和结构比较。无示例副本另跑核心注册、登录、查询与登出 1 项通过 |
| 静态检查 | `ruff check .` 通过。`mypy --no-incremental .` 从 431 降至 425 项错误，涉及 55 个文件，含 Celery CLI 类型声明与 AMQP 属性。Ruff 格式和 Black 仍分别有 37、54 个文件待处理，原为 38、56。对照迁移路径并去掉行号后无新增诊断或格式问题。未更改依赖和锁文件 |

**第 6.3 节。** [真实投递](../../backend/examples/apps/celery_tasks/tests/test_delivery.py)以记录 ID 关联 HTTP、
PostgreSQL、broker 消息、Worker、结果库和模拟副作用文件。测试副本使用屏障控制时序。

- 版本不符的 Worker 非零退出，原消息仍在队列，记录为 `QUEUED` 且执行次数为 0。恢复匹配历史后投递同一消息两次，
  观察到两次接收、一次领取、一次模拟操作，7 + 11 的结果为 18。延后确认时，创建响应保留已完成的 `SUCCEEDED`。
  同用户同键重放不再发布，载荷冲突返回 40900。另一用户同键可创建独立记录，跨用户查询与取消返回 40004。
- 排队重复取消后执行 0 次。运行中取消经 `CANCELLING` 进入 `CANCELLED`，没有模拟操作。
  关闭门禁后取消与完成后取消均返回 40901。模拟执行异常写入 `FAILED`，查询不含原异常。
- 模拟操作已记录后终止本轮业务 Worker，维护 Worker 和唯一 Beat 继续运行。发布确认、排队、执行分别按
  3、4、31 秒测试期限收敛，前两者失败，执行结果未知的记录进入 `ORPHANED`。旧 token 无法写回，
  同键重放未重投。恢复业务 Worker 后能完成新任务，之前的超时消息均未产生额外操作。
- [集成测试](../../backend/examples/apps/celery_tasks/tests/test_celery_tasks_integration.py)只在运行前检查环境。
  在两个临时副本分别修改 `test_number_sum_async_execution`，将预期 40 改为 41，以及设置 3 秒延迟、0.15 秒等待。
  前者断言 `40 == 41` 失败，后者抛出 `celery.exceptions.TimeoutError`，均为 1 failed、退出码 1，无跳过。
  首次整组运行发现旧结果析构退订拖延后续撤销，已在回收 Redis 前关闭订阅、清除旧引用，整组和负例复验通过。
  测试清理依赖锁定 Celery 的 Redis 消费者私有字段，升级时需复验。

**独立只读复核。** 三项问题均已修正。统一位置、关键字和混合参数的加法摘要，无法复原的自定义发布选项和队列在登记前拒绝。
缺字段和超长幂等键统一返回 40000。数据库异常保留 50000，隐藏 SQL 和驱动详情。独立复验 332 项离线测试通过，
另核对摘要、两类校验失败、数据库异常和延迟析构，未发现剩余阻塞项。

本批使用模拟外部操作，未验证真实邮件、第三方同步、prefork 强制时限、生产部署、最小安装或旧库升级。
已清理本轮临时副本、子进程与一次性容器。当时跨批次验收项继续保留，4C 尚未启动。

**4C 已实施并完成独立复核，阶段 4 完成，累计 40/53 项。** 以 `f3d8716` 上的未提交工作区为起点，
已核对 4B 摘要。按相同算法计算的 448 个后端 Git 可见文件清单 SHA-256 为
`60e1e8f4e5245c2620e5977f6e46b7697f1ed20e95a694824c9aa057f4703432`。

[AI 助手](../../backend/examples/apps/ai_assistant/README.md)独立装配订单、支付、Agent、RAG、确认缓存、
会话、审计及受管理运行。复用 `ai_assistant_0001` 候选历史，仅含用户与助手的七张表，未改写 revision。
配置、运行入口与应用测试由示例持有，核心不导入示例，通用 ReAct 与向量协议留在 `pkg/`。
去除同义 DTO，创建、打断、运行视图及内部检索评测直接使用响应模型。
执行现场、会话上下文与检索结果保留独立语义，公开输出不包含原始 checkpoint、租约或内部证据正文。
默认使用本地确定性模型、合成订单和内存材料。开票为 Redis 模拟回执，不向第三方发起操作。

**执行环境。** Python 3.14.7、uv 0.13.15。完整副本与排除 `examples/` 的副本仅带 Git 可见文件，
复用锁定 dev 环境。在各自的 `backend/` 下用 `uv run --no-sync --group dev` 运行，仓库根
`./scripts/backend run` 核对目录和解释器。第 6.1 节的收集和离线回归由审计脚本调用相同参数的 pytest。

| 检查 | 实测结果 |
| --- | --- |
| 冷导入和离线回归 | 认证收集 27 项、任务 130 项。完整副本收集 1,342 项，离线 1,293 通过、49 排除。无示例副本收集 1,024 项，离线 1,000 通过、24 排除。清空继承环境，冷导入认证、业务路由、服务与任务定义，未发现主进程 Python 层读取开发者运行文件或 socket 外连。该审计不覆盖全部原生库与子进程 |
| 夹具与表清单 | 单跑 `examples/apps/ai_assistant/tests/test_agent_execution.py::test_resume_completes_run_and_replays_same_request_key` 通过。助手离线 133 项通过，按助手、身份、HTTP、任务和核心认证会话的顺序联合 291 项通过、25 排除。SQLite 会话与主从夹具显式选择助手表，核心和示例的历史在独立空库核对 |
| 真实服务 | 本机 Docker Unix socket，一次性 PostgreSQL 17、Redis 7.4、Milvus 2.6.7、真实 Uvicorn。复核前按助手 README 的集成命令追加 `tests/orm examples/api examples/apps/identity_provider`，26 项通过。复核后按 README 单跑助手集成 5 项通过，无跳过。排除四项需外部凭据的真实供应商测试。无示例副本另跑核心注册、登录、查询与登出 1 项通过 |
| 质量 | `ruff check .` 通过。对照 4B，`mypy --no-incremental .` 从 425 降为 374 项，涉及 51 个文件。Ruff 格式与 Black 仍有 37、54 个文件待处理。归一化迁移文件名、类型名和行号后，未发现新增诊断或待格式化文件。依赖和锁文件未改 |

**流式与恢复。** [真实 HTTP 测试](../../backend/examples/apps/ai_assistant/tests/test_live_assistant.py)启动同版 A、B 两个进程，
独立端口共享隔离数据库和缓存。普通对话、普通 SSE、支付咨询、开票准备及同键确认均通过。
受管理运行在 A 首次执行，复验观测到首事件约 38 毫秒，两个心跳约在 1.078、2.079 秒到达，
心跳周期在测试副本设为 1 秒。竞争恢复返回 40902，跨用户查询和恢复返回 40004。工具步骤提交后断开，
A 完成在途模型调用并停在 `final_ready`，记录 `client_cancelled`，未启动下一步工具。
关闭 A 后由 B 以新键恢复原 run，两个 attempt、一次开票准备、一个待确认 token、一条最终回答，执行权已释放。
首轮发现恢复终态时 revision 停在 4，已修复递增并避免在暂停时提前写入最终步骤。
HTTP 示例复测首事件约 1 毫秒，8 次心跳间隔约 251 毫秒，末事件约 2.011 秒，断连及停止清理通过。
时序只代表本机合成场景。

**权限与证据。** [PostgreSQL 争抢](../../backend/examples/apps/ai_assistant/tests/test_agent_managed_run.py)验证两个事务同时领取仅一方成功，
强制过期接管后旧执行者不能续租、提交、打断或覆盖新状态。Redis 复验跨应用拒绝、锁所有权及两个 token 竞争同一重试键。
[检索测试](../../backend/examples/apps/ai_assistant/tests/test_rag_service.py)覆盖空范围、无证据、错误引用、预算及后端失败。
普通请求使用本地用户，内部评测要求签名，只有显式请求才返回受控摘录。
[独立 Milvus](../../backend/examples/apps/ai_assistant/tests/test_milvus.py)实测写入三条合成片段后执行混合检索，
仅允许的订单片段进入回答，向量与回答使用替身。元数据 DAO 仍返回空映射，配置范围全用户共享，未提供文档级授权。

**独立只读 Review。** 五类问题均已修正。独立副本复验助手、装配、架构、配置、通用 Agent 和四个反例，
377 项通过，9 项集成排除，另做凭据与极小预算探针，未发现剩余阻塞项。

- 自动断连与慢消费在持锁后核对当次租约，用户主动打断保留原语义。
- 创建重试返回当前状态，恢复重放从同一份快照重建运行视图与确认信息。
- 过期且损坏的检查点先持久化 `recovery_required`，再向调用方返回 40904。
- 模型后续请求去掉确认 token 与开票参数，用户响应和恢复现场保留授权信息。模型调用审计隐藏原始输入。
- 订单和支付检索工具统一校验参数，按实际 JSON 匹配项裁剪证据，1 字符预算不再传递正文。

本批未调用真实供应商，未验证模型质量、生产数据、旧库迁移、最小安装、Compose 多副本、生产慢消费或部署退出预算。
本轮一次性容器、子进程和临时副本均已清理。阶段 5、6 保持待执行。


每批验证自身应用可运行后再推进下一批。此阶段可使用完整开发环境，不能据此宣称最小安装已经通过。

### 阶段 5　重建数据库与安装基线

- [x] 审阅各应用候选迁移，确定独立初始版本，逐库验证空库升级、重复升级、唯一 head、结构比较和错误目标拒绝，覆盖共享模型漂移。
- [x] 固化第 4.2 节的依赖组合，更新 `backend/pyproject.toml` 和 `backend/uv.lock`。每种组合在独立环境安装并完成相应使用验证。
- [x] 交付核心、HTTP 示例和 AI 助手的独立部署产物及覆盖配置，分别指定 API 直连端口。验证核心镜像不包含示例，所有镜像均无运行配置或凭据。
- [x] 对最终产物复测第 3.4 节三个场景。核对预检使用的是实际解析结果，验证合法字段但错误配对的发布在启动或写入前被拒绝。
- [x] 交付单实例与双端口隔离启动说明。核对默认绑定、自定义端口、共享业务资源、连接池预算、退出宽限与实际日志驱动，记录固定端口的扩容限制。
- [x] 用全新环境和隔离服务验证各应用可从自己的配置及空库启动，核心安装无需任何示例凭据和可选 SDK。

**5A 数据库基线已复核，当时累计 41/53 项。** 从 `f3d8716` 上的未提交工作区接续，已核对 4C 摘要。
按相同算法，本批后端文件清单 SHA-256 为 `5efea118ce8de1d87302771e3baa6cc0e22cbd634007da6c5b21244296ca4545`。
[基线与回退说明](../../docs/development/database_migrations.md#初始版本)确定四个初始版本，HTTP 应用复用核心历史。
保留原有 revision 及其 SQL，不重写既有结构，不接管旧库。复核表范围、逻辑引用、索引、状态机约束和回退顺序。
[在线迁移](../../backend/app/migration.py)先核对历史及默认 schema，拒绝未登记非空库和不属于本应用的版本。

- 仅复制 Git 可见文件，Python 3.14.7、uv 0.13.15，复用原锁定 dev 环境。在副本 `backend/` 执行
  `uv run --no-sync --group dev python -m pytest -q tests/orm --run-postgresql-migrations`，
  最终 115 项通过，无跳过。使用一次性 PostgreSQL 17 与 Redis 7.4。逐库检查空库、重复升级、唯一历史、回退及错误目标拒绝。
  另库通过 ORM 建表，比对列、约束、索引和注释，刻意向各自用户表添加索引后 `alembic check` 均能检测漂移。
- 首轮跨历史测试发现不同 Alembic 日志配置的错误输出位置不同，已同时检查 stdout 与 stderr，保留非零退出和无写入断言。
  独立复核复现空历史导出仅有事务且返回成功，补充在线与离线拒绝测试，保留首次自动生成入口。
  同时补查外部表，订正回退说明。独立复验 13 项离线用例、五个入口 SQL 及错误目标探针通过。

**5B 安装组合已复核，当时累计 42/53 项。** 接续 5A，后端文件清单 SHA-256 为
`0366d01c6f0289812e268ff0f3fbc710bf840c9557fbc697aa2b59cb2c6c1924`。
[安装说明](../../backend/README.md#1-安装依赖)和[组合检查](../../backend/tests/check_install.py)对应第 4.2 节。
用 uv 0.13.15 更新锁文件，仅本项目依赖关系变化，192 个条目没有版本变化。未修改工作区的虚拟环境。

- Python 3.14.7，15 份独立工程与虚拟环境。预热缓存后用 `uv sync --offline --locked` 分别选择默认、dev、
  llm、vector、ai、celery、identity、aliyun、s3、storage、chars、grpc、mcp、agentscope 和全量开发。
  首两份不含示例。14 个单独组合分别执行 `uv run --no-sync python tests/check_install.py <组合名>`，
  校验 SDK 分布及对应操作。默认仅装 50 个包，无模型、向量、任务和云存储 SDK。
  首次检查发现 Starlette TestClient 依赖 HTTPX，已显式加入 dev。检查器使用发行包元数据，避免测试目录被误认成 SDK。
- 各应用重新使用本机临时 PostgreSQL 17、Redis 7.4 和合成配置。外层 pytest 使用全量工具，临时测试驱动
  只将迁移及服务子进程的解释器改为对应纯运行时环境。默认组合核心注册登录与 HTTP 流式各 1 项，
  identity 模拟登录 1 项，ai 问答、工具与真实断连 2 项，celery 实际 Worker、Beat、取消与超时 2 项均通过。
  dev 单独执行 README 的核心离线选择 634 项通过，另测无示例核心登录 1 项通过。
- 全量安装使用 `--all-extras --group dev`，收集 1,345 项，离线 1,293 通过、52 排除。独立 Review 复现
  公共包说明只选 dev 时 8 项失败，已补齐全量命令。独立复验 123 项通过，并逐环境核对锁定版本及 SDK 边界。

**5C 首轮独立镜像与部署验收，当时累计 46/53 项。** 接续 5B，后端 456 个 Git 可见文件清单 SHA-256 为
`86490d719a01dc9af5b6c0b92cafa1ec78fd76035c1663b688acc3c3b12081e3`。
[核心 Dockerfile](../../backend/Dockerfile)、[HTTP Dockerfile](../../backend/Dockerfile.http) 与
[AI Dockerfile](../../backend/Dockerfile.ai) 分别交付三个镜像，[compose.yaml](../../compose.yaml) 配合
[HTTP 覆盖](../../compose.http.yaml)和[AI 覆盖](../../compose.ai.yaml)指定各应用入口、默认端口和只读挂载。
[部署脚本](../../scripts/deploy)通过 `--app core|http|ai` 选择应用配置模型、挂载目标和迁移历史。

- **镜像。** Docker 29.10.2、Compose v5.8.1。核心、HTTP 和 AI 镜像均以 `10001:10001` 运行，标签分别为
  `core`、`http`、`ai_assistant`。核心镜像不含 `/app/examples`；HTTP 只含 `examples/api`，AI 只含
  `examples/apps/ai_assistant`。除第三方依赖包自带文件外，镜像的 `/app` 无运行配置、凭据、`.env` 或项目
  测试文件；在临时构建上下文放入合成配置、凭据和测试标记后重建，标记均未进入镜像。核心和 HTTP 的
  `/app/.venv` 各有 50 个发行包，不含模型、向量、任务、云存储或测试工具；AI 为 66 个包，含 `httpx2`、
  `openai`、`pymilvus`。
- **实际部署。** 使用仓库外合成发布目录及隔离 PostgreSQL 17.12、Redis 7.4.12。三应用依次通过
  `./scripts/deploy check/migrate/up`。空库迁移后核心为 `user` + `alembic_version`（`core_0001`），
  HTTP 为 `user` + `alembic_version`（复用 `core_0001`），AI 为 8 张表（`ai_assistant_0001`）。容器只发布
  回环地址：核心 A/B 为 18000/18001，HTTP 和 AI 使用默认 8001/8004。两份挂载只读且容器内摘要与宿主机一致，
  `10001` 可读（配置 644、凭据 600）；`init` 为 true，退出超时分别为 45、45、360 秒；每容器一个 Uvicorn
  Worker；日志驱动为 `local` 且 `max-size=20m`、`max-file=5`、`compress=true`，未创建应用日志文件。
  核心 A 注册后 B 查询并登出，A 返回 40001；停止 A 后 B 仍就绪，重启 A 恢复原端口。HTTP 登录前 Hello World
  为 40001、登录后为 20000，校验接口通过；AI 确定性问答与检索回答通过。四个容器日志均为 JSON，正式日志带
  `app`、`environment` 和请求 `trace_id`，未出现合成密钥或数据库密码。
- **预检与反例。** 第 3.4 节三个场景在最终产物复测：合成目录逐项核对 Compose 解析、预检和实际挂载；
  目录变量缺失/为空、缺文件、越界符号链接、目录冒充文件、凭据权限过宽、同目录混入其他发布凭据（摘要不匹配
  与额外字段）、应用身份/数据库/Redis/端口/项目/镜像错配、环境文件端口或项目名错配及错误 `--app` 均在启动
  或写入前拒绝。合法字段但错误环境的发布执行 `migrate`/`up` 返回 1，目标库无表且项目无容器。预检消费
  `docker compose config --format json` 的实际展开结果，`migrate`/`up` 复用同一标准输入文档；shell 中冲突的
  `BACKEND_CONFIG_DIR`、`API_PORT`、`APP_ENV`、`APP_CONFIG_FILE`、`APP_SECRETS_FILE` 等不改变结果。
  省略 `API_HOST`/`API_PORT` 与清单 `host`/`port` 时，HTTP/AI 仍按默认 8001/8004 通过。
- **单实例与双端口。** [根 README](../../README.md#docker-compose)交付启动、清理、双实例直连与构建说明。
  默认绑定为 `127.0.0.1` 的 8000/8001/8004；固定端口不能使用 `--scale api=2`，双实例须使用独立项目名与端口。
  按代码核对的连接池上限为每 API 主库 10 + 20、只读库 20 + 30、Redis 20；双实例对应主库 60、只读库 100、
  Redis 40。
- **全新环境。** 无示例副本执行 `uv sync --offline --locked` 仅安装 50 个包，`tests/check_install.py core`
  通过，在空库完成迁移、Uvicorn 启动与注册、查询、登出；身份示例副本仅装 `identity` 额外依赖（53 包），
  完成空库迁移、模拟微信首登与拒绝授权；任务示例副本仅装 `celery` 额外依赖（67 包），迁移、API 与 solo
  Worker 共用同一临时配置根并设置冲突环境变量，提交 7 + 11 后状态为 `SUCCEEDED`、尝试 1 次，结果库写入 18；
  HTTP 与 AI 使用最终镜像和独立空库启动。以上进程均设置冲突的旧环境变量与双路径变量，只连接合成目标并使用
  各自应用根；核心与 HTTP 环境未安装可选 SDK。
- **质量。** `uv run --no-sync --all-extras --group dev python -m pytest -q -m "not integration"` 通过
  1,306 项、排除 52 项。`ruff check .` 通过；`mypy --no-incremental .` 仍为 51 个文件 374 项既有诊断，
  新增文件无诊断；Ruff 格式检查与 Black 仍分别有 37、54 个文件待处理，新增文件不在其中。未修改依赖与锁文件。

**5C 复核修复，累计仍为 46/53 项。** 本轮保留上面的历史部署记录。修复后后端 457 个 Git 可见文件清单
SHA-256 为 `69d57f54fe0290ca53a5fbca5b2efcbfc056021e212dc05d225576338e981f4d`。
验证使用临时副本、合成配置与回环端口。独立只读复核发现的 SSE 发送阻塞和 macOS socket 路径长度问题均已修复并复核。

- **退出与恢复。** 该版本的[助手生命周期](../../backend/examples/apps/ai_assistant/app.py)按实例停止接入、取消并等待在途 HTTP，
  所有请求共用取消宽限加 10 秒。超时记错并释放资源。SSE 各层在所属任务关闭生成器，阻塞发送反例修复前未及时关闭，
  修复后通过。[执行器测试](../../backend/examples/apps/ai_assistant/tests/test_agent_execution.py)用真实 Uvicorn 0.41.0
  `Server.shutdown()`、助手工厂、核心 lifespan、测试 SSE 路由及 SQLite。移除等待时关闭资源读到 running，
  修复后在关闭 RAG 前已为 interrupted，随后关闭模型、Redis、数据库和日志，恢复到 completed，模拟工具只调用一次。
  常规回归将 Uvicorn 等待设为 0 秒，另在副本以 30 秒复测。首次长测使用旧夹具的 30 秒续租和 30 秒租约，
  得到 recovery_required。该组合违反配置校验，改用 5 秒续租、30 秒租约和 70 秒取消宽限后通过。
  模型、工具及外部资源关闭为替身，未验证容器 SIGTERM、真实 SDK、跨进程恢复或最长宽限耗尽。
- **目标与装配。** [部署入口](../../backend/entrypoints/deploy.py)固定已核实的本地 Unix socket。真实 Docker CLI
  使用临时配置和 socket 验证显式主机、本地上下文、缺失上下文及远程上下文拒绝，仅操作本地上下文元数据。
  [部署回归](../../backend/tests/architecture/test_deploy.py)拦截 Docker 命令，实际运行探针 Python 代码与三个应用入口。
  正常模板通过，重新计算摘要后的文档路径冲突（`/health/ready`、`/v1/user/hello-world`、`/v1/rag/answer`）
  在 check、migrate、up 均被拦截。未重建镜像或重跑真实迁移、Compose 启停，首轮镜像记录仅适用于原摘要。
- **质量。** 副本内 `uv run --no-sync python -m pytest -q -m "not integration"` 通过 1,321 项，排除 52 项。
  Ruff 全量检查及本轮 7 个 Python 文件格式检查通过。mypy 全量检查仍报告 51 个文件 374 项错误。

**5C 修复后真实 Compose 部署与在途 SSE 复验通过，累计 46/53 项。** 本次补验沿用上节 457 个文件的摘要，
另逐一核对三份 Compose 文件及 `scripts/deploy`。使用本机 Docker 29.10.2、Compose v5.8.1、
PostgreSQL 17.12、Redis 7.4.12，独立项目、合成凭据、回环端口。重新构建核心镜像
`482943bf151f`、HTTP 镜像 `ba57202814b5`、AI 镜像 `d6d5bcc22775`（均为本地短 ID）。

- **部署。** 三应用分别用 `scripts/deploy` 执行 check、migrate、up。三个空库迁移后分别为
  `core_0001`、`core_0001`、`ai_assistant_0001`，含版本表共 2、2、9 张表。五个 API 实例健康，
  用户均为 `10001:10001`，两个文件挂载只读，日志为 JSON，Docker local 轮转参数为 20m、5 份、压缩。
  核心 A 登录、B 查询及登出后 A 返回 40001，A 停机期间 B 仍可登录和查询，A 原端口重启成功。
  HTTP 受保护示例匿名拒绝、登录放行，公开校验接口通过。AI 模拟实例支付咨询完成，检索回答返回一条引用。
- **真实 SIGTERM。** 另一 AI 实例使用 live 模式与真实 OpenAI SDK，模型端为同一隔离网络内的合成 Responses 服务。
  将隔离库的测试账号 ID 对齐示例订单 1001 的所有者。创建 order_support 运行，保持 resume/stream 连接，
  第一条开票工具步骤提交后，合成服务延迟第二次响应 38 秒。调用 `docker compose stop api`，
  Docker 事件确认信号 15。SSE 收到 6 次心跳。Uvicorn 约 30 秒后取消请求并进入 lifespan 关闭，
  约 7.46 秒后记录 shutdown complete。stop 耗时 37.89 秒，退出码 143，非 OOM，自动重启次数为 0。
  日志有预期的请求取消，无 attempt finalize failed。重启前 PostgreSQL 已记录首轮 interrupted 和结束时间。
- **恢复与副作用。** 同一镜像重新 up 后，旧请求键只返回 interrupted，尝试数仍为 1。新键恢复原运行，
  第二次尝试 completed。原运行只有一条 prepare_invoice_request、一个 final、各一条用户和助手消息。
  Redis 待确认动作在恢复前后为同一条。首次确认及三次同键重放共四条确认记录，只有一个不同的模拟任务 ID，
  与 Redis 确认回执及幂等回执一致，待确认动作已消费。未调用真实开票系统或外部模型，未覆盖供应商异常、
  取消宽限耗尽或 SIGKILL，不能据此推断任意外部副作用均能恰好执行一次。
- **反向验证。** 对上节三个冲突路径重算发布摘要，三镜像各自的 check、migrate、up 均拒绝，
  反例项目未创建容器或网络。HTTP 首次 check 超时未计入通过，重跑后成功复现拒绝。
  另在无网络只读容器中逐一确认三个真实入口均报文档路由冲突。
- **已知限制（非阻塞）。** 辅助 AI 模拟实例先断开 PostgreSQL、Redis 所在网络，再停止 API，
  已进入 lifespan 关闭但 Compose down 等待 150 秒超时。随后单独执行限时 20 秒的 stop，
  Docker 事件记录 SIGKILL 和退出码 137。未定位具体阻塞点，也未等满原定 360 秒。此实例没有在途 SSE，
  与上面正常依赖下退出码 143 的实例不同。依赖失联后的退出超时不影响 5C 完成状态，
  不作为阶段 6 或本次重构交付的验收条件。若实际部署要求在依赖失联时限时退出，再单独排查。
  已核对本轮容器、网络、三个匿名卷和三个本地镜像标签均已清理。

**5C 退出逻辑精简（方案 A），累计 46/53 项。** 后端 457 个 Git 可见文件清单 SHA-256 为
`8a852e0bbc0833fa8b1e8c498b0849f0759754ef373e13384f8fd9d27b6641c1`。

- [AI 助手](../../backend/examples/apps/ai_assistant/app.py)移除逐请求取消作用域、事件和注册表。
  每个实例维护一个在途计数，关闭时创建一个共享事件。进入关闭阶段后拒绝新 HTTP 请求，等待最后一个请求退出，
  不再主动取消。保留原等待上限、SSE 生成器关闭和执行器恢复逻辑。依赖失联后的退出超时仍为非阻塞限制。
- [核心资源清理](../../backend/app/infra/lifecycle.py)保持不变。在临时副本将受保护子任务替换为调用方直接在
  `CancelScope(shield=True)` 内退出 `AsyncExitStack`，生命周期与 Celery 清理测试从 56 项通过变为 17 项失败。
  直接取消调用方任务可能打断数据库会话、连接池或日志清理，并影响清理异常传播。恢复原实现后 56 项全部通过。
- [新增回归](../../backend/examples/apps/ai_assistant/tests/test_agent_execution.py)覆盖两个并发请求正常结束及等待超时。
  精简前，关闭时仍在等待的请求提前结束。精简后，正常路径等待最后一个请求，超时路径记录错误，两者都不重复取消。
  独立只读 Review 未发现阻塞问题。临时副本中定向测试 96 项通过，全量非集成测试 1,323 项通过、52 项排除。
  Ruff 全量检查及两个改动文件的格式检查通过。mypy 仍报告 51 个文件 374 项错误。
- **容器复验。** 重建核心镜像 `e6db0d4b83ff` 和 AI 镜像 `138dd58928ae`，仅部署 AI。
  隔离 Compose 项目使用 PostgreSQL 17.12、Redis 7.4.12、真实 SDK 和延迟 38 秒的合成模型服务。
  check、空库迁移和 up 通过。Docker 事件确认信号 15，SSE 收到 6 次心跳。Uvicorn 超时取消后约 7.58 秒记录关闭完成，
  stop 共 37.94 秒，退出码 143。重启前首次尝试已写入 interrupted 和结束时间，无等待超时或 attempt 收尾失败日志。
  重启后旧键未新增尝试，新键恢复至 completed。原运行仅有一条开票准备步骤和一条助手消息，待确认动作未变。
  四次同键确认返回同一模拟任务 ID，与 Redis 两份回执一致。未调用外部模型或真实开票服务。

### 阶段 6　独立验收与交付

- [x] 在干净副本完成核心验收，覆盖无示例目录、最小安装、数据库初始化和完整认证流程。
- [x] 在最小消费者环境复跑基础库操作，并在完整副本逐个按 README 验收所有示例。
- [x] 核心应用通过两个 Compose 项目直连不同端口，实测单 Worker、跨实例认证、健康检查、在途请求收尾和日志轮转查询。
- [x] 分别直连 HTTP 示例和 AI 助手完成第 6.4 节流式验收，核对断连清理和跨实例恢复。
- [x] 执行第 6 节的集成与反向验证，记录真实服务、替身、跳过项和失败原因。必需用例均有可核对的通过证据。
- [x] 从全新副本按启动文档准备两个文件并运行，检查有效代码、测试、模板和文档无旧环境选择依赖。历史记录与专门的反向测试保留来源说明。
- [x] 同步根 README、后端与前端 README、文档导航、示例索引、包说明和工程约束，提供新增普通业务、可选组件和完整示例各一条开发路径。

**失败处理**遵循阶段边界。保留可独立审阅的改动批次，定位失败后只撤回对应实现和配套模板。
若启动或资源隔离验证失败，先停止本次隔离环境中的投递与写入，再核对任务、事务和外部结果。
更换基线后用新隔离库重演，禁止把上一版程序指向不同结构的数据库。回退代码不等同于撤销已发生的外部操作。

**阶段 6 已完成并独立复核，累计 53/53 项。** 起点为 5C 方案 A 的未提交工作区。后端 460 个 Git 可见文件的清单 SHA-256 为
`9ac2d4befae44cd7a1d07de28bf08e24a667743c872cbeff52681ed0b3a523aa`。
按 `backend/` 下带 `./` 的相对路径以 C 顺序排序，对各文件的 `shasum -a 256` 输出再取 SHA-256。
验证使用仓库外副本、Python 3.14.7、uv 0.13.15、锁文件和合成配置。Docker 29.10.2、Compose v5.8.1 使用本机 Unix socket。未使用开发者运行配置。

#### 6A　安装、收集与业务链路

| 环境与入口 | 实测结果 |
| --- | --- |
| 无 `examples/` 副本 | `uv sync --offline --locked` 安装 50 个发行包，`uv run --no-sync python tests/check_install.py core` 通过。从模板生成两份文件，在冲突环境变量下用 Alembic 完成空库升级、current 和 check。真实 Uvicorn 完成注册、登录、查询、登出及另一会话存活验证。单独加 dev 后按[核心命令](../../backend/README.md#1-安装依赖)通过 663 项，其中架构测试 76 项 |
| 完整副本 | `uv sync --offline --locked --all-extras --group dev` 安装 187 个发行包。根脚本核实工作目录和解释器。单独收集 API 与任务测试 200 项，监测导入与全量收集 1,384 项，未观察到读取运行文件或发起网络连接。Agent 受管理运行单测 25 项、示例离线 310 项、全量离线 1,332 项通过，均为重叠选择 |
| 独立消费者 | 按公共包说明（`b0f85dd:backend/pkg/README.md#复现最小安装`）运行 `python tests/pkg/test_consumers.py`，32 个独立环境通过。初次离线解析缺少索引缓存，改用临时缓存按锁定版本安装。操作使用本地数据与传输替身 |
| 四个独立开发环境 | 分别在完整副本安装 dev 加对应 extra，按应用目录运行单测和本机集成。HTTP 无额外依赖 12 项、身份 identity 26 项、任务 celery 130 项、助手 ai 145 项通过。微信为模拟授权，模型为确定性替身。另用回环 MCP SSE 调用三种工具共六次，函数调用与桥接均用模型替身核对工具返回 |
| 全量环境集成 | `uv run --no-sync python -m pytest -m integration --run-postgresql-migrations` 排除下述供应商和单独运行的向量文件后通过 42 项。再用专用 Milvus 2.6.7 的回环地址设置 `TEST_MILVUS_URI`，单跑 `tests/vector/backends/test_milvus_integration.py` 通过 2 项。共 44 项通过，无运行中跳过。未运行 `tests/llm/test_chat_completions_integration.py` 和 `examples/apps/ai_assistant/tests/test_live_provider.py` 的 8 项外部模型测试 |
| 工具检查 | `ruff check .` 通过。按第 6.1 节运行 mypy、Ruff 格式、Black，分别仍有 51 个文件 374 项诊断、37 和 54 个文件需格式化。与本阶段起点对照无新增诊断或待格式化路径，保留既有问题 |

- **配置和版本。** 两种临时 Git 布局各核对 25 个路径，运行文件被后端规则忽略，两种模板可跟踪。
  五个实际 API 入口分别拒绝缺配置、缺凭据和非法 TOML，输出不含合成标记。固定文件、环境身份、文档开关、
  同一 Redis 上的会话、规则及锁隔离和顺序重建由配置、生命周期及集成测试覆盖。旧环境选择器仅见于拒绝逻辑、反例与历史说明。
  核心 API 与任务 Worker 分别对空库、模拟非当前版本和其他应用版本拒绝启动，未创建业务表，队列哨兵保留。
  当前每套历史只有一个初始版本，非当前版本用隔离库版本表模拟。正确历史的消费另用真实任务验证。
- **任务与助手。** [任务链路](../../backend/examples/apps/celery_tasks/tests/test_delivery.py)从 HTTP 提交追踪到 PostgreSQL、
  Redis broker、真实 Worker、结果和 HTTP 状态。重复投递只执行一次，排队、运行中和不可取消阶段符合预期。
  业务 Worker 被终止后，独立维护 Worker 与单个 Beat 处理发布和排队超时，执行结果未知的记录进入 ORPHANED，
  旧执行权提交被拒绝，未自动重发。副作用用本地记录核对。助手验证并发领取、旧租约失效、确认过期、内部签名、
  业务工具与检索范围。Milvus 实测混合检索与过滤，未据此评价外部模型质量。

#### 6B　Compose 直连、流式恢复与日志

- **部署。** 使用 `docker build` 重建核心 `ea66960b8cb2`、HTTP `dd2d3951e65c`、AI `75ced0ca9cc3`，
  在构建副本注入的配置、凭据与测试标记均未进入运行文件。三应用用 `scripts/deploy` 分别预检、空库迁移一次并启动。
  核心与 AI 各加一个独立项目共享所属 PostgreSQL 17.12、Redis 7.4.12。五个回环端口均核对单 Worker、非 root、
  两个只读挂载和实际摘要。三种清单各替换数据库目标后 check、migrate、up 全部拒绝，反例项目无容器或网络。
- **核心。** A、B 双向登录、核对 ID、用户名和手机号，主库更新即时可见。伪造请求身份无效，失效会话、
  无效令牌和软删除用户均被拒绝，登出不影响另一会话。暂时禁止测试库连接后两个实例存活 200、就绪 503，
  资料请求返回业务码 50300，恢复后重新就绪。16 路并发 160 次请求，五次采样主库和 Redis 最多分别为 17 和 14 个连接，
  低于第 3.5 节预算。用隔离表锁暂停一次查询，向 A 发停止信号后释放锁，请求完成，停止用时约 0.62 秒，
  B 仍可用，连接数回落至 7 和 7。A 重启后原端口可访问。采样只代表本次负载。
- **流式。** HTTP 首事件约 3 毫秒，8 次心跳间隔约 0.25 秒，末事件约 2.03 秒。断开客户端观察到 cancelled，
  在途停止时收到 done 并记录 complete。AI 在开票准备步骤提交并收到心跳后断开，B 观察到 interrupted。
  停 A 后 B 拒绝跨用户恢复，同用户新键恢复、同键重放均正确。原运行两次尝试，执行权已释放，准备步骤和最终消息各一条，
  重复确认得到同一模拟任务。另两轮断连恢复也通过。
- **日志。** 五个实例的 Docker 日志逐行解析 JSON，核对 Trace ID、应用、环境、访问与响应记录、受控异常和合成标记，
  未发现应用日志文件。默认 local 为 20m、5 份、压缩。相同项目重启保留原 Trace ID，删除重建后新实例查不到旧标记。
  用隔离 Compose 覆盖将 local 设为 2m、16 份，对相同 12,288 条约 4 KB 的连续编号 JSON 做关、开、开、关四轮对照。
  每轮 `docker logs --since 5m` 均可读 4910 至 12287 连续 7,378 条和结束标记。容器内用文件系统可用空间
  前后三次采样中位数估算，关闭压缩两轮均减少 29,396 KiB，开启分别减少 356 和 324 KiB。
  组内采样极差为零，仍可能受 Docker 虚拟机其他写入影响。未直接访问驱动内部文件，未验收外部集中采集。

#### 6C　验收发现与修正

- 无示例副本原先无法收集部署测试，部分集成测试在导入时强制加载 OpenAI 与 Milvus。
  将示例部署用例移至 [examples/tests](../../backend/examples/tests/test_deployment.py)，共享断言留在
  [tests/support](../../backend/tests/support/deployment.py)，可选 SDK 推迟到夹具执行期加载。核心测试命令扩大到整个架构目录。
- 首轮 AI 断连恢复虽成功，停止心跳时直接取消了正在进行的数据库操作，产生未结构化的连接终止异常。
  [续租逻辑](../../backend/examples/apps/ai_assistant/services/agents/execution.py)改为通知停止，最多等待一个轮询周期，
  外层期限仍生效。连接池告警和错误接入 JSON 日志。回归覆盖事务正常结束、阻塞和异常日志。
  重建后复测未见连接终止错误。MCP 时间工具改为按整小时时差构造时区，非法输入报错，导入时不再创建服务端。
- 三条开发路径见[核心业务](../../backend/README.md#新增普通业务)、可选组件（`b0f85dd:backend/pkg/README.md#新增可选组件`）
  和[独立示例](../../backend/examples/README.md#新增完整示例)。业务 Agent、RAG 和任务约束移到各自示例目录。

#### 6D　独立 Review 与复验

独立只读复核覆盖请求收尾与续租、连接池日志、MCP、测试边界、文档和验收证据。
复核以当前文件及本轮改动记录为依据，构建副本已更新，未将它作为完整的变更前快照。两项发现均已处理。

1. 双实例初测用响应自身的用户 ID 作期望值，无法排除固定占位值。复验直接查询隔离主库，
   确认两名用户 ID 不同。双向核对登录与资料的 ID、用户名、手机号，伪造另一用户的真实 ID、
   更新主库资料和跨实例登出均通过。
2. 原全量测试说明可能误连默认向量服务或调用真实供应商。[测试说明](../../backend/README.md#测试与质量检查)
   已拆分本地、专用向量服务和外部模型命令。Milvus 夹具取消默认地址。缺地址反例按预期跳过两项，
   指定隔离实例后两项均通过。导入隔离 7 项和全量离线回归通过，第二次只读复核未发现新的阻塞问题。

已清理本轮隔离环境和镜像标签。保留阶段 5C 的依赖失联退出限制。真实模型、微信和外部副作用未经验证，
本次验收不代表生产容量或外部供应商行为。独立的 Agent 恢复与旧版配置迁移计划继续按各自范围维护。

### 归档后第一批复核修复　认证与配置正确性

本批仅处理全量 Review 的四项认证与配置问题。保留阶段 6 原始证据及 53/53 的进度，
当时第二批尚未启动。修复后后端 464 个 Git 可见文件按同一清单算法计算的 SHA-256 为
`baba7be44e30bda662de4bfc6b2d5f620efc2cd25c03681551261183ef84ccfc`。

- **认证错误。** [通用异常处理](../../backend/app/middlewares/exceptions.py)不再把校验输入或未知异常原文传给
  响应、日志和遥测。保留业务错误码、公开提示和 Trace ID。用合成密码验证缺用户名、缺手机号和密码长度错误，
  同时验证未知异常和遥测发送失败时的真实 Loguru 输出。
- **注册。** [主库预查](../../backend/app/dao/user.py)后由部分唯一索引裁决并发冲突。未删除密码账号用户名唯一，
  未删除用户的非空手机号唯一。只转换已识别的账号唯一键冲突，业务码为 40000。四套历史各追加 `0002`，
  HTTP 复用核心历史。重复数据阻止升级，保留原数据与版本。[迁移说明](../../docs/development/database_migrations.md#账号唯一性升级)
  记录写锁、停写窗口和回退条件。未操作已有库。
- **预检。** 校验非空追踪服务名、启用的 LLM 和 Embedding 配置。用匹配发布摘要的合成文件验证
  check、migrate、up 拒绝错误配置，保留 mock、memory 和免密 Embedding。部署回归拦截 Docker 命令，
  本批未重新部署镜像。
- **Redis 目标。** IPv6 字面量规范化，拒绝夹带端口的主机。发布清单与应用共用地址校验。
  任务应用比较业务、broker、结果存储的目标时识别 IPv4 映射地址，不做 DNS 解析。
- **独立 Review。** 首轮发现遥测发送失败可能带出原始异常链、URL 解析可能自动纠正缺主机输入，
  并指出 IPv4 映射 IPv6 地址等价性。已修正并增加回归，第二次只读复核未发现新的阻塞项。
- **实测。** 使用临时副本、合成配置和一次性本地容器。复核后 `uv run --no-sync python -m pytest -q -m "not integration"`
  通过 1,356 项，排除 54 项。首轮 ORM 与四应用集成测试以 `--run-postgresql-migrations -m integration`
  排除助手外部供应商文件后通过 44 项。最终修订后定向复跑 6 项 PostgreSQL 用例通过，包含四套历史结构比对、
  历史冲突回滚和并发注册。SQLite 单独复验无密码同名、空手机号与唯一冲突映射。Ruff 全量检查通过，
  本批 23 个 Python 文件通过 Ruff 格式与 Black 检查。mypy 仍有 51 个文件 374 项诊断。

### 归档后第二批复核修复　运行时行为

本批处理受管理 SSE、Redis 会话和就绪探测，当时第三批尚未启动。保留原七阶段 53/53 的历史记录。
后端 464 个 Git 可见文件按同一算法计算的清单 SHA-256 为
`92df7460de18c9f35d4270e65b710d805e830ebdda9cadc87dcfa3865f406d21`。

- **受管理 SSE。** [执行器](../../backend/examples/apps/ai_assistant/services/agents/execution.py)在统一入口提交路由后传播冻结结果，
  后续事件和审计携带该路由，恢复时不再路由。重复键只返回当前 run 的 `run_status`，保留原有嵌套字段。
  真实回环 HTTP 验证事件顺序与重试，SQLite 覆盖路由期间暂停、恢复、降级、模型异常及跨尝试重试。
  取得执行权前的错误不补充不可见上下文。详见[事件契约](../../docs/agent/managed_run_lifecycle.md)。
- **Redis 会话。** 新会话使用带版本标记和 TTL 的单键写入，保留主库身份核对。旧记录仍要求列表成员匹配，
  避免接受旧版双写不完整的会话。真实 Redis 验证旧记录及连续 20 次签发、强制过期后旧列表长度不增长。
  未删除历史列表。旧进程不能验证新版单键记录，按[升级说明](../../docs/auth/auth_module_guide.md#redis-会话)
  统一切换同一身份范围的实例，回退时新版会话需重新登录。
- **就绪探测。** 每次 API lifespan 启动时在线程中解析所属历史的唯一 head，运行中仍实查主库与 Redis。
  PostgreSQL 复验连续三次就绪请求共借出三次连接，迁移历史仅解析一次。临时库版本不匹配返回 503，
  存活仍为 200，恢复匹配后重新就绪。SQLite 保留连接探测，未更改 Worker 版本门禁。
- **独立 Review。** 首轮发现旧会话 UUID 字符串格式可能导致登出未删除令牌，已统一规范化并用大写带连字符的
  UUID 验证认证、登出及再次拒绝。明确跨尝试重试显示当前运行快照，补充首次暂停、第二次完成、重试首次键的回归。
  第二次只读复核未发现阻塞问题，已注明应用层探测与连接池探活的区别。
- **复验范围。** 在临时副本使用合成配置，`uv run --no-sync python -m pytest -q -m "not integration"`
  通过 1,364 项，排除 57 项。用 `--run-postgresql-migrations -m integration` 定向运行 ORM 应用、
  HTTP、身份、Celery 投递、AI 命名空间、真实助手进程和受管理运行测试，16 项通过。
  使用本地隔离 PostgreSQL、Redis 和真实 Uvicorn，模型与微信使用替身，未重建 Compose 镜像或调用外部供应商。
  Ruff 全量检查、本批 16 个 Python 文件的 Ruff 格式检查通过。mypy 仍为 51 个文件 374 项诊断，
  Black 在本批的 `execution.py` 和 `storage.py` 上仍有与改动前相同的格式差异。

### 归档后第三批复核修复　架构减法

三批复核修复均已完成，保留原七阶段 53/53 的历史记录。后端 459 个 Git 可见文件按同一清单算法
计算的 SHA-256 为 `f5b3bb6fcf9fb2c215c27be804fb8f1049038b5eebef72576360ee90f205e105`。
相对第二批，`app`、`pkg`、`entrypoints`、`migrations` 和 `examples` 下的 Python 源码（排除测试与夹具）
净减 201 行，未修改依赖、锁文件、数据库 revision、HTTP 路由或缓存键。

- **依赖生命周期。** 移除核心与任务示例 9 个轻量工厂的进程级缓存，同时移除生产和测试按模块名扫描清理的逻辑。
  保留 FastAPI 请求内复用、连接池及模型、RAG 和 Celery 客户端的生命周期。旧实现单独重绑配置时仍读取先前应用的
  Redis 命名空间，跨请求也会复用认证服务。[回归测试](../../backend/tests/test_dependency_factories.py)
  在修改前两项均失败，修改后通过。任务示例另验证多个服务只共享本次启动的生产者。
- **会话与工具。** 普通 JSON 会话由订单、支付、统一路由服务直接注入
  [数据库存储](../../backend/examples/apps/ai_assistant/services/agents/storage.py)，移除仅转发关键字参数的会话类。
  删除无仓库内调用方的 OSS、gRPC、加解密全局包装，保留 `pkg` 的底层能力。依赖旧内部导入的调用方需同步调整。
- **元数据与操作锁。** [核心模型](../../backend/app/models/__init__.py)显式提供 `core_tables()` 和 `core_metadata()`，
  各示例独立扩展。常规测试默认只创建核心表。可选锁表由消费方登记和迁移，
  见[启用与验证步骤](../../docs/development/lock_selection_guide.md#数据库悲观锁)。
- **独立 Review。** 修正普通 JSON 与普通 SSE 存储边界的说明、示例测试命令的依赖组合。
  按复核建议增强[真实助手测试](../../backend/examples/apps/ai_assistant/tests/test_live_assistant.py)，
  用独立连接核对同一会话的三条运行记录及归属、路由、结束时间、终态和各一条助手消息。
  另验证跨用户请求被拒绝及模型失败时写入失败状态。再次只读复核未发现阻塞问题。
- **复验。** 仓库外副本、合成配置、本地隔离服务。完整收集 1,426 项，
  `uv run --no-sync python -m pytest -q -m "not integration"` 通过 1,369 项，排除 57 项。
  无示例副本按锁文件离线安装核心与 dev 组合，安装检查及离线 SQL 导出成功，核心离线 683 项通过。
  ORM 与四个应用以 `--run-postgresql-migrations -m integration` 排除助手真实供应商文件后通过 47 项。
  Review 后定向复验 8 项通过，覆盖三套独立示例历史、两类锁竞争、提交及回滚释放、普通会话真实落库。
  各组有重叠。使用 PostgreSQL、Redis、Milvus、真实 Uvicorn 与 Celery 进程，微信和模型使用替身，未重建部署镜像。
  Ruff 全量 lint 和本批 32 个 Python 文件的 Ruff 格式检查通过。mypy 仍有 51 个文件 374 项诊断，
  Black 在改动文件中仍有 5 个原有待格式化文件。与第二批副本对照无新增诊断或待格式化路径。

### 归档后第四批复核修复　受管理运行的暂停与恢复

本批在本地未提交工作区完成，保留七阶段 53/53 的历史验收记录。行为依据见
[受管理运行生命周期](../../docs/agent/managed_run_lifecycle.md)。

- **R1。** ReAct 执行器（`b0f85dd:backend/pkg/agents/react.py`）在终态提交被打断时从已提交检查点重建暂停结果。
  `final_ready` 保留答案，恢复提交成功后才报告最终步骤的 `step_completed`。
- **R2、R5。** [执行服务](../../backend/examples/apps/ai_assistant/services/agents/execution.py)在降级回答提交时
  原子检查打断意图，暂停后复用冻结路由和回答。恢复流先发送 `run_resumed`。
  路由暂停事件携带本次结果，首次 JSON 和同键重试都从一次主库读取构造运行视图和结果。
- **独立 Review。** 发现暂停释放执行权后，另一请求可能在 JSON 回读前完成恢复。
  [回归测试](../../backend/examples/apps/ai_assistant/tests/test_agent_execution.py)复现了新运行状态与旧结果混用。
  修复后响应反映同一快照，审计输入仍属于各次尝试。再次只读复核未发现新增问题。
  审计使用替身，R6 的真实审计写入冲突和 R3、R4 留待后续处理。
- **复验。** Python 3.14.7、SQLite、脚本模型。原问题 5 个场景和 Review 新增的并发场景均先失败后通过。
  在 `backend/` 执行 `uv run --no-sync python -m pytest -q -m "not integration"` 通过 1,374 项，排除 57 项。
  最后补充终态提交前的检查点非空校验后，定向复跑 `tests/agents` 和 `examples/apps/ai_assistant/tests`
  通过 194 项，排除 11 项。全量 Ruff lint、三个改动文件的 Ruff 格式检查通过。
  `mypy .` 仍有 51 个文件 371 项诊断。未重跑外部服务集成、真实模型或 Compose。

### 归档后第五批复核修复　知识授权、会话读取与审计

本批在本地未提交工作区完成，保留七阶段 53/53 的历史验收记录。当前行为见
[受管理运行生命周期](../../docs/agent/managed_run_lifecycle.md)。

- **R3。** [业务 Agent 注册表](../../backend/examples/apps/ai_assistant/agents/registry.py)使用
  [检索服务](../../backend/examples/apps/ai_assistant/services/rag.py)的授权解析逻辑，按原请求、工具业务域和
  每条证据的知识库复核权限。订单、支付及 `final_ready` 现场在失权后均拒绝恢复，授权未变化时可正常继续。
- **R4。** [会话存储](../../backend/examples/apps/ai_assistant/services/agents/storage.py)在一个主库 Session
  内读取会话与消息，返回上下文前释放连接。双 SQLite 测试保留空副本，确认新建订单和支付会话及消息可读。
- **R6。** [审计 DAO](../../backend/examples/apps/ai_assistant/dao/agent_audit.py)复用现有唯一键，
  固定入口身份并按尝试序号原子更新暂停摘要。统一入口和订单入口均验证 JSON 暂停、SSE 恢复后只保留一条摘要，
  重复提交和迟到的暂停不会覆盖终态。本批未清理历史数据，保留后台审计尽力写入的限制。
- **独立 Review。** 补测并修复同键 JSON 和 SSE 回读绕过授权、详情返回冻结答案及异常恢复后摘要仍为暂停的问题。
  权限来源故障时拒绝复用证据。异常审计以持有执行权时成功提交的运行状态为准。再次只读复核未发现新增阻塞问题。
- **复验。** Python 3.14.7，脚本模型、合成检索片段、SQLite 和实际审计 DAO。修复前 7 个场景失败，
  2 个授权对照通过。补充复核用例后定向 11 项通过。在 `backend/` 执行
  `uv run --offline --no-sync python -m pytest -q -m "not integration"` 通过 1,385 项，排除 57 项。
  全量 Ruff lint、10 个改动 Python 文件格式检查通过。`mypy .` 仍有 51 个文件 370 项诊断。
  PostgreSQL 审计语句仅离线编译，未实测 PostgreSQL 并发写入、真实主从复制、外部模型或 Compose。

### 归档后第六批复核修复　跨运行授权、创建幂等与检查点大小

本批在本地未提交工作区完成，保留七阶段 53/53 的历史验收记录。范围仅含 R7、R8、R9，
未实施 R10–R14。旧消息处理和版本切换要求见[跨运行的会话历史](../../docs/agent/managed_run_lifecycle.md#跨运行的会话历史)。

- **R7。** [知识工具和模型调用](../../backend/examples/apps/ai_assistant/agents/knowledge.py)共用授权依据，
  [会话存储](../../backend/examples/apps/ai_assistant/services/agents/storage.py)使用现有消息元数据保存直接和继承的知识来源，
  不增加数据库列。新上下文省略失权或来源不可确认的回答。含此类回答的已冻结现场拒绝恢复。
  [普通会话测试](../../backend/examples/apps/ai_assistant/tests/test_agent_conversation.py)覆盖订单和支付之间的追问及间接引用。
- **R8。** [创建运行](../../backend/examples/apps/ai_assistant/services/agents/execution.py)在加载历史和编码前识别旧请求，
  保留写事务复核和唯一键竞争处理。重试不会因首次写入的用户消息使新上下文超限而失败。
- **R9。** 检查点编解码（`b0f85dd:backend/pkg/agents/state.py`）统一按字节检查文本、二进制和数据库 JSON 对象。
  [边界测试](../../backend/tests/agents/test_agent_state.py)覆盖多字节文本、刚好达到上限及超出一字节。
  下调配置后，超限的已存现场在模型调用前被拒绝，尝试数不增加。
- **独立 Review。** 首轮发现异步路由等待期间撤权和旧摘要字段分隔符歧义。
  [受管理执行回归](../../backend/examples/apps/ai_assistant/tests/test_agent_execution.py)复现路由等待、回答等待和同键更换会话三种失败。
  修复后专业模型调用前后均复核授权，复用历史摘要时另行比对显式会话 ID。再次只读复核未发现新增阻塞问题。
- **复验。** Python 3.14.7、SQLite、脚本模型、合成知识片段和可变授权替身。本批新增 19 个测试用例。
  定向复验 28 项通过，含之前的授权、并发创建竞争模拟和失效现场用例。助手及通用 Agent 非集成测试
  224 项通过，排除 11 项。以上均包含在 `backend/` 执行的
  `uv run --offline --no-sync python -m pytest -q -m "not integration"` 中，合计 1,404 项通过，排除 57 项。
  全量 Ruff lint、15 个改动 Python 文件的 Ruff 格式检查通过。
  `mypy --no-incremental .` 在本批前后均有 51 个文件 372 项诊断，忽略行号后错误明细一致。
  未实测 PostgreSQL 并发、真实模型、外部检索或 Compose。

### 归档后第七批复核修复　过期执行尝试与模型调用审计

本批在本地未提交工作区完成，保留七阶段 53/53 的历史验收记录。仅处理 R10、R11。

- **R10。** [存储服务](../../backend/examples/apps/ai_assistant/services/agents/storage.py)在同一事务中结束当前尝试、
  更新运行状态并累计耗时。查询回收和直接接管按最后租约截止时间估算失联尝试的结束时间，迟到收尾不能重复计时。
  暂停和终态提交也同时结束尝试。未回填旧版本已结束运行中的历史记录。
- **R11。** [受管理执行](../../backend/examples/apps/ai_assistant/services/agents/execution.py)为每次尝试创建一个审计上下文，
  路由与[专业 Agent 装配](../../backend/examples/apps/ai_assistant/agents/registry.py)共用它。
  [模型调用审计](../../backend/examples/apps/ai_assistant/services/agents/audit.py)记录调用顺序和失败类型，
  省略模型输入和解析结果正文。保留[最新尝试摘要与尽力写入语义](../../docs/agent/managed_run_lifecycle.md#受管理运行审计)。
- **独立 Review。** 按首轮建议，在[存储回归](../../backend/examples/apps/ai_assistant/tests/test_agent_managed_run.py)
  中验证暂停和完成提交后、尚未调用额外收尾时尝试已经结束。再次复核未发现新增阻塞问题，
  已明确失去租约时由后续查询或接管收敛。[执行回归](../../backend/examples/apps/ai_assistant/tests/test_agent_execution.py)
  覆盖 JSON 与 SSE 的成功和失败、统一路由和专业模型调用、恢复时零调用及迟到审计。
- **复验。** Python 3.14.7、SQLite、脚本模型和真实审计 DAO。修复前 9 个相关用例失败。
  从 `backend/` 执行 `uv run --offline --no-sync python -m pytest -q -m "not integration"`，
  1,411 项通过，57 项排除。最后补强非空断言并更正注释后，定向复验 15 项通过。
  全量 Ruff lint、6 个改动 Python 文件格式检查通过。`mypy --no-incremental .` 仍有 50 个文件 367 项诊断。
  未实测 PostgreSQL 并发锁、真实进程崩溃、外部模型或 Compose。

### 归档后第八批复核修复　任务传输、微信响应与追踪生命周期

本批在本地未提交工作区完成，保留七阶段 53/53 的历史验收记录。范围为 R12、R13、R14。

- **R12。** [任务客户端工厂](../../backend/examples/apps/celery_tasks/worker/factory.py)为 Redis Broker 和结果库设置连接及读写超时。
  已有任务配置的 `[celery]` 须补齐 `redis_connect_timeout_seconds` 和 `redis_socket_timeout_seconds`，
  模板分别为 2 秒、3 秒。详见[升级说明](../../backend/examples/apps/celery_tasks/README.md#redis-超时与升级)。
  单次 I/O 超时不等于 HTTP 总截止时间，不改变阶段 5C 已记录的依赖失联退出限制。
- **R13。** 微信 Provider（`b0f85dd:backend/pkg/identity_provider/providers/wechat.py`）将非法 JSON 和无效响应字段归为上游不可用。
  全量测试发现独立调用方允许仅交换令牌，保留该用法，由[登录服务](../../backend/examples/apps/identity_provider/login.py)
  要求授权响应同时包含 OpenID。无效协议返回 50300，明确拒绝或有效身份不匹配仍返回 40000。
- **R14。** [应用装配](../../backend/app/main.py)让 FastAPI 缓存的 tracer 在使用时解析当前 Provider。
  [生命周期测试](../../backend/tests/lifecycle/test_process_lifecycle.py)在同一个应用对象上顺序启动两次，
  验证第二个导出器接收请求和业务 Span，并核对父子关系与响应头。
- **独立 Review。** 首轮发现已连接的撤销命令仍可能被 Kombu 无限重试。
  [传输测试](../../backend/examples/apps/celery_tasks/tests/test_task_config.py)复现了握手成功后发送超时仍重投，
  并验证连接池使用的实际控制通道。任务应用通过 Celery 的 Control 扩展点仅对撤销命令关闭重投。
  `celery-types` 将 Mailbox 工厂标为实例，该工厂仅在运行时绑定，由实际撤销调用覆盖。最终复核未发现新增阻塞问题。
- **复验。** Python 3.14、本地 socket 对、模拟 Redis 连接与发送异常、微信 MockTransport 和内存 Span 导出器。
  初始复现 9 项失败，定向复验 55 项通过。最终在 `backend/` 执行
  `uv run --offline --no-sync python -m pytest -q -m "not integration"`，1,429 项通过，排除 57 项。
  全量 Ruff lint、10 个改动 Python 文件格式检查通过。`mypy --no-incremental .` 仍有 50 个文件 366 项诊断。
  未重跑真实 Redis、Worker、Beat、微信、OTLP 收集器或 Compose 集成。

### 归档后第九批复核修复　独立导入、模拟登录与审计投递

本批在本地未提交工作区完成，保留七阶段 53/53 的历史验收记录。仅处理 R15、R16、R17。

- **R15。** [执行服务](../../backend/examples/apps/ai_assistant/services/agents/execution.py)按本次尝试包装路由和专业模型客户端，
  [注册表](../../backend/examples/apps/ai_assistant/agents/registry.py)接收装配好的客户端，移除对审计服务的反向依赖。
  [独立进程测试](../../backend/examples/tests/test_assembly.py)分别导入注册表和执行服务，并单独收集执行测试文件。
- **R16。** [模拟提供方](../../backend/examples/apps/identity_provider/provider.py)对未知授权码显式拒绝。
  [离线登录测试](../../backend/examples/apps/identity_provider/tests/test_auth_wechat.py)验证拒绝、未知值和身份不匹配均返回 40000，
  且不写身份或签发会话。真实提供方的无效上游响应仍返回 50300。
- **R17。** [受管理审计](../../backend/examples/apps/ai_assistant/services/agents/audit.py)按入口、运行和尝试编号区分后台任务，
  普通任务 ID 和数据库摘要唯一键保持不变。[执行测试](../../backend/examples/apps/ai_assistant/tests/test_agent_execution.py)
  使用真实 AnyIO 任务管理器、SQLite 和审计 DAO，阻塞首次暂停写入，确认第二次完成摘要先落库且迟到暂停不会覆盖终态。
  仍保留[尽力写入限制](../../docs/agent/managed_run_lifecycle.md#受管理运行审计)。
- **独立 Review。** 按建议分别注入路由和专业模型，核对 JSON 和 SSE 成功及失败路径的调用归属与顺序，
  并在[审计测试](../../backend/examples/apps/ai_assistant/tests/test_agent_audit.py)中逐项断言普通任务和两次受管理尝试的任务 ID。
  再次只读复核未发现新增阻塞问题。
- **复验。** 修复前定向复现 4 个失败，最终定向 32 项通过。单独运行 `test_agent_execution.py` 通过 62 项。
  从 `backend/` 执行 `uv run --offline --no-sync python -m pytest -q -m "not integration"`，
  1,438 项通过，57 项排除。上述范围有重叠。全量 Ruff lint 和 8 个改动 Python 文件格式检查通过。
  `mypy --no-incremental .` 仍有 50 个文件 366 项诊断。未重跑 PostgreSQL、Redis、外部模型、真实微信或 Compose 集成。

### 归档后第十批复核修复　过期请求回放与 SSE 结果授权

本批在本地未提交工作区完成，保留七阶段 53/53 的历史验收记录，仅处理 R18 和 R19。

- **R18。** [运行存储](../../backend/examples/apps/ai_assistant/services/agents/storage.py)在回放或接管前收敛过期执行权。
  无效现场先提交运行和尝试的恢复状态，之后再返回错误。可恢复的同键请求不会领取新执行权。
  [存储回归](../../backend/examples/apps/ai_assistant/tests/test_agent_managed_run.py)同时发现了租约截止早于尝试开始时的时间偏差，
  现已统一结束时间和累计耗时的计算依据。
- **R19。** [执行服务](../../backend/examples/apps/ai_assistant/services/agents/execution.py)将授权检查绑定到生成结果的检查点，
  [路由](../../backend/examples/apps/ai_assistant/routers/api/agent.py)在事件出队后、序列化前再次检查。
  [授权回归](../../backend/examples/apps/ai_assistant/tests/test_agent_execution.py)覆盖审计等待、首次完成事件和同键快照排队期间失权，
  验证只发错误、不重复执行且不改写已提交结果。详见[生命周期说明](../../docs/agent/managed_run_lifecycle.md#恢复判定)。
- **独立 Review。** 首轮发现动作类型为数组或对象时可能抛出类型错误，工具参数和步骤状态也可能延迟到回放时才失败。
  检查点编解码（`b0f85dd:backend/pkg/agents/state.py`）统一校验待执行和已提交动作及步骤状态，保留原步骤状态枚举导入路径。
  新增的 12 个组合场景均先失败后通过。再次只读复核未发现新增阻塞问题。
- **复验。** Python 3.14、SQLite、脚本模型、合成片段与可变权限替身。定向 30 项通过。
  在 `backend/` 执行 `uv run --offline --no-sync python -m pytest -q -m "not integration"`，
  1,459 项通过，排除 57 项，包含上述定向用例。全量 Ruff lint 和 8 个改动 Python 文件格式检查通过。
  `mypy --no-incremental .` 仍有 50 个文件 366 项诊断。未实测 PostgreSQL 并发、真实外部模型、网络传输或 Compose。

### 归档后第十一批复核修复　发布端结果订阅与业务 Redis 超时

本批在本地未提交工作区完成，保留七阶段 53/53 的历史验收记录，仅处理 R20 和 R21。

- **R20。** [任务应用工厂](../../backend/examples/apps/celery_tasks/worker/application.py)区分 API 生产者与 Worker、Beat 客户端。
  API 只按 PostgreSQL 记录查询状态，发布时不启用本地结果后端。消息仍保留 `ignore_result=false`，
  Worker 复用原应用写结果，公共客户端仍返回 `AsyncResult`。
  [回归测试](../../backend/examples/apps/celery_tasks/tests/test_task_config.py)分别模拟连续三次成功和失败，确认不再订阅或取消订阅。
- **R21。** [业务连接池](../../backend/app/infra/redis/connection.py)使用独立的连接和读写超时，
  禁止驱动自动重发命令。五份模板和隔离测试配置已同步，预检仍独立核对主机、端口和数据库编号。
  [本地回环测试](../../backend/tests/infra/test_redis_timeouts.py)验证无响应时 GET 和 SET 均有界失败，每条命令只收到一次。
- **独立 Review。** 未发现新增阻塞问题。按复核建议补充[配置升级说明](../../backend/README.md#业务-redis-超时与升级)。
  各应用 `[redis]` 必须补齐 `connect_timeout_seconds` 和 `socket_timeout_seconds`，使用部署清单时还需更新
  `config_sha256`。任务应用 `[celery]` 的传输超时保持独立。未改动实际发布目录或凭据。
- **复验。** 初始四个场景均复现问题。定向 293 项通过。最终在 `backend/` 执行
  `uv run --offline --no-sync python -m pytest -q -m "not integration"`，1,474 项通过，57 项排除。
  另用进程内 Celery solo Worker、内存 Broker 和内存结果库，验证独立生产者发布后能读取 Worker 保存的加法结果。
  全量 Ruff lint 和本批 Python 文件格式检查通过。`mypy --no-incremental .` 仍有 50 个文件 366 项诊断。
  未实测真实 Redis、PostgreSQL、独立 Worker 或 Beat 进程及 Compose。

## 6. 验证矩阵与完成标准

### 6.1 常规检查

以下命令使用 Python 3.14、锁文件和 dev 组。阶段 0 从当前仓库根运行。阶段 1 迁移后统一从 `backend/` 运行，
并验证仓库根的统一脚本能切换到同一工程。阶段 5 拆分依赖后，全量检查需显式选中所有受测能力。
完成依赖拆分后，在各应用 README 中列出最终安装组合和对应测试路径。避免在日常工作副本删除示例或切换依赖集合。

```bash
uv run --group dev python -m pytest --collect-only -q
uv run --group dev python -m pytest -m "not integration"
uv run --group dev mypy .
uv run --group dev ruff check .
uv run --group dev ruff format --check .
uv run --group dev black --check .
```

在无运行文件的临时副本中先导入路由、服务和任务定义，再单独收集认证与任务用例，最后全量收集并执行离线测试。
完整环境安装全部受测依赖，最小环境按目录仅选择核心测试。`integration` 标记不能阻止收集阶段执行模块顶层代码。
从第一次导入开始监测文件和连接访问，禁止读取开发者配置。使用临时应用根和合成配置的用例仅访问自有资源。
静态检查、导入检查、行为测试和真实服务验证分别报告。已有失败不得通过删除断言、关闭规则或放宽收集范围掩盖。

### 6.2 必须覆盖的场景

| 对象 | 验证方法 | 通过条件 |
| --- | --- | --- |
| 后端工程 | 分别复制完整的 `backend/` 和排除示例的 `backend/` 到仓库外的临时目录，只携带版本化文件 | 完整副本能启动示例并运行其测试。精简副本能独立安装、迁移、启动和运行核心测试。两者均无需仓库根文件、路径注入或前端工具 |
| 测试隔离 | 单独执行 Agent 恢复用例，再分别运行示例与联合测试 | 共享夹具可用，实际表与所属应用一致，结果不受收集顺序影响 |
| 核心 API | 使用精简镜像和隔离 PostgreSQL、Redis，注册并登录两个资料不同的用户。直连 A、B 两个端口交叉查询，用夹具修改资料后再查询、登出 | 每次核对 ID、用户名及允许返回的手机号，资料更新可见，无占位值与内部字段。登出后仅当前会话失效 |
| 认证反例 | 伪造请求中的用户标识、无效或过期 Token、用户被删除、主库不可用 | 请求不能替换身份，无效身份被拒绝，依赖故障明确失败。核心不包含示例路由、任务或表 |
| 导入与启动 | 无配置时导入与收集，再以真实入口分别启动核心与示例，覆盖缺文件、坏文件和有效配置 | 导入与收集不初始化应用。目标缺配置拒绝启动，其他应用缺配置不影响目标。所有错误脱敏且定位准确 |
| 架构与基础库 | 静态导入检查、新进程、最小依赖和第 4.1 节的操作 | 错误依赖可被检出。实际使用不读取应用配置，不触发未选后端或导入时网络连接 |
| 固定配置 | 各入口使用相同临时应用根，在不同工作目录运行。设置冲突的 `APP_ENV`、业务环境变量、旧配置和父目录 `.env` | 只使用两份固定文件，身份和脱敏后的目标一致。移除任一文件后失败，不回退、不自动创建 |
| 环境身份 | 比较 `local` 和 `preview-42`，保持功能开关一致。再固定身份单独调整调试或文档开关 | 环境名改变只影响身份相关信息和隔离前缀。功能由开关决定，非法名称、未知键及错放凭据均拒绝 |
| 生命周期 | 同进程顺序重建和初始化失败清理，检查正常与异常日志 | 重建后不残留旧资源。合成密钥、完整连接串和原始配置均未出现在输出中 |
| 跨应用隔离 | 同机不同进程使用不同配置和身份，在同一隔离 Redis 中验证 | 无会话、锁和规则串用。关闭 A 后 B 仍正常 |
| 数据库 | 用迁移 CLI 初始化隔离 PostgreSQL 空库。让 API 与 Worker 分别连接正确、未初始化、落后和其他独立迁移历史的库 | 正确库通过。无效库拒绝服务，未自动迁移。Worker 预检失败时测试消息仍待消费，未产生任务副作用 |
| 身份与 HTTP 示例 | 模拟第三方成功、失败、身份不一致和并发首次登录。分别测试匿名与受保护路由 | 不错误绑定身份、重复创建用户或泄露令牌。匿名实验接口无法绕过其他路由认证 |
| Agent | 同版创建、打断、重启、恢复、并发争抢、租约丢失、重复确认和真实 SSE 断连 | 仅有效执行者能提交，已完成步骤不重复，终态消息唯一。过期授权拒绝执行，断连后不继续启动新步骤 |
| RAG | 普通请求、内部签名请求和工具调用。覆盖越界范围、空证据、错误引用、向量后端不可用 | 检索前限制范围，公开结果不包含内部证据或诊断。隔离向量后端的真实检索与模型替身分别报告 |
| Celery | 第 6.3 节的 HTTP 到 Worker 再到状态查询全链路 | 状态与实际执行次数一致，调度与取消可观察，失败不会被标记成跳过 |
| 密钥保护 | 在同仓与独立临时 Git 仓库验证第 3.4 节的忽略规则，检查构建上下文和镜像 | 各层运行配置与凭据均被排除，两种模板可跟踪，合成标记未进入镜像 |
| 方案 C 部署 | 用同一目录派生两文件，经部署脚本和在线迁移预检后核对实际挂载 | 非 root、只读、配对与目标正确。解析成功但归属错误的输入仍被拒绝 |
| API 直连 | 使用不同项目名与端口，共享隔离业务资源。分别验证启动、依赖故障、重建和优雅退出 | 端口无冲突，单 Worker，存活和就绪语义正确。停止 A 后仍能直接访问 B，连接数未超预算 |
| 流式应用 | 按第 6.4 节直连 HTTP 示例验收传输，用 AI 助手验收跨实例恢复 | 首事件及时送达，断连与停止可收尾，另一实例恢复后不重复写入。核心镜像不提供示例入口 |
| 容器日志 | 核对实际驱动和参数，触发轮转，查询各副本并检查删除重建边界 | JSON 输出关联 Trace ID 且脱敏，轮转、压缩与保留范围有证据，未写应用日志文件 |

### 6.3 Celery 端到端验收

[任务集成测试](../../backend/examples/apps/celery_tasks/tests/test_celery_tasks_integration.py)将环境预检与结果断言分开。
[并发领取测试](../../backend/examples/apps/celery_tasks/tests/test_celery_task_postgresql_integration.py)覆盖 DAO，
[端到端测试](../../backend/examples/apps/celery_tasks/tests/test_delivery.py)覆盖真实投递与状态收敛。
仅允许在运行前确认环境前提缺失时跳过，并记录为未验收。
服务启动后，错误结果、超时、任务异常或未消费必须使对应的正向用例失败。

在隔离的 PostgreSQL、broker、结果存储、真实 Worker 和单个 Beat 中，按业务记录 ID 关联
`HTTP 提交 → PostgreSQL 登记 → broker 投递 → Worker 领取和执行 → 数据库回写 → HTTP 查询`。
同时核对最终状态、执行次数与外部副作用替身的调用记录，不能只看消息入队或结果后端状态。

1. 正常提交并快速消费，确认发布回写不会覆盖已推进的状态。
2. 同一用户同键同载荷返回同一任务，同键不同载荷明确冲突。不同用户独立，重复消息只有一次有效领取。
3. 分别验证排队取消、运行中协作取消和不可取消阶段，检查重复取消及终态竞争。
4. 覆盖发布确认、排队和执行超时。终止本次演练创建的业务 Worker，保留独立的维护 Worker，由单个 Beat 触发维护任务，
   检查超时隔离、旧执行权失效和结果未知时禁止自动重投。
5. 在数据库版本错误的隔离测试环境先放入一条可追踪消息，确认 Worker 拒绝消费。使用正确隔离库和对应任务记录
   重试正向场景，排除队列未绑定或 Worker 根本未运行导致的假通过。

### 6.4 Docker Compose 直连与日志验收

使用获准的隔离 Docker 环境、回环地址和合成数据。核心和两个示例分别使用自己的配置与资源。
同一应用的 A、B 使用不同项目名、不同空闲端口及同一组可达的隔离数据库与 Redis。默认项目网络各自独立，
跨项目共享服务需明确提供可达地址或由测试覆盖文件接入专用网络。数据库只迁移一次，不能重复启动 Beat。
按第 3.4 节完成预检，分别启动 A、B。以下为核对示意，实际查询沿用对应项目和启动参数，记录脱敏结果。

```bash
for project in backend-test-a backend-test-b; do
    docker compose -p "$project" port api 8000
    docker compose -p "$project" top api
    docker compose -p "$project" ps -q api | while read -r container_id; do
        docker inspect --format '{{json .HostConfig.LogConfig}}' "$container_id"
        docker logs --since 5m --tail 50 "$container_id"
    done
done
```

1. **核对直连与身份。** 检查每个容器的进程和实际发布端口，区分 init、Uvicorn 与 Celery。
   用两端的 Trace ID 和容器日志确认请求目标。A 登录、B 查询和登出、A 验证失效，再反向测另一用户。
2. **核对健康与退出。** 使测试实例的必需依赖不可用，直连验证存活仍正常、就绪返回 503，恢复后重新就绪。
   确认依赖恢复且实例重新就绪后，在有在途请求时停止 A，核对处理结果、退出耗时、最后日志与连接回收。
   另行直连 B 验证可用性。
   重建 A 后复测原端口，比较实测连接数与第 3.5 节预算。
3. **核对日志内容。** 对照[日志接入测试](../../backend/tests/logger/test_uvicorn_logging.py)，从启动到关闭分别发起
   正常请求和受控异常，解析每个容器的原始 JSON 行。检查 Trace ID、环境身份、无重复与无合成密钥。
   验证应用未新建日志文件，能按容器、服务及时间范围定位指定记录。
4. **核对轮转和压缩。** 在默认配置下逐容器检查实际驱动和三个选项。另用小阈值的隔离覆盖配置产生有界、
   连续编号的日志，跨越多个轮转周期。通过 Docker 日志接口验证保留窗口内的旧记录可读、最老记录淘汰、最新记录完整。
   对相同可压缩样本做压缩开关对照，使用独立测试节点或文件系统的占用量变化佐证压缩，记录测量误差。
   不直接操作驱动管理的内部文件。只有配置证据时将实际压缩效果标为未验证。
5. **核对留存边界。** 记录旧容器标记后重启原容器，再删除重建本次测试容器，分别查询日志。新容器只验证自己的记录。
   已接入集中采集时，再从外部系统核对旧标记是否可查。
6. **HTTP 示例验收。** 直接打开真实 SSE 连接，记录首事件时间、心跳间隔和末事件时间，
   确认客户端在流结束前逐步收到事件。分别断开客户端和停止正在服务的实例，验证取消与资源清理。
7. **AI 助手验收。** 在实例 A 留下已提交步骤，触发断连或停止 A。等待安全检查点或执行权按规则失效，
   由客户端直连 B 的端口，用同一用户恢复同一 run。核对实例标识、已提交步骤、工具副作用计数、执行权和最终消息。
   结果未知时不得自动重做，跨用户请求必须被拒绝。普通 SSE 测试不能代替本项。

### 6.5 归档

本计划只记录新版本的验收证据。[Agent 恢复计划](../pending/AGENT_INTERRUPT_RESUME_DESIGN.md)和
[配置迁移计划](../pending/CONFIG_TOML_MIGRATION_EXECUTION_PLAN.md)可用于定位既有场景，旧计划的状态由各自文档维护。后者记录重构前的实现和待验收项，方案 C 实施后按本计划验收，不以新方案的结果补记旧部署已通过。
外部服务仅使用获准的隔离目标，记录版本、环境、测试数据范围和清理结果。真实模型或第三方调用未执行时
明确说明替身覆盖范围。七阶段完成且三项交付目标都有验证证据后，按[计划索引](../README.md)归档。
