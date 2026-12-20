# 阶段 0 · 重构前能力、配置与验证基线

本文记录 [架构重构计划](BACKEND_ARCHITECTURE_REFACTOR_EXECUTION_PLAN.md) 实施前的状态。进度只在主计划第 5 节维护。
源代码基线为 `f3d8716fe7207fd70669c28637bb346152ba39bc`，下文路径相对该版本的仓库根。
源码链接指向迁移后的对应文件，复现旧版以该提交及当时的阶段 0 测试为准。对照组只增加 `tests/architecture/`。没有迁移运行时代码、改变配置加载或连接实际业务服务。

## 1. 能力去向与回归入口

当前 [默认应用](../../backend/app/main.py) 由 `entrypoints.api:app` 装配，[路由注册](../../backend/app/routers/api/__init__.py)
仍包含业务示例。下表的去向是目标。依赖栏列出主要增量依赖，详细的最小依赖组合在阶段 2 实测。
测试路径相对 `tests/`，目标验收描述不代表本阶段已实测对应外部系统。

| 模块和去向 | 当前入口及主要依赖 | 资源与持久化 | 回归入口与验收行为 |
| --- | --- | --- | --- |
| 核心 API、认证与中间件 | `entrypoints/api.py`、`internal/controllers/api/auth.py`，FastAPI、Pydantic、SQLAlchemy、Redis、bcrypt、Loguru、OpenTelemetry | PostgreSQL 或轻量 SQLite、`user`、Redis 会话与访问规则，按需 OTLP | `api/test_auth.py`、`api/test_token_auth.py`、`api/test_internal_auth.py`、`middlewares/`、`lifecycle/`。单独校验匿名分组、签名和权限。1B 增加真实双用户资料与撤销验证，当前 `get_current_user` 仍返回占位资料 |
| 核心迁移和可选操作锁 | `alembic.ini`、`migrations/env.py`、`internal/services/scoped_operation_lock.py`，Alembic、asyncpg | PostgreSQL 单 head，`scoped_operation_locks` 仅归实际选用者 | `orm/test_postgresql_ddl.py`、`orm/test_migrations_integration.py`、`services/test_scoped_operation_lock.py`。空库升级、错误版本拒绝与并发行锁分开验证 |
| 4A · HTTP 实验 | `examples.api.app:create_demo_app`，另有待迁出的 `/v1/user/hello-world` | 继承核心资源，无自有表，含后台任务、异常与 SSE | `api/test_demo_app.py`、`api/test_route_registration.py`。保留 Hello World 的 Token 边界，普通流首事件、超时、断连与核心不暴露示例分别验证 |
| 4A · 身份应用 | `/v1/auth/wechat/login`、`internal/services/auth.py`、`pkg/identity_provider/`，HTTP 客户端 | 微信提供商、会话缓存、`user` 和 `external_identity` | `services/test_auth_wechat.py`、`services/test_external_identity_login.py`、`identity_provider/`。模拟身份错配与并发首登，核心不要求提供商凭据 |
| 4B · 异步任务 | `/v1/celery-tasks`、`internal.infra.celery.application:celery_app`、`internal/tasks/`，Celery、Kombu、APScheduler | `user`、`celery_task_record`、Redis broker 和结果存储，唯一 Beat。任务名与调度还见 `tasks/constants.py`、`tasks/scheduler.py`（均在 `internal/` 内） | `api/test_celery_task.py`、`celery/`、`tasks/`、`dao/test_celery_task*`、`services/test_celery_task_service.py`。另测真实领取、取消、超时、重复投递与状态收敛，移出加法、邮件、同步等演示调度 |
| 4C · AI 助手 | `/v1/agent`、`internal/agents/`、`internal/services/agents/` 和 `internal/services/order.py`，OpenAI 客户端和通用 Agent | `user`、`agent_session`、`agent_message`、`agent_run`、`agent_run_step`、`agent_run_attempt`、`agent_run_checkpoint`、`agent_audit`，Redis 确认令牌、结果、锁 | `api/test_agent*.py`、`services/test_agent*.py`、`cache/test_agent_action.py`。订单与支付路由、开票确认、幂等、审计、打断、执行权及同版跨副本恢复 |
| 4C · 受控检索 | `/v1/rag/answer`、`/v1/internal/rag/external-runs` 和订单、支付工具。依赖 Embedding、Milvus 和 LLM | 向量集合及证据元数据。`internal/dao/rag.py` 目前返回空映射，无知识库 ORM 表 | `api/test_rag_api.py`、`services/test_rag_service.py`、`vector/repositories/test_chunks.py`。核对请求范围与允许范围求交、空证据、引用与各入口字段可见性 |
| 独立 LLM 和 MCP 演示 | `examples/llm/func_call/function_call.py`，`examples/llm/mcp/` 下的 `mcp_server_sse.py`、`mcp_client_sse.py`、`mcp_llm_bridge_sse.py` | OpenAI SDK、MCP SDK、回环 SSE、显式模型凭据，无业务表 | 当前没有对应脚本的独立端到端测试。阶段 4 补工具参数、未知工具、循环上限、断连和模拟副作用。`llm/` 的客户端测试不能替代 |
| 公共包 | `pkg/` 中的数据库、缓存、配置、日志、并发、身份、Agent、LLM、向量和存储等 | 按调用者提供资源。Milvus、OpenAI、OSS、S3 具体实现分别依赖 pymilvus、openai、oss2、boto3 | `agents/`、`llm/`、`embeddings/`、`vector/`、`orm/`、`logger/`、`concurrency/`。剔除业务适配测试后按主计划第 4.1 节验证最小消费者 |

当前 11 张 ORM 表集中在 [模型注册](../../backend/app/models/__init__.py)和基线提交的初始迁移 `migrations/versions/20261104_0001_initial_schema.py`。
`user` 在多个目标应用中复用定义，表的实际归属按各自新库核对。应用级稳定状态由应用存储后端维护。

## 2. 配置字段与读取方

通过解析版本库中 `configs/app.{local,dev,test,prod}.toml` 的键名盘点，嵌套表展开，数组按一个叶子字段计。
四份分别有 **79、78、77、77** 项，并集 79 项。`log.base_dir` 只在 local，`otel.exporter_otlp_traces_endpoint`
只在 local 和 dev，其余 77 项共有。以下使用表名前缀加相对字段名列全并集，不记录本机值。
[配置模型](../../backend/app/config.py)统一读取和校验。括号标明阶段 3 或 4 的处理方向。

| TOML 前缀 | 字段 | 主要读取方及去向 |
| --- | --- | --- |
| 根 | `debug` | `internal/app.py`、`internal/infra/database/connection.py`（显式开关） |
| `app` | `title`、`version`、`docs_enabled`、`redoc_enabled`、`openapi_enabled`、`docs_path`、`redoc_path`、`openapi_path` | 应用工厂与路径冲突检查。新增 `name`、`environment`，展示信息与部署身份分开 |
| `log` | `format`、`base_dir`、`write_to_file`、`write_to_console` | API lifespan、`internal/infra/logging.py`、Celery 生命周期。容器统一结构化控制台输出 |
| `config_echo` | `reveal_secrets` | `_echo_loaded_config`（淘汰明文回显） |
| `otel` | `tracing_enabled`、`operation_spans_enabled`、`metrics_enabled`、`logs_enabled`、`auto_configure`、`service_name`、`exporter_otlp_traces_endpoint`、`exporter_otlp_timeout_seconds` | 应用工厂、中间件、API 与 Celery 生命周期（可观测性） |
| `auth` | `jwt.algorithm`、`access_token.expire_seconds` | 模型声明。未见当前会话链路读取这两项，`internal/services/auth.py` 另用 `TOKEN_EXPIRE_SECONDS`。1B 核对实际策略，勿把声明当作已生效 |
| `cors` | `origins` | `internal/app.py` 中间件装配 |
| `endpoint_guard` | `enabled`、`source`、`rules`、`redis_key`、`cache_ttl_seconds`、`fail_open` | `internal/middlewares/endpoint_guard.py` 及规则缓存 |
| `db` | `type`、`host`、`port`、`username`、`database`、`echo`、`sqlite.busy_timeout_ms`、`sqlite.allow_create`、`sqlite.explicit_transactions` | 连接 URI、API、任务级资源和在线 Alembic。模型另支持 `read_replica.{host,port,username,database}`，四份文件均未启用该组 |
| `redis` | `host`、`db`、`port` | `settings.redis_url` 供连接池和 Celery 应用使用（后续分离） |
| `wechat` | `grant_type` | 微信登录（4A） |
| `celery` | `idempotency_enabled`、`execution_deadline_grace_seconds`、`queue_start_timeout_seconds`、`publish_confirm_timeout_seconds`、`publish_reconciler_interval_seconds`、`orphan_fence_seconds`、`reconciler_beat_enabled`、`reconciler_interval_seconds`、`reconciler_batch_size`、`reconciler_queue`、`task_max_payload_bytes` | 任务路由、Beat、领取、超时维护与 API 服务（4B） |
| `agent` | `action_confirmation_seconds`、`action_idempotency_seconds`、`lease_seconds`、`control_poll_seconds`、`cancel_grace_seconds`、`stream_buffer_size`、`checkpoint_max_bytes`、`llm_timeout_seconds` | `internal/services/order.py`、执行与存储、流式路由、LLM 工厂（4C，客户端超时解耦） |
| `rag` | `allowed_domains`、`allowed_kb_ids`、`max_context_chars` | `internal/services/rag.py`（4C） |
| `llm` | `default_provider`、`mimo.base_url`、`mimo.model`、`deepseek.base_url`、`deepseek.model` | `internal/infra/llm/client.py`（可选客户端） |
| `embedding` | `provider`、`base_url`、`model`、`dimension`、`timeout_seconds` | `internal/infra/embedding/client.py`（可选客户端） |
| `milvus` | `uri`、`db_name`、`timeout_seconds` | `internal/rag/repositories/chunk_vector.py`（4C） |

### 其他来源、消费方与淘汰项

| 类型 | 现有字段与消费方 | 后续处理 |
| --- | --- | --- |
| 密钥模板 | [.secrets.example](../../backend/.secrets.example)中启用 9 个字段。`AES_SECRET` 供密码解密，`JWT_SECRET` 供内部签名，`DB_PASSWORD`、`REDIS_PASSWORD` 供连接装配。另有可选的 `DB_READ_PASSWORD`，模板中为注释 | 对照 `SecretsSettings` 和 `SECRET_FILE_KEYS` 保留字段隔离。模板中注释的支付宝字段不在当前允许集合内，`LLM_DEFAULT_PROVIDER` 属于普通参数 |
| 按能力划分的凭据 | `WECHAT_APP_ID`、`WECHAT_APP_SECRET` 供登录，`LLM_MIMO_API_KEY`、`LLM_DEEPSEEK_API_KEY`、`EMBEDDING_API_KEY` 供客户端 | 上述 9 个启用字段中的 5 个迁出必备核心配置。独立 LLM 脚本另读 `DEEPSEEK_API_KEY`，与应用配置分开 |
| 环境选择 | `APP_ENV` 在进程与根 `.env` 冲突时拒绝启动，`settings.app_env` 还用于 Celery 日志 | 阶段 3 改固定路径与身份字段。同步 [配置隔离](../../backend/tests/test_settings_isolation.py)、[迁移测试](../../backend/tests/orm/test_migrations_integration.py)、[模型集成测试](../../backend/examples/apps/ai_assistant/tests/test_live_provider.py)及数据库版本提示。模型集成测试中还存在旧式环境文件拼接 |
| 编排和扩容 | [.env.compose.example](../../.env.compose.example) 与 [compose.yaml](../../compose.yaml) 使用 `COMPOSE_PROJECT_NAME`、`AGENT_BACKEND_IMAGE`、`API_PORT`、`API_CPUS`、`API_MEMORY_LIMIT`、`API_WORKERS`、`APP_ENV`、`APP_SECRETS_FILE` | 1A 端口移到代理、取消进程数开关。3 取消环境选择与独立密钥路径参数，改用 `BACKEND_CONFIG_DIR`。保留项目、镜像和资源预算 |
| 进程和日志 | `entrypoints/run_api.sh`、`uvicorn_logging.json`、`run_celery_worker.sh`。任务独立读取 `CELERY_LOG_LEVEL`、`CELERY_CONCURRENCY`、`CELERY_QUEUES`。旧容器日志为 journald | 1A 按主计划移除 `deploy/journald/agent-backend.conf` 与 `scripts/verify_journald.sh`，切换 Docker local。同步 [README](../../README.md)、[日志说明](../../docs/logging/log_rotation.md)、[迁移指南](../../docs/development/database_migrations.md)及实验入口说明。任务并发与 API 副本分别管理 |

## 3. 验证记录

macOS arm64，Python 3.14.7、uv 0.13.15、pytest 9.0.2。复用本机现有虚拟环境，核对主要依赖与 `uv.lock`，
未重新安装。各次调用用 `uv run --offline --no-sync` 启动，子进程沿用同一解释器。源码和配置隔离，依赖并非最小安装。

- 在 `mktemp -d /tmp/agent-task.XXXXXX` 下建立副本。复制提交中的 Python 包、入口、测试、迁移、四份 TOML 和密钥模板、项目清单与锁文件。使用 `git ls-files` 核对清单，单用 `git archive` 会因 [.gitattributes](../../.gitattributes) 的 `export-ignore` 漏掉测试。排除实际 `.env`、`.secrets`、未提交配置和原虚拟环境目录。
- 每次以副本为工作目录，在新进程清除继承的业务和测试环境变量，使用临时 HOME、TMPDIR。在首次项目导入前用 Python 审计钩子观察文件打开，拒绝源工作区非虚拟环境文件读取和应用向外连接。受监测主进程未记录被阻止的外连。钩子不等同于系统网络隔离，不覆盖所有原生库和孙进程。
- 无配置组不提供环境选择与凭据。合成组使用仓库测试 TOML，临时 `.env` 只选择 test，`.secrets` 由 [测试辅助函数](../../backend/tests/config/test_config.py#L294)生成。启动组另在临时测试 TOML 选择 SQLite 内存库，关闭任务幂等、定时收敛及 tracing。配置内容和原始日志不入库。
- 另用同一测试模块的 `_base_env_values()` 与 `_write_app_config()` 生成独立的测试 TOML，补齐仓库模板检查的应用标题、版本和 SQLite 分组，外部地址改为回环占位并关闭 tracing。与合成凭据配套，复跑新增测试后的离线回归，同为 1,162 通过、32 排除。

### 结果及责任阶段

| 检查 | 实测结果 | 后续验证 |
| --- | --- | --- |
| 无配置独立导入 | `internal.services.auth` 成功但加载 `internal.services.rag` 和 `pymilvus`。`pkg.vectors.contracts` 导入同样加载 `pymilvus`。另以审计钩子模拟缺失该 SDK，两次均抛出 `ModuleNotFoundError` | 1B 解除认证导入 RAG，2 解除通用协议导入具体 SDK。将下方观察项收紧成断言，另用最小安装复测 |
| 无配置单独收集 | `tests/api/test_auth.py` 与 `tests/tasks/test_celery_tasks.py` 各自退出 2。无环境选择时缺 `APP_ENV`，仅给 test 选择时缺 `.secrets`。单独导入 `internal.controllers.api.auth` 与 `internal.tasks.constants` 也失败 | 1B 分离路由、任务常量、调度和进程装配。两条路径均须在无凭据时收集成功 |
| 无配置全量 | 原版收集 1,089 项伴随 6 个错误，离线执行同样在收集时退出 2，未执行测试。加入架构测试后收集 1,111 项，两条全量命令仍因同样 6 个模块退出 2 | 1B 复测全量收集和离线执行，3 复测切换后的固定文件入口。不要把部分收集数当作通过数 |
| 合成配置全量 | 原版收集 1,172 项，离线 1,140 通过、32 排除。加入架构测试后收集 1,194 项，离线 1,162 通过、32 排除。单独收集认证 9 项、任务 13 项 | 保留完整环境对照，1A 查迁移影响，4 分别复测独立示例，5 验证最小环境 |
| 无配置实际启动 | 两个 Uvicorn 目标都在配置 `loguru` handler 时退出 1，目标模块尚未导入 | 3 使用独立引导日志。缺自身配置仍应拒绝运行，缺其他应用配置不影响目标启动 |
| 合成配置实际启动 | 核心与实验应用分别在回环随机端口启动，`GET /openapi.json` 均返回 200，分别包含 22 和 28 个路径。登录路径均存在，实验 SSE 路径只在后者出现。发送 SIGTERM 后均记录完整关闭 | 仅证实入口、生命周期和路由隔离。未验证 Redis 可用性、真实业务读写、部署、真实 SSE 和模型 |

认证收集链为 `internal.controllers.api → celery_task → internal.tasks.constants` 的父包初始化。
任务测试导入 `internal.infra.celery.application`。两者均进入 [调度模块顶层](../../backend/examples/apps/celery_tasks/tasks/scheduler.py)并读取 Settings。
全量时首先报错的路由消费者为 `tests/api/test_agent.py`，其余为 `tests/celery/test_worker_startup.py` 和
`tests/tasks/` 下的 `test_celery_idempotency_demo.py`、`test_celery_reconciler.py`、`test_celery_tasks.py`、
`test_celery_tasks_integration.py`。单独与全量收集的首个消费者不同。日志链为
[Uvicorn handler](../../backend/entrypoints/uvicorn_logging.json#L6) → [初始化 Settings](../../backend/app/infra/logging.py#L11) → 环境选择。

### 重放与检查边界

以下命令在准备好的临时副本根执行，指定已有 dev 环境，按前述分组分别运行。负例须核对失败原因。
重放时指定 `UV_PROJECT_ENVIRONMENT` 为已有虚拟环境的绝对路径，清除 `APP_ENV` 及业务配置变量，临时目录内设置 HOME 和 TMPDIR。测试实际使用 `pytest.main` 配合前述审计钩子，命令给出等价选择范围。两个服务依次启动，观察实际回环端口，
读取 OpenAPI 后终止本次进程。仅使用合成输入，禁止使用开发者目录作为运行根。

```bash
uv run --offline --no-sync python -m pytest -q -s tests/architecture
uv run --offline --no-sync python -m pytest --collect-only -q tests/api/test_auth.py
uv run --offline --no-sync python -m pytest --collect-only -q tests/tasks/test_celery_tasks.py
uv run --offline --no-sync python -m pytest --collect-only -q
uv run --offline --no-sync python -m pytest -q -m "not integration"
uv run --offline --no-sync python -m uvicorn entrypoints.api:app --host 127.0.0.1 --port 0 --log-config entrypoints/uvicorn_logging.json
uv run --offline --no-sync python -m uvicorn examples.api.app:create_demo_app --factory --host 127.0.0.1 --port 0 --log-config entrypoints/uvicorn_logging.json
```

- [静态检查](../../backend/tests/architecture/test_dependencies.py)扫描当前运行目录中 228 个 Python 文件，并核对 Uvicorn 日志工厂。覆盖显式与相对导入、函数体、常用字面量动态导入和 Celery 模块清单。违规样例须命中对应原因，合法样例含业务 Agent Router。运行时构造的模块名和任意别名不在完整覆盖范围。
- [独立进程检查](../../backend/tests/architecture/test_import_isolation.py)仅复制 Python 源码，检查模块来源、配置访问、网络尝试及禁止的包依赖。使用 `-s` 查看可选依赖观察值。两项已有耦合没有写成必须保持的行为。
- 新增架构测试单跑 22 项通过。`ruff check .` 在前后两个版本均通过。`mypy .` 均有 61 个文件、475 个错误，`ruff format --check .` 均报 40 个文件，`black --check --workers 1 .` 均报 63 个文件。保留原基线，不批量重排或压制诊断。对照源码目录和新增测试目录，mypy 诊断、两种格式检查的待处理文件集合均未增加。新增目录单独执行 mypy、Ruff 检查及格式检查、Black 检查均通过。
- 独立复核发现的字面量解析漏判已修复。补测含类型注解的 Celery 清单、`name=` 关键字、`__package__` 和显式包名的相对动态导入，同时确认合法 Agent 路由不会误报。
