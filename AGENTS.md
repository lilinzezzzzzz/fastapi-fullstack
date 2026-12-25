# AGENTS.md

本文件记录跨目录的项目约束；局部 `AGENTS.md` 只补充所在目录的规则。使用说明、实现细节和验证记录
分别保留在 README、代码/测试和对应文档中，不在规则文件中复制版本号、测试总数或计划进度。

## 项目边界

- 本仓库是 fastapi-fullstack 脚手架，提供 FastAPI 后端和可独立复用的 Python 库；运行方式与依赖版本以
  `backend/README.md`、`backend/pyproject.toml`、`backend/uv.lock` 和现有 entrypoint 为准。前端仅预留说明。
- 实验 API 放在 `backend/examples/api/` 的独立 demo app，不挂回常规入口；生产运行时代码不得依赖 `backend/examples/`。
- 技术文档按领域放在 `docs/` 下并纳入 Git。领域文档在主标题后按 [适用状态](docs/README.md#适用状态) 标明一项分类。
  历史资料注明原项目或版本，区分当时的接口、设计目标和验收结果。混合内容在对应章节标明边界。
- 事项状态与归档遵循 `docs/issues/AGENTS.md`。Git 跟踪事项索引、规则和 `docs/issues/pending/`。
  事项归档 `docs/issues/archived/` 仅在本地保留。公开文档、构建、测试和运行入口不得依赖本地归档。
- `backend/app/` 承载应用装配和业务实现，可以依赖 `backend/libs/`；`backend/libs/` 是可复用基础包，不得反向依赖
  `backend/app/`。通用工具按子模块从 `libs.utils` 导入，包根不预加载可选 SDK。
- 修改现有能力时优先沿用相邻代码的 Router / Service / DAO / Cache / Schema / Infra 边界，
  不为同一职责新增平行抽象。

## 稳定 Contract

- 认证由 Router 挂载及依赖决定：`/v1` 默认 token，`/v1/public` 匿名，`/v1/internal` 内部签名。
  `/v1/auth` 下有显式匿名入口，不能仅凭路径前缀判断认证；新增例外必须在注册与认证测试中明确。
- HTTP 响应使用现有 `BaseResponse[T]` / `BaseListResponse[T]` 信封和 `libs.api_response` 工厂；
  `app.core.errors` 的错误码语义保持稳定。
- 数据库写入通过 Service / DAO 或已有数据库 helper 完成，不在 Router 中直接操作 session。
- Service 与响应结构一致时可直接返回 Schema，公开字段显式映射，Router 统一包装。认证只用会话确认身份，
  以主库中的有效用户为准。请求和响应模型放在 `backend/app/schemas/<domain>.py` 或同名包，沿用
  `*ReqSchema`、`*RespSchema` 或现有 detail/item 命名。保留其他领域仍在使用的 DTO 导入契约。
- 缓存 key/TTL、Celery task name/queue、向量 collection schema、公开 API 字段和持久化格式均按兼容性
  contract 处理；修改时同步受影响的实现、测试和必要文档。

## 本地资料保护

- 本地构建或发布文档时排除 `docs/issues/archived/`。禁止强制将归档加入 Git。
- 旧工作区的 `plans/completed/`、`plans/history/` 沿用本地归档保护，保留忽略规则，禁止强制加入 Git。
- 新旧事项归档目录保存本地独有资料，`runtime/split-baselines/` 保存拆分前的源码快照。
  Git 忽略规则不提供删除或覆盖保护。不得按缓存或临时产物清理这些目录。
- 清理前核对精确路径并预演。未经用户明确授权，禁止删除、覆盖上述资料或对其父目录执行覆盖这些路径的批量清理。
  查阅历史优先使用 `git show`。切换版本或恢复文件前检查目标版本的同名路径，保护本地独有内容。
- 迁移时如需暂存配置原件，恢复目录仅所有者可访问，文件仅所有者可读写。不得加入版本库、镜像、日志或测试副本。
  清理前核对现用配置和凭据，确认没有仍需保留的独有内容，并取得用户明确授权。

## 配置与安全

- `backend/app/config.py` 统一按入口注入的应用根和模型加载 `configs/app.toml` 与 `.secrets`。
  身份由 `app.name` 和 `app.environment` 声明。禁止使用工作目录、旧文件名或 shell 配置兜底。
  核心本地文件为 `backend/configs/app.toml` 和 `backend/.secrets`，HTTP 示例使用自己的应用根。
  不在仓库根维护 `configs/` 或应用凭据。运行文件仅在本地保留，Git 只跟踪配置和凭据模板。
  根 `.env` 仅供 Compose 编排。通过 `BACKEND_CONFIG_DIR` 选择同一发布目录，部署与在线迁移共用
  `scripts/deploy` 核验独立发布清单、实际展开结果和只读挂载。
- 非敏感运行参数必须在环境配置中声明，凭据只能放在所属应用的 `.secrets` 允许的字段中；不得提交或记录真实
  secret、token、密码、私钥、数据库连接串或生产配置。
- 核心使用 `backend/Dockerfile`、`compose.yaml` 和 `.env.compose.example`。构建上下文限定在 backend，
  排除示例、运行配置和凭据。非 root 运行，配置与凭据只读挂载。scripts/deploy 仅允许默认核心和显式
  `--app core`，操作前核对独立发布清单、实际展开结果和挂载。
- 每个 API 容器固定一个 Uvicorn Worker，Compose 由 `api` 直接发布容器端口 8000，默认绑定宿主机回环地址。
  容器默认输出到控制台，Docker local 轮转，长期留存另行采集。
- 各应用的 `configs/` 只保存非敏感运行参数，使用与 `Settings` 分组一致的嵌套 TOML 和原生值；同一模型使用同名
  table/字段，用明确值关闭能力，不用缺字段或 JSON-in-string 表达。密钥示例只放所属应用的 `.secrets.example`。
- 新增配置时同步模型、适用环境文件、provider 和测试；保持 `extra="forbid"`、跨分组约束及默认脱敏，
  不绕过 `Settings.settings_customise_sources()`。禁止回显原始配置、凭据或连接串。
- `backend/entrypoints/` 保持薄层，不复制应用装配、配置加载或业务逻辑，import 时不启动连接、线程或后台任务；
  Shell 入口切到后端工程根目录并用 exec 启动最终进程。
- Uvicorn 日志配置与 `backend/app/infra/logging.py` 配套维护，验证主进程、子进程及 lifespan 前后的输出。

## 数据与验证

- 数据库仅支持 PostgreSQL 与 SQLite；SQLite 用于测试与轻量本地存储，部署、迁移、行锁和强并发
  能力使用 PostgreSQL，不为其他方言增加兼容分支。
- PostgreSQL 每个应用使用独立库，以其声明的迁移历史为准，核心使用 `backend/migrations/versions/`；结构变更同步 ORM 与新增
  revision；不维护建库 SQL 快照，离线 SQL 按需通过 Alembic 生成。初始化以空库为起点，不自动接管已有库，
  不通过 stamp head 代替结构核对。迁移独立执行，API 服务前只读核对唯一 head。
- 已用于共享环境的 revision 不改写，修正通过新增 revision 完成；涉及已有数据的变更必须评估历史数据、
  锁表、部署顺序、兼容窗口和回滚，不能把自动生成或 `alembic check` 通过视为完整正确性证明。
- Python 版本、Ruff 和测试配置以 `backend/pyproject.toml` 为准。运行能覆盖改动行为的最小验证，再按共享 contract
  的影响范围扩大；不得声称未实际运行的检查通过。
- 默认不假设数据库、Redis、Celery Worker、Milvus 或外部模型可用；依赖这些服务的测试标记为
  `integration`，并明确前置条件。测试隔离与安全目标要求见 `backend/tests/AGENTS.md`。

## 示例、脚本与文档

- `backend/examples/` 不作为公共包或生产 entrypoint。示例写明启动方式、外部服务、端口和凭据前置条件，网络服务
  默认绑定 loopback；API demo 复用常规装配与配置链，新增实验路由时验证常规 app 不暴露它。
- 仅保留 HTTP 开发示例，使用独立身份与数据库，共享核心迁移历史，不独立构建或部署。
- `scripts/` 不作为业务逻辑的唯一实现位置。操作前校验参数、系统与精确目标；删除、覆盖、重建或停止资源
  时拒绝宽泛根目录和默认生产目标，只清理自身创建的隔离资源。外部写入、生产操作和昂贵任务需明确目标与确认。
- 脚本按解释器检查语法，失败返回非零状态并保留脱敏诊断；破坏性路径仅在隔离资源演练。
  Compose 验收使用独立项目和 loopback 端口，不操作已有部署或远程 context。TCP 连通不能证明业务就绪。
- `docs/README.md` 维护文档导航；新增、移动或删除文档时同步索引和相对链接。文档区分当前实现、目标设计、
  历史记录与未验证建议，使用真实路径、字段和命令，不增加无人维护的日期元数据。
- 迁移、部署和外部服务命令说明目标及前置条件；历史验证记录保留原提交与环境，不能作为当前版本通过的证据。
  临时产物和保留的证据目录说明用途，不在规则文件中重复验收结果。

## AGENTS.md 维护

- 修改代码、开发功能、重构或调整配置、依赖、测试及部署方式时，检查受影响目录及祖先目录的 `AGENTS.md`；
  按改动范围读取下表对应的跨目录配套规则，无需加载无关文件，确认适用规则与改动后的约束一致。
- 目录职责、分层边界、稳定 contract、配置来源、资源生命周期、数据安全或验证要求变化时，在同一改动中
  同步维护对应规则。移动或删除规则文件时先合并仍有效的约束，再更新引用及适用范围。
- 跨目录约束由根文件管理；局部规则归最近的适用目录。优先合并到现有文件，避免重复父级规则；只有存在
  难以由父级清楚表达、且容易被后续修改违反的独立约束时，才新增局部文件，不按包或目录数量铺设规则。
- `AGENTS.md` 记录持续约束；使用说明、实现细节、临时方案、计划进度和验证记录放对应 README、代码、计划
  或文档中。改动未影响约束时无需修改规则文件；交付前检查准确性、继承关系和路径引用。

| 配套规则 | 适用范围 |
| --- | --- |
| `backend/app/AGENTS.md` | 核心应用分层、认证与资源装配 |
| `backend/libs/AGENTS.md` | 公共包及其调用方涉及的共享协议、序列化、资源所有权 |
| `backend/tests/AGENTS.md` | 测试、fixture、收集隔离与外部服务验证 |
| `backend/migrations/AGENTS.md` | ORM 结构变更、Alembic revision 与 SQL 导出 |
| `docs/issues/AGENTS.md` | 开发事项、实施计划、验收状态及历史记录 |
