# AI Assistant 独立建仓执行计划

> 以下业务路径和命令为原拆分阶段记录。完整实现见本地 agent-assistant 的 `reference/full-implementation` 标签。原验收缺口继续保留。

从 `agent-backend` 的同一份只读基线派生 `agent-assistant`，接收 `backend/examples/apps/ai_assistant/`
的完整业务。以模板搭建独立 Git 仓库，业务直接进入 `backend/app/`，交付可单仓安装、迁移、运行、
构建和验证的参考项目。保留现有契约和已知限制，不扩建平台，不与另一新仓建立运行时依赖。

**执行顺序**　A0–A6 整合，A7 保留完整 `pkg` 做独立运行验证，A8 才可裁剪，A9 全新环境复验。
每个复选框只在有证据时勾选。移交前原仓文档是任务说明，移交后仅更新目标仓
`plans/pending/AGENT_ASSISTANT_EXTRACTION_PLAN.md`。主会话负责原仓变更与最终接收。

## A0　核对输入和隔离范围

- [ ] 接收主会话提供的只读来源路径、可恢复版本标识、完整 `backend/pkg/` 清单、基线测试结果、
  文件与用例归属、目标路径和本轮资源分配。核对来源包含未跟踪实现且不含已删除旧文件。发现差异先反馈，
  不从变化中的工作区或其他项目补拷。模板及业务来源以交付的基线根为准。
- [ ] 核对目标为原仓同级 `../agent-assistant/`。只写该仓及本轮隔离资源。已有文件、符号链接或归属不明时
  停止覆盖，重入时先核对上次记录。只使用本机独立 Docker 项目、镜像标签、回环端口、空库和专用 Redis，
  禁止借用其他会话的进程、数据、虚拟环境或挂载。

只复制核准源码、模板、依赖文件、文档、测试、资源和许可声明。排除原 `.git`、`.venv`、缓存、日志、
数据库、发布目录和真实 `.env`、`.secrets`、`configs/app.toml`。仅用合成凭据，日志与证据脱敏。
不操作旧服务、共享数据库或远程仓库。建仓、提交、删除等按授权范围执行，本计划不授予发布或部署权限。

## A1　以 agent-backend 初始化目标工程

- [ ] 在获准的目标建立独立历史，保留 `LICENSE` 和来源标识。沿用根 README、`docs/`、`plans/`、
  `scripts/`、Compose 及忽略规则。把本计划原样复制到目标仓同名路径，先比对版本，再在目标仓
  补记 A0 结果、更新索引并通知主会话。原仓副本只读。
- [ ] 使用 `backend/` 作为 Python 工程根，沿用 `app/`、`pkg/`、`entrypoints/`、`configs/`、
  `migrations/` 和 `tests/` 分工。保留 Python 3.14、uv、pytest、Ruff、Black、mypy。
  从模板 `backend/pyproject.toml` 和 `backend/uv.lock` 起步，调整项目名、聚合 extra 的自引用、开发组和路径。
  审阅锁文件差异，避免顺带升级。按本仓职责调整开发约束、目录说明和文档索引。
  不得使用指向原仓的路径依赖、软链接或依赖原仓构建的镜像。

## A2　完整复制公共包与复用基础实现

- [ ] 从基线完整复制 `backend/pkg/` 至同名路径，保留 `pkg.*`、包内文档、字典、动态注册和惰性导入。
  首次调整前逐项核对相对路径、模式、内容摘要及多余文件。差异为零后记录结果并回报主会话。完整源码保留至 A7 通过，
  初始副本与验收版本间的必要适配须有差异记录。不得因默认安装不带全部 SDK 而提前删包。
- [ ] 直接复用 `backend/app/` 的应用工厂、配置加载、认证、主库用户校验、会话、统一响应和异常、
  中间件、日志追踪、数据库与 Redis 生命周期。保留 Router、Service、DAO 边界和 `pkg` 不反向依赖
  `app` 的约束。逐文件合并同名入口、模型和配置，禁止用目录覆盖。导入业务定义不应启动外部资源。

## A3　将助手业务并入 app

本节相对路径以基线 `backend/examples/apps/ai_assistant/` 为源，以新仓 `backend/` 为目标。

- [ ] 将 `agents/`、`rag/`、`demo.py`、`infra/` 和服务、DAO、缓存、模型、Schema、路由按职责并入
  `app/`。保留订单和支付工具边界、会话、审计、托管运行、检查点、尝试版本和租约。继续使用本地
  `pkg.agents`、`pkg.llm`、`pkg.embeddings`、`pkg.vectors`，不引入任务服务。
- [ ] 将 `app.py` 中的路由、异常映射和资源管理接入模板工厂。保留 Token 业务路由、内部签名评测路由、
  请求排空、后台审计、SSE 取消和模型及检索客户端关闭。确认支付仅咨询、开票仅模拟。保留未知工具、
  参数、授权和循环上限校验，模型输出不能直接授权操作。

## A4　统一配置与迁移历史

- [ ] 接入 `AISettings`，沿用应用身份 `ai_assistant`，将两份应用模板放到新仓
  `backend/configs/app.example.toml` 和 `backend/.secrets.example`。API、迁移与预检使用同一工程根。
  默认 `agent.mode = "mock"`、`rag.backend = "memory"`，模型凭据字段保留空值。仅隔离向量测试切换到
  专用 Milvus。不得调用真实供应商或使用真实业务材料。
- [ ] 迁入本应用 `alembic.ini` 和 `migrations/`，重定位 `env.py` 的导入与配置根，使用
  `assistant_metadata()`。保留 `ai_assistant_0001 → ai_assistant_0002` 及基线后续 revision，
  不叠加核心用户表历史。核对唯一 head 和真实表结构，保留审计字段迁移、离线 SQL 与自动生成相关测试。

## A5　独立入口、镜像和部署预检

- [ ] 将 `examples.apps.ai_assistant.app:create_app` 的装配接入本仓 API 入口，统一 Uvicorn、启动脚本、
  测试进程和镜像命令。清除模板 `entrypoints/api.py` 中固定的 `core` 身份，禁止误启动仅含认证的应用。
- [ ] 将基线 `backend/Dockerfile`、`backend/Dockerfile.ai`、`compose.yaml` 与 `compose.ai.yaml`
  合为本仓构建和编排。移除 `FROM ${CORE_IMAGE}` 及示例覆盖路径。同步 `scripts/deploy`、
  `entrypoints/deploy.py` 和原助手 `deploy.py` 中的应用标签、根、工厂、模型、迁移及发布清单。
  构建上下文限定 `backend/`，排除运行配置和凭据。核验非 root、只读挂载、单 Worker、回环发布、
  控制台日志和 Docker 本地轮转。
  发布预检的配置挂载、迁移路径和容器内导入均指向新根，拒绝旧助手子目录与核心镜像身份。
  缺配置或身份不符时预检必须失败。

## A6　接收测试、文档和未决问题

- [ ] 将业务测试放在目标 `backend/tests/assistant/`，移植模板 `tests/pkg/`、`tests/check_install.py` 与
  保留能力的认证、配置、入口和生命周期断言。以目标 `backend/` 为唯一应用根。原 `example_project`
  根据 `request.path.parents[1]` 和目录名选择模板与凭据，移动后改为显式指定本应用。保留
  `--run-postgresql-migrations`、一次性容器和拒绝外部地址的保护，确认从错误工作目录启动仍选中本仓配置。

- [ ] 迁移助手 `tests/`，结合基线 `backend/` 下的 `conftest.py`、`examples/conftest.py`、`examples/tests/support.py`
  重建临时项目、合成配置和独立进程。更新 `test_live_assistant.py` 的 `TARGET`、`ROOT` 以及
  monkeypatch 路径。接收 `examples/tests/test_assembly.py` 的助手模板和冷导入断言、`test_deployment.py`
  的助手预检，以及 `tests/orm/` 中助手历史、错误历史和 JSON 类型自动生成测试。助手审计由本应用
  `test_agent_audit.py` 承接，共享装配测试的审计列断言归任务项目。按用例记录新位置。
- [ ] 更新启动、请求、迁移及回退说明。移交 `plans/pending/AGENT_INTERRUPT_RESUME_DESIGN.md`、
  `docs/agent/managed_run_lifecycle.md`、相关 RAG 资料和业务说明。保留原环境和版本，标注外部供应商
  取消、部署最长退出预算仍待验证。现有配置范围过滤不提供文档级多租户隔离，合成向量不能证明检索质量。
- [ ] 登记 R22（流中撤权后步骤可见性）、R23（检查点与 run 跨表版本）、R24（恢复时双模型身份）、
  遗留问题 A2（小缓冲慢客户端终态，核对 `services/agents/execution.py` 的 `_emit`）。复制认证、动态规则或
  通用测试客户端时分别跟踪遗留问题 A1（注册部分成功）、A3（跨生命周期规则）和 R26（夹具失效）。
  交付时用“问题 A2”和“阶段 A2”区分同号记录。

## A7　完整 pkg 下的独立运行验收

只在独立临时副本运行。预检本机 Docker Unix socket 与 `postgres:17`、`redis:7.4-alpine`、
`milvusdb/milvus:v2.6.7`。使用专属集合和合成材料。保留 `test_live_assistant.py` 的本地进程验收，
单独排除 `test_live_provider.py` 和外部供应商用例，禁止笼统排除带 live 的文件。

- [ ] 在只有目标仓的干净环境按 README 最小安装，清除继承的 `PYTHONPATH`，核对模块来源。
  不安装 Celery 仍可运行。独立构建镜像，检查空库到 head、从早期 revision 带样本升级、重复升级和
  `alembic check`，错误历史拒绝启动。真实 API 就绪、注册、登录、受保护访问、登出均符合基线。
- [ ] 验证 `POST /v1/agent/chat` 及订单、支付、流式入口。开票确认同键重放只生成一份模拟结果。
  `POST /v1/rag/answer` 验证范围交集、有效引用与空证据低置信度。内部
  `/v1/internal/rag/external-runs` 拒绝只有用户 Token 的请求。单独运行 `test_milvus.py` 验证混合检索和过滤。
- [ ] 复跑 `test_agent_managed_run.py` 和双进程断连场景。从 `/v1/agent/runs/create` 创建，流式恢复后
  断连，查询至 `interrupted`，同一用户在另一实例以新键恢复。核对跨用户拒绝、旧键只查状态、
  过期执行者不能提交、已提交工具不重复、终态消息唯一及审计。普通 SSE 不承诺续跑。
  对结果未知的不可重放工具保留人工核对边界，不因恢复自动再次执行。
- [ ] 对本轮容器演练 SIGTERM，核对停止接入、请求排空、客户端和连接释放。保存完整副本可恢复版本、
  测试收集与运行证据，区分本地合成服务与未运行的外部验证。

- [ ] 核对本阶段下列检查的实际选择、退出码和必要集成场景，记录未验证项。仅导入成功、跳过集成或
  只跑单测均不可进入 A8。对照初始清单确认完整包仍在，回报可恢复版本及验证结果。

### A7 和 A9 的验证命令

下列为目标布局下的计划命令。在隔离副本的 `backend/` 运行。以保留 `ai` extra 和 `dev` 组为例，
若依赖已并入默认组，按实际锁文件调整并在本仓 README 记录最终命令。最小运行环境单独执行
`uv sync --locked --no-default-groups --extra ai` 并用 `uv run --no-sync` 验证 API 及进程，
不借用下列开发环境。先检查本机镜像和测试目标。集成命令只覆盖迁入的业务目录，另按映射逐项运行
迁移、部署及进程集成用例，不把未选中或跳过记为通过。

```bash
uv run --locked --all-extras --group dev python -m pytest --collect-only -q
uv run --locked --all-extras --group dev python -m pytest -m "not integration"
uv run --locked --extra ai --group dev python -m pytest tests/assistant -m integration --ignore=tests/assistant/test_live_provider.py --run-postgresql-migrations -rs
uv run --locked --all-extras --group dev ruff check .
uv run --locked --all-extras --group dev ruff format --check .
uv run --locked --all-extras --group dev mypy .
uv run --locked --all-extras --group dev black --check .
```

以上检查在不同依赖组合间分开运行。核对用例清单、进程退出码和实际业务结果，保留原检查强度。
仅在核实为空且归本轮所有的 PostgreSQL 库上执行 `alembic upgrade head` 和 `alembic check`。
带样本升级另用一次性库。不得修改已使用的 revision、跳过迁移或对旧库执行降级。

## A8　按使用证据裁剪本仓 pkg

- [ ] A7 所有必要场景通过后才开始。结合导入、运行时注册、可选后端、脚本、镜像、数据文件、
  测试及公开说明核对传递依赖。优先核对 `pkg.celery_queue`、`pkg.scheduler` 等候选项。
  逐项记录使用方、保留或移除理由。证据不足时保留。
- [ ] 按能力分批调整授权范围内的文件，联动 extras、锁文件、镜像、安装检查、独立消费者测试和文档。
  不为通过检查删除有效断言。没有可裁剪项时说明依据，仍需 A9。若回退，按 A7 版本恢复受影响的模块、
  配套数据和依赖，重跑失败场景。禁止整仓重置或通过修改数据库版本绕过错误。

## A9　独立复核、全新环境复验与交付

- [ ] 另做一次针对最终文件的审查，逐项比对来源契约、入口、失败路径、资源释放及测试实际选择。
  搜索旧 `examples.*` 导入、配置路径、镜像依赖、测试替换目标和脚本字符串。修订后复核最终差异。
- [ ] 仅用目标交付文件，在全新环境从最终锁文件重装、重建镜像，重跑 A7 全部场景、保留模块的独立
  消费测试和质量检查。对照裁剪前后用例、失败、跳过与依赖变化，解释差异。按 README 从零复现，
  排除本地缓存、隐式路径或其他仓库掩盖缺件。
- [ ] 将最终版本、来源映射、完整复制比对、裁剪清单、前后验证记录、未决风险和回退点交给主会话。
  保留可恢复副本，不改原仓或另一子项目。

交付后由主会话在总计划阶段 4 独立复核。收到问题后只在本仓修订，复验并回报新版本。
确认接收后再在本仓归档并修订索引。

每阶段先独立复核该阶段的最终差异，修订后复验。在本计划对应项下记录版本、工作目录、命令、依赖组合、观察结果和缺口。A2、A7、A9 及阻塞时
提交阶段摘要，不能假设会话自动同步。仅清理本轮创建的资源，按容器 ID 和进程句柄核对。遇到超时先确认
实际状态，禁止盲目重放。缺少环境时保持待验证，告知主会话，不用旧结果替代。迁移不等于修复历史问题，
新引入的回退必须修正并复验。
