# fastapi-fullstack 项目更名与公共库迁移执行计划

**目标**　保留 `backend/` 与 `frontend/` 的同仓结构。后端仍是可独立运行的 FastAPI 脚手架，核心只挂载认证和健康检查，
唯一开发示例为独立 HTTP 应用。可复用组件统一从 `libs` 导入，精简后的通用工具放入 `libs.utils`。
前端继续预留，不选框架、不增加 Node.js 安装或构建要求。

七个阶段的 33 项工作均已完成。代码迁移已在本地提交 `736d5dc`，本地目录、GitHub 仓库和
`origin` 已更名。个人项目不保留旧导入兼容层。此次更名未推送本地提交，未切换已有服务身份。

## 已确定的边界

下文仓库根使用 `backend/` 前缀。未带此前缀的 Python 包、测试和工程配置路径相对 `backend/`，
`scripts/`、`docs/`、`plans/`、`frontend/`、Compose 文件及 `.env.compose.example` 相对仓库根。

| 现状 | 目标 | 保留或退出的契约 |
| --- | --- | --- |
| `backend/pkg/agents/` | 从本仓移除，不建 `libs.agents` | 不向助手主线复制第二套执行器。完整托管运行、Checkpoint 与重放按原版本查阅 |
| `backend/pkg/toolkit/` | 按使用方精简后进入 `backend/libs/utils/` | 通用函数留在子模块，包根不预加载可选 SDK。禁止新增顶层 `backend/utils/` |
| `backend/app/utils/signature.py` | `backend/app/infra/signature.py` | 只迁移处理器装配，签名实现仍由 `libs.security` 承担 |
| `backend/app/utils/stream.py` | `backend/app/core/stream.py` | 保留应用错误码、单块超时和 SSE 封装。不要另写第二个流工具 |
| 其余 `backend/pkg/` | `backend/libs/` | 同名保留。尤其保留 `llm`、`embeddings`、`vectors`、`celery_queue`、`scheduler` 及其独立消费能力 |
| `backend/tests/pkg/`、`backend/tests/toolkit/` | `backend/tests/libs/`、`backend/tests/libs/utils/` | 测试命名不遮蔽实际的 `libs`。保留 pytest 测试和独立安装两种运行方式 |
| `agent-backend` | `fastapi-fullstack` | 仓库、Python 项目、容器及配置模板分层切换。已有服务的运行身份和外部资源不自动更名 |

本轮不重写其余组件的内部 API，不删除字符匹配、特殊类型、身份提供商、存储、可选操作锁等其他能力。
不恢复助手、任务或身份应用。核心认证、响应、表结构与迁移历史、缓存键与 TTL、任务名和队列、
向量集合格式、日志与资源清理契约保持不变。参考[上一轮架构减法记录](BACKEND_PROJECT_SPLIT_AND_SIMPLIFICATION_PLAN.md)。

**兼容选择**　一次切换导入，不提供转发包或别名。旧消费者须迁移或固定旧版本。恢复历史执行现场必须使用原协议及匹配业务版本，
不能把旧状态交给新 Demo。项目名、包导入根和服务身份是三个不同概念。

## 阶段 0　冻结范围和可恢复基线

规划时本仓 `main@b0f85dd2594fcede82a4242e1ebea64fef5ec420`，暂存为空，已跟踪的
`configs/app.local.toml` 存在本地修改。目标同级目录 `../fastapi-fullstack` 当时不存在。
上轮 4A 快照早于架构减法，不能作为本次直接回退版本。

- [x] 核对当前分支、HEAD、暂存、未暂存、未跟踪及忽略路径，逐项区分任务范围和用户内容。
  本地配置只核对路径和状态，不打开、不复制、不暂存、不移除。保护 `.env`、`.secrets`、运行 TOML、
  前端用户内容、`runtime/` 证据和其他任务产物。不要为实施切换分支或创建额外 worktree。
- [x] 记录当前版本和待改文件的相对路径、模式及摘要。隔离副本从当前工作树的安全白名单复制，
  包括静态数据、构建文件和模板，排除旧配置与凭据。确认未提交的相关内容有恢复依据。旧提交中也有
  `configs/app.local.toml`，不要直接解出整个提交。Git 导出规则可能排除文件，按清单实测还原。
- [x] 建立使用方和导出清单，覆盖普通及延迟导入、动态字符串、重导出、测试替换、脚本、镜像、部署清单、
  文档及可获得的仓外调用证据。核对新包名与实际环境是否冲突，记录无法确认的外部消费者。
- [x] 在干净临时副本从 `backend/` 按阶段 6 命令重跑基线。保存节点、安装组合、锁定包版本、路由、
  Alembic head 与静态诊断。上轮记录为 12 种安装组合、33 个独立消费者、42 项 Agent 专项测试，
  仅供比较。Ruff 格式、Black、mypy 有历史失败，按路径与错误码对照，不将历史失败当成本轮通过。

**退出条件**　核准迁移范围、破坏性接口处理和恢复点后再实施。若基线漂移，先更新差异表。每阶段先在隔离
副本验证，再核实真实工作区未被他人修改。各阶段由一个会话更新本计划，独立复核后在对应项下记录
版本或文件清单、命令、环境、结果、未覆盖项和可回退边界。部分完成保持未勾选。

**执行与独立复核记录**　在上述 HEAD 核对工作树，按跟踪清单排除根 configs 和日志，加入未跟踪计划（原始 SHA-256 为
`3e2f4234396206533c0c614889e04dc947be92134796e097c8262c4a2b9aee82`）。逐文件比对副本路径、模式和 SHA-256。
源码可按 HEAD 的对应路径还原，真实运行文件不在副本。未发现虚拟环境同名 libs。仓外使用情况未知，用户接受导入中断。
复核普通导入、惰性导出、测试复制与子进程、镜像白名单、历史链接，使用方对应下列阶段清单。
macOS arm64、uv 0.13.15、Python 3.14.7 离线按阶段 6 旧路径执行，收集 1099，非集成 1070 通过，
无示例 196 通过，12 种安装及 33 个独立消费者通过。核心 4 个认证操作和 2 个健康入口，示例新增 4 个操作。
`alembic heads` 为 core_0002。Ruff check 通过，Ruff format 34 文件、Black 42 文件需格式化，mypy 40 文件 105 错误。
节点、诊断及版本在清理前已按映射对比，结果见阶段 6。

## 阶段 1　从本仓移出 Agent 执行器

- [x] 复查 `pkg.agents`、`ReActAgent`、`AgentRunRuntime`、Checkpoint 编解码、工具 ID 注入及事件消费者。
  规划时本仓五份 Python 实现与同级 `agent-assistant` 的本地标签 `reference/full-implementation`
  （`48d8bf6ee9b181e18c26a2b907214a9d33dcccdf`）中 `backend/pkg/agents/` 逐字节一致。
  同级仓只用于可选历史核验，不成为安装、测试或运行前提。本仓原提交也是还原依据。
- [x] 按获准清单退出 `backend/pkg/agents/` 和 `backend/tests/agents/`。盘点测试中的通用断言，
  仍保护 LLM 客户端、结构化输出或工具参数边界的断言移交其实际所有者。仅属于删除协议的用例记录退出理由。
- [x] 同步 `tests/pkg/consumer.py`、`tests/pkg/test_consumers.py` 的 `agents` 操作和 CASES，
  在 `tests/check_install.py` 的 `ai` 组合中只移除 `agents` 操作。保留 `openai embedder milvus` 验证、
  `ai = llm + vector` 聚合、`celery` 组合和 scheduler 消费验证。检查根与后端 README、公共库文档及历史计划。
- [x] 在隔离环境确认核心与 HTTP 均可收集及启动，`pkg.agents` 不再来自本仓，独立消费脚本不再选择 agents。
  对比预计退出的 42 项专项测试与 1 个消费者节点，并解释其他差异。保持原有可选模块导入隔离。

**退出条件**　不存在对已移除 Agent 的活动依赖，不触及同级项目。迁移说明明确原包的导入、托管运行、
工具重放和持久化格式已退出支持，不承诺独立教学 Demo 能恢复旧执行现场。特别注明即使不传 `runtime`，旧执行器
也可能向声明为 `IDEMPOTENT` 的工具传入 `_agent_tool_call_id`，模型的 `call_id` 不能取代该业务幂等键。

**执行与独立复核记录**　逐项比较 pytest 收集结果，1099 → 1056，仅移除 42 个执行器协议用例和 agents 消费者。LLMReactActionMaker 使用替身验证旧执行协议，没有独立客户端断言需迁移。复查无业务导入，find_spec 确认旧执行器不可用。复验 tests/llm、路由注册、HTTP 示例及冷导入，50 通过、6 集成待后验，ai 组合独立通过。回退须同时还原执行器、专项测试及消费矩阵。

## 阶段 2　调整应用内部工具归属

- [x] 签名装配改到 `app.infra.signature`。更新 `app/main.py`、`app/dependencies/auth.py`、
  `tests/api/test_internal_auth.py`、`tests/lifecycle/test_signature_lifecycle.py`、ORM 集成与日志测试。
  复查 `app/infra/__init__.py` 的数据库、Redis 导入，避免导入签名时引入环、初始化资源或读取配置。
- [x] `stream_with_chunk_control` 改到 `app.core.stream`。更新 `tests/api/test_stream_timeout.py` 及活动文档。
  保留 SSE 超时错误帧、非 SSE 异常、取消传递和迭代结束行为，不使公共库反向依赖应用。
- [x] 替换 `tests/architecture/test_import_isolation.py` 中对 `app.utils` 的模块枚举与测试参数，
  保留原探针对可选 SDK 和日志初始化的检查，分别对两个新模块执行冷导入，验证不读配置、不连接、不启动后台资源。检查旧模块字符串及 mock 目标后
  退出空包。应用初始化、重复生命周期、签名缺失或错误、合法签名、流首块和超时均需覆盖。

**退出条件**　没有依赖旧 `app.utils` 的活动调用。保持阶段 1 后的 `pkg.*` 导入到阶段 3 一次切换，
避免先后出现 `pkg.utils`、`libs.toolkit` 等短期公共接口。

**执行与独立复核记录**　签名装配和流工具按表移动，复查 mock 与导入路径无残留。冷导入分别检查两个新模块，增加后台线程观察。复验 tests/api、tests/lifecycle、tests/logger、冷导入合计 204 通过，应用与探针 Ruff 检查通过。回退时同步恢复模块和调用方。

## 阶段 3　精简 toolkit，统一迁到 libs

### 3A 按职责精简工具

已在旧路径验证后直接迁移。查过活动源码、测试、独立消费者、文档和直接依赖，下表退出项没有找到定义外的调用。
仓外消费者未知，旧工具可在 `b0f85dd:backend/pkg/toolkit/` 查阅。迁移不重算已有数据。

| 模块 | 保留 | 退出与替代 |
| --- | --- | --- |
| json、float | orjson_dumps_bytes、orjson_dumps、orjson_loads、is_safe_float_range，保留 Decimal 判定和内部处理器 | 无，smart_types 仍依赖范围判定 |
| timer | format_iso_datetime、parse_iso_string、utc_now_naive | convert_to_utc 需区分 naive 按 UTC 标记与 aware 转时区，get_utc_timestamp 可取整数秒 |
| string | mask_string、escape_control_chars、escape_like_pattern 及内部转义 | hash_to_int 依赖 xxh64，已有哈希只能沿用原算法。generate_unique_filename 可按需拼接 UUID。template_substitute 需区分 Template 的安全与严格替换。validate_phone_number 属地区策略。build_url 可用 urllib.parse 并显式指定默认主机和路径 |
| dict | 无 | extract_dict 用键筛选，deep_compare_dict 对限定的 dict 或 None 用相等比较，其他输入需先校验 |
| list | 无 | unique_list 用 dict.fromkeys 保序并按需过滤 None。unique_iterable 对集合排序。ensure_list 区分 None、列表与单值。diff_list 和 merge_list 分别为无序对称差与并集，集合及去重均要求元素可哈希 |
| exc、middleware、grpc | format_exception_traceback、BaseMiddlewareContext、GrpcChannel | 无，按子模块使用，不在根导入 SDK |

- [x] 输出逐函数去留表和依赖变化。确认无法证明安全退出或仍有独立价值的函数保留并记录理由。
- [x] 在旧路径跑通工具及关联测试，确认保留的公共能力未变。保留 `grpc_channel` 等独立消费者。
  `libs.logger` 依赖时间工具，gRPC 工具使用 logger，严禁包根批量导入形成循环。

### 3B　切换导入根及配套工程

- [x] 一次迁移 `pkg → libs` 与 `pkg.toolkit → libs.utils`，同步 `tests/pkg → tests/libs` 与
  `tests/toolkit → tests/libs/utils`。保留包初始化、类型与延迟导出、脚本可执行位、字符匹配字典等资源。
  禁止全局无差别替换 `pkg` 或 `toolkit`，尤其保留标准库 `pkgutil`、第三方包名、旧版本测试负例和历史证据。
- [x] 逐批核对 `app/`、`libs/`、`entrypoints/`、迁移环境、`conftest.py`、HTTP 示例和所有测试。
  覆盖 `from pkg import …`、局部 import、`importlib`、`sys.modules`、patch 目标、模块限定名、
  子进程脚本与路径拼接。已使用的迁移 revision 不重写，若有旧导入或持久化类型路径须先解决兼容边界。
- [x] 更新 `tests/architecture/test_dependencies.py` 的扫描根、禁止反向依赖、字符串导入及正反例。
  新增旧根回流检测。核对冷导入隔离测试、`tests/orm/test_application_integration.py`、
  `tests/support/deployment.py` 和 `examples/api/tests/conftest.py` 的临时工程复制清单。
- [x] `tests/test_collection_isolation.py` 的参数字符串与真实父模块断言同步切换。
  `tests/orm/test_migrations_integration.py` 的临时 Alembic 脚本要改用 `libs.database`，
  同时断言生成的 JSONB revision 不引用 `libs.database`、`pkg.database` 或 `app.models`。
  保留原有离线 SQL、空库升级、错历史、回滚、漂移和注册唯一性验证。
- [x] 同步 `tests/check_install.py` 中 runpy 入口、`tests/libs/test_consumers.py` 中目标根、
  `LOG_PACKAGES` 与 CASES 的复制目录、`tests/libs/consumer.py` 的延迟导入及禁用模块断言。
  迁移 `test_fixed_settings.py`、补充测试包标识并核实脚本 `ROOT` 相对层级不变，防止直接运行时将 `tests/libs` 当成运行库。
  确认每项在只有所需 libs 子目录的全新环境可运行，检查真实模块路径来自该副本，不能被开发环境同名包遮蔽。
- [x] 同步 `backend/Dockerfile` 的 COPY 和 `backend/.dockerignore` 的放行与排除规则，核对镜像内
  `/app/libs`、字典与入口，排除旧根、示例、运行配置和凭据。更新现行使用指南、目录职责说明与约束。
- [x] 比较迁移前后导入面及测试节点映射。规范化旧路径后核对质量基线，保留冷导入和错误依赖负例，
  核验无示例环境仍可运行，禁止以缩小收集范围通过检查。

**阶段复验**　在干净的全量开发副本从 `backend/` 执行。用原有 JSON、类型、数据库与 gRPC 测试覆盖
工具迁移，最后一行会新建独立环境，需具备本地缓存或依赖源。一次成功的全量安装不能证明最小消费成立。

```bash
uv run --locked --all-extras --group dev python -m pytest tests/libs tests/architecture tests/test_collection_isolation.py tests/api tests/lifecycle examples/api -m "not integration"
uv run --locked --all-extras --group dev python tests/libs/test_consumers.py json types database grpc_channel llm openai embedder vectors milvus celery scheduler
```

**退出条件**　仓库仅维护 `libs.*` 一套公共入口。新库不依赖 `app`、`entrypoints`、迁移工程、示例或测试。
真实消费者对保留的五个可选包及工具子模块可独立安装，不需要其他仓库。

**执行与独立复核记录**　先在旧路径跑工具、类型与消费者，122 通过。离线 uv lock 仅移除 xxhash 3.6.0。迁移后按上述命令 296 通过、2 集成未选，11 项独立通过。复核后补充真实模块来源和无 xxhash 转义断言，全部 32 个独立环境通过。收集 1059，按路径与参数编号归一后无遗漏，新增流探针及两个旧根负例。Ruff check 通过，mypy 34 文件 88 错误，按路径和代码无新增。镜像与集成见阶段 6。回退需成组还原目录、测试、锁和构建清单。

## 阶段 4　更名项目标识和新建环境默认值

以下为本次采用的命名。修改模板不代表现有服务切换。
先完成代码和配置模板内部的一致性验证，再处理物理目录与远程位置。

| 层面 | 当前值 | 目标或处理方式 |
| --- | --- | --- |
| 仓库名、本机目录名、Python 项目名 | `agent-backend` | `fastapi-fullstack`，目录与远程分阶段处理。导入根仍为 `app`、`libs` |
| 核心和 HTTP 的展示标题 | `agent-backend` | `FastAPI Fullstack`，核对 OpenAPI 元信息 |
| 新核心实例 `app.name`、`otel.service_name` | `agent-backend` | `fastapi-fullstack-backend`，HTTP 身份和服务名仍为 `http` |
| 新库模板 | `agent_backend` | `fastapi_fullstack`，HTTP 继续用隔离的 `http` 库 |
| Compose 项目、镜像 | `agent-backend`、`agent-backend:prod` | `fastapi-fullstack`、`fastapi-fullstack-backend:prod`，主机默认回环 8000 |
| 镜像变量、镜像标签键 | `AGENT_BACKEND_IMAGE`、`io.agent-backend.application` | `BACKEND_IMAGE`、`io.fastapi-fullstack.application`，逻辑应用标识和标签值仍为 `core` |

- [x] 同步 `backend/pyproject.toml` 的项目名、描述、`ai` 和 `storage` 两处自引用，核对 `uv.lock` 及
  安装检查。保留 `package = false`、Python 3.14、uv 及可选安装方式。对比包名与版本，解释每项额外变化，
  确认不会意外从索引安装旧项目。保持 `scripts/backend`、`entrypoints.api:app` 及相对工程路径。
- [x] 更新根及后端 README、前端预留说明、两份 `configs/app.example.toml`、测试模板、认证命名空间、
  日志、追踪、发布清单样例和技术文档。更新 `backend/conftest.py` 及测试中真实预期，保留人为命名的隔离用例。
  前端仍可单独接收 OpenAPI 信息，不新增依赖、构建任务或占位服务。
- [x] 同步 `.env.compose.example`、`compose.yaml`、Dockerfile 标签与 `backend/entrypoints/deploy.py` 实际探针。
  保持 `BACKEND_CONFIG_DIR` 唯一配置根、非 root、只读挂载、单 Uvicorn Worker、控制台与 Docker local 日志。
  明确新旧变量混用、缺失变量、错误标签和错误挂载的行为，禁止静默选用意外镜像。预检失败不得执行迁移或启动。
- [x] 记录已有使用方迁移方式。`app.name:app.environment` 决定会话和动态规则前缀。已有部署默认显式保留原
  身份、环境、服务名与库名，核对旧会话和禁用规则仍可读取。新身份仅在独立环境验证隔离。不能默认切换旧库、
  复制令牌、清理 Redis 或混用两套规则。若需真实身份切换，单列规则预置、用户重新登录、监控和回退窗口。
- [x] 对已有部署使用成套版本的镜像、预检脚本、配置和独立发布清单。新预检须拒绝错误标签。
  更新 `tests/support/deployment.py` 和 `tests/architecture/test_release.py` 的镜像探针、名称、库名及负例，
  同步 `tests/orm/test_application_integration.py` 的实际日志身份和会话断言。旧版回切使用旧版预检和原清单，不能只回退代码。Compose 项目改名会形成另一组资源，
  验收只使用唯一临时项目名和空闲端口，禁止停止旧项目。

**身份验证**　用本轮合成凭据在独占的临时 PostgreSQL 与 Redis 上执行，不连接旧环境。
先以旧名称和固定环境签发会话、写入测试禁用规则。换用新工程代码并显式保持旧身份时，两者仍应生效。
再在同一隔离 Redis 用新身份运行，旧 Token 应拒绝，旧规则不得被误读。写入新身份规则后验证只作用于新身份。
新旧配置和实例分别走独立预检。HTTP 示例的独立身份和数据库不变，不能被核心配置覆盖。

**退出条件**　模板、安装元数据、容器与预检一致。独立验收证明旧运行身份可显式保留，新默认身份不串用旧会话或规则。
历史验收和来源信息保留原名，现行命令不依赖旧目录名。

**执行与独立复核记录**　离线重锁复核，项目自引用均改名，除阶段 3 移除 xxhash 外注册表依赖版本不变。架构、配置与 HTTP 示例非集成 252 通过。补充错误镜像、旧标签与身份不一致负例。临时 PostgreSQL、Redis 上验证旧身份重启、切换、回切和动态禁用规则，HTTP 模板与回切响应码加强后复验 2 通过。两套身份在新镜像分别通过预检。Compose 仅旧变量失败，新旧并存取新值并校验独立清单。操作与回退见根 README。

## 阶段 5　物理目录与远程仓库切换

- [x] 本地先在仓库外、目录末级为 `fastapi-fullstack` 的干净副本验证相对路径、脚本、测试和镜像构建。
  记录实际 Git 根、当前会话、打开的编辑器、运行进程、工作树和路径依赖。目标冲突或存在链接时停止覆盖。
- [x] 实际目录更名须有对该操作的明确授权。先交付可恢复版本，在父目录执行受控迁移，保留 Git 历史和所有本机文件。
  从新路径重新打开工作区，再验证提交标识、分支、远程、计划入口、启动脚本和外部工具引用。用锁文件建立
  新的独立环境，不沿用可能嵌入旧绝对路径的虚拟环境，不删除旧环境或覆盖用户配置。
- [x] 远程操作另行确认仓库归属、目标名称可用性、访问权限、流水线、引用与克隆地址。
  未授权时保持远程及本地 remote 不变，不推送。若授权迁移，先验证服务端目标对应同一仓库，
  再更新授权范围内的本地地址，验证读取和上游跟踪，不依赖旧地址重定向。远程更名与推送分别处理。

**本地更名与独立复核**　目标名副本先前已验证脚本、测试和镜像构建。实际更名前确认同级目标不存在且无链接，
仅一个工作树，未发现运行中的 Docker 容器挂载旧目录。VS Code 和 Ruff 使用过旧路径。
从 `/Users/lilinze/Developer/local-workspace` 将 `agent-backend` 原地更名为 `fastapi-fullstack`。
从新路径重新打开 VS Code 并核验 Git 根。旧路径未保留链接。仓库根及 `.git` 的设备号和 inode 未变，
分支仍为 `main`，HEAD 仍为 `736d5dcab2e45e9463048164d68a54f8ec8d0358`，上游仍为 `origin/main`。
仅执行本地目录更名时，本地引用与 remote 地址摘要一致，未访问或更改远程仓库。原有本地配置修改保留，仅核对文件元数据和 Git 状态。

- **环境**　旧根和后端虚拟环境含旧绝对路径，分别保留在 Git 忽略的 `runtime/pre-rename-736d5dc/.venv`
  和 `runtime/pre-rename-736d5dc/backend/.venv`。仅供回切，不在新路径激活。新根执行
  `UV_OFFLINE=1 ./scripts/backend sync --locked --all-extras --group dev`，重建 `backend/.venv`。
  Python 3.14.7 的环境前缀指向新路径，新环境 bin 下的普通文件未发现旧绝对路径。
- **复验**　三个 Shell 入口语法检查、根目录 uv 转发和部署帮助通过。后端 `alembic heads` 为唯一
  `core_0002`。新路径收集 1066 项，非集成 1036 通过，30 项集成未选。另从新根运行
  `./scripts/backend run --no-sync python -B -m pytest -p no:cacheprovider tests/orm/test_application_integration.py examples/api/tests/test_live_http.py --run-postgresql-migrations -m integration`，
  本地临时 PostgreSQL、Redis 与真实 Uvicorn 共 7 项通过，覆盖核心与 HTTP 示例启动、认证、身份隔离和 SSE。
  本次目录更名未重建镜像，未重跑其余集成。
- **外部工具**　VS Code 已识别新目录。复核时 Codex 侧栏项目标签为 `fastapi-fullstack`，
  登记路径仍指向旧根。后续从新目录打开项目，不在旧路径新建同名目录。未修改客户端内部状态或会话归属。

**GitHub 更名与独立复核**　按授权将 `lilinzezzzzzz/agent-backend` 更名为
[lilinzezzzzzz/fastapi-fullstack](https://github.com/lilinzezzzzzz/fastapi-fullstack)。
更名前核对所有者与管理权限，目标名称查询返回 404。更名后通过新名称和仓库 ID 分别查询 GitHub，
确认 ID 仍为 `1002317451`，可见性仍为公开，默认分支仍为 `main`。更名前后 GitHub Actions 工作流数均为 0。

- 通过 `git remote set-url` 将本地 `origin` 更新为 `git@github.com:lilinzezzzzzz/fastapi-fullstack.git`。
  读写地址一致。通过新地址执行 `git ls-remote --symref origin HEAD refs/heads/main`，
  与 GitHub 分支 API 交叉核验，远端 `main` 保持在 `f3d8716fe7207fd70669c28637bb346152ba39bc`。
- 更名前后分别比较 `git ls-remote --refs origin` 排序后的摘要和本地 `git show-ref` 摘要，两者各自不变。
  本地 `main` 跟踪 `origin/main`，归档时领先两次提交（`b0f85dd`、`736d5dc`），没有落后提交。
  未执行推送，未验证写入。此次只调整仓库名称、remote 和文档，沿用上方本地更名后的应用复验结果。

## 阶段 6　独立复核、复验及交付

在目标布局的临时副本执行，工作目录为 `backend/`。以下命令以方案实施后的路径为准，实际结果见下方执行记录。
按不同安装组合隔离虚拟环境，清除继承的 `PYTHONPATH`、外部服务地址与运行凭据。仅从模板合成配置。
在阶段 0 对照时将 `tests/libs/` 换回 `tests/pkg/`，只执行当时已有的测试。

```bash
# 不含 examples 的副本
uv sync --locked --no-default-groups
uv run --no-sync python tests/check_install.py core
uv run --locked --group dev python -m pytest tests/api tests/architecture tests/lifecycle -m "not integration"

# 含 HTTP 示例和完整开发依赖的另一副本
uv run --locked --all-extras --group dev python -m pytest --collect-only -q
uv run --locked --all-extras --group dev python -m pytest -m "not integration"
uv run --locked --all-extras --group dev python tests/libs/test_consumers.py
uv run --locked --all-extras --group dev ruff check .
uv run --locked --all-extras --group dev ruff format --check .
uv run --locked --all-extras --group dev black --check .
uv run --locked --all-extras --group dev mypy .
```

- [x] 分别核验 `core`、`dev`、`llm`、`vector`、`ai`、`celery`、`identity`、`aliyun`、`s3`、`storage`、
  `chars`、`grpc`。逐组新建环境，按对应 extra 安装后执行 `uv run --no-sync python tests/check_install.py <组合名>`。
  核心使用默认依赖，dev 使用开发组。`tests/libs/test_consumers.py` 移除 agents 后预计 32 个原有用例，新增项另计。证明单个组件不需要完整应用或其他未选 SDK。
- [x] 独立复核 Git 差异及未跟踪新增文件。逐项检查路径映射、旧根负例、动态加载、迁移、包资源和依赖链。
  确认没有 `libs.agents` 或重复的顶层工具目录，迁移后仍能独立使用前述五个组件。对保留实现的每个测试减少
  给出理由和替代证据，逐文件对照类型与格式诊断。修订后复跑失败场景及相关组合。
- [x] 在本机 Docker Unix socket 与本地 `postgres:17`、`redis:7.4-alpine` 条件下，用独立资源运行
  `uv run --locked --all-extras --group dev python -m pytest tests/orm examples/api -m integration --run-postgresql-migrations -rs`。
  在无示例副本另验核心登录。核对唯一 head、重复迁移、错历史拒绝、认证、签名、SSE 断连和资源释放。
  Milvus 使用本轮专用实例与集合另跑向量集成，真实模型调用另需授权。记录实际选择和跳过原因。
- [x] 从目标布局重新构建核心镜像，在本地隔离 Compose 中核验默认与 `--app core` 预检、旧示例入口拒绝、
  镜像身份、挂载、迁移、注册、登录和登出。核心 4 个认证操作与 2 个健康入口保持不变，HTTP 示例独有
  4 个操作不得进入核心。分别从仓库根和 `backend/` 验证启动，核心启动无需 Node.js。
- [x] 复查当前文档、脚本、路径、约束与索引。交付新旧导入表、安装组合、测试差异、质量缺口、
  兼容性决定、实际目录与远程状态及回退版本。全部范围验收完成才移入 `plans/completed/` 并更新索引和相对链接。
  临时副本、容器和测试镜像只清理本轮自建资源，保留的恢复材料写清位置与用途。

**执行与独立复核记录**　按上方命令在目标名副本检查，使用锁定环境，重复运行采用 `uv run --no-sync`。
以 `b0f85dd` 为恢复点，按路径映射核对模式、脚本、静态字典、迁移历史、未跟踪文件和链接。
保留 Celery 的两个 `pkg_celery_worker_*` 信号注册标识，它们不参与 Python 导入。

| 验收 | 复核和复验结果 |
| --- | --- |
| 安装 | 12 种安装组合、32 个独立消费者通过。无示例副本 201 通过，另验无示例真实登录。仓库根脚本与后端 uv 两种启动均通过就绪和 OpenAPI 检查 |
| 收集与非集成 | 1099 − 43 + 6 = 1062。新增 1 个冷导入、2 个旧根负例、2 个发布负例和 1 个身份集成。归一后无遗漏。1032 通过，30 个集成另选 |
| 集成 | ORM 和 HTTP 24 通过，包含 SSE 断连、签名与迁移。另用基线代码签发会话再换新代码验证旧身份、切换与回切。Milvus 2.6.7 显式设置单机模式后独立实例 2 通过。4 个真实模型用例未调用，未授权外部请求 |
| 镜像 | 使用本机 Docker Unix socket，镜像字典、排除项、双身份挂载、两种核心预检、旧入口拒绝、迁移和认证全流程通过。复查发现临时副本残留空 app/utils 目录会形成命名空间包，清理后重建镜像，重验旧路径不可导入及 Compose 全流程 |
| 质量 | Ruff check 通过。修复 3 个新增格式问题，复跑全套非集成与消费者。Ruff format 仍有 34 文件、Black 42 文件，与基线路径一致。mypy 34 文件 88 错误，按路径与错误码无新增。未调整检查配置 |

首次验收时目录和远程均未切换，后续状态见阶段 5。回退使用基线相应路径成组恢复，独立保留本地配置和后续工作。

### 提交前审查修订与复验

以下记录补充阶段 2、4 和 6，保留上述首次验收的统计。基线为 `b0f85dd` 上的未提交迁移工作树。
在隔离副本按锁文件同步全量开发依赖，只用合成配置和本轮的 PostgreSQL、Redis 容器。

- **运行身份**　`tests/orm/test_application_integration.py` 依次验证原身份重启、只改
  `otel.service_name`、保持遥测名称只改 `app.name`，最后回切。会话和禁用规则只随应用身份变化。
  回切后旧令牌恢复可用，新令牌被拒绝。另在临时副本故意让规则按遥测名称读取，登录请求返回
  `40000`，触发期望 `40007` 的断言，确认测试能识别错误的键前缀。
- **流式工具**　`tests/api/test_stream_timeout.py` 保留 SSE 超时测试，新增非 SSE 超时、异常链、
  等待下一块期间调用方取消、正常结束四项。修正 `app/core/stream.py` 两处示例的 `chunk_timeout`
  参数并实际执行示例。排除文档字符串后比对语法树，运行逻辑未变。
- **复验**　在 `backend/` 运行 `uv run --no-sync python -m pytest --collect-only -q` 收集 1066 项，
  `uv run --no-sync python -m pytest -q -m "not integration"` 通过 1036 项，排除的 30 项集成中本轮单独复跑 5 项。
  `uv run --no-sync python -m pytest tests/api/test_stream_timeout.py tests/orm/test_application_integration.py --run-postgresql-migrations -q -rs`
  通过 10 项，包含上述 5 项集成与 5 项流式测试。三份 Python 文件的 Ruff check 和
  `mypy --follow-imports=silent` 通过，两份测试文件的 Ruff format、Black 检查通过。
  本轮未重跑镜像、Compose、Milvus 或真实模型。此次提交前复验时阶段 5 的实际目录与远程切换尚未进行。

### 规划时复核记录

已对照现有仓库及两个独立仓的本地提交复核，补入动态导入、临时工程复制、生成 SQL 与 revision、
序列化调用 ID、安装组合与双身份隔离的检查。历史资料按原执行版本引用，迁移后失效的链接改为附版本的路径说明，
不改写已有结果。规划时尚未执行验收，当前进度以上方各阶段记录为准。

## 回退条件

| 触发条件 | 处理 |
| --- | --- |
| 来源不可恢复、有额外用户改动或发现未知消费者 | 停止受影响的删除，保持原路径，先补清单和迁移说明。其余独立核对继续 |
| 工具行为、导入或独立安装回退 | 按阶段成组恢复代码、导出、测试、依赖锁和镜像清单。不得只恢复目录名。保护用户后续修改 |
| 配置身份冲突、会话隔离异常或预检失效 | 不启动目标，不改旧环境。回到匹配的模板、镜像和发布清单，重新验证读写对象 |
| 物理路径或远程切换中断 | 先核实实际目录和远程身份，避免重复执行。回切前确认目标空闲并取得对应授权。禁止覆盖、强推或整仓重置 |

按阶段保留可定位的变更集和验证证据。源码回退不代表能够恢复外部副作用、消息、数据库或缓存。
