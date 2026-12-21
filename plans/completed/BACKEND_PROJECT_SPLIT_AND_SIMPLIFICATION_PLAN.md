# agent-backend 架构减法执行计划

**方案 A 已确定，原仓只保留一个最小 HTTP 开发示例。** 两个独立项目已经接收完整实现，随后分别精简为教学 Demo。
本仓阶段 0–7 已完成并经主会话独立复核。运行与验收边界见末节，历史交接材料保留原版本语境。
未暂存、未提交、未推送。4A 的恢复包仅在本机可用。

## 本轮目标与交接边界

| 项目 | 当前职责 | 可追溯版本 |
| --- | --- | --- |
| `agent-backend` | 可复用 FastAPI 后端，维护核心应用、按需使用的公共包、一个 HTTP 示例和一套核心部署 | 以本地工作区为准，原拆分基线见[恢复说明](../pending/split/README.md) |
| `agent-assistant` | 原生 SDK 与离线模拟的对话、工具、SSE、内存检索教学 | 本地 Demo `63b7c8a`，完整实现标签指向 `48d8bf6` |
| `celery-task-service` | FastAPI、单 Worker、Redis 投递和查询教学 | 本地 Demo `e7fd6f0`，完整实现标签指向 `104081b` |

两个同级仓库的 `reference/full-implementation` 标签分别保存原助手业务与可靠任务系统。它们没有发布，
不能假设读者拥有同级仓库。原仓安装、运行、构建、测试与文档示例均应自足。独立 Demo 使用原生 SDK，
不能替代本仓 `pkg` 的消费测试。移出业务不自动取消公共包契约，也不等于修复原业务问题。

- **唯一示例入口**为 `backend/examples/api/app.py` 的 `create_demo_app`。不保留 AI、Celery、Identity、
  Function Calling 或 MCP 的示例应用、脚本及其专属运行工程。不得移到其他目录继续维护同一套示例。
- **保留核心**的认证分组与例外、响应信封、异常语义、主库有效用户校验、数据库及 Redis、Alembic、
  日志和资源生命周期。维持 `app → pkg` 依赖方向。继续保留 `backend/` Python 工程边界。
- **执行范围**限定本仓。两个同级项目与参考标签保持只读。原拆分记录中的命令和路径保留作历史证据。

## 已完成的拆分记录

以下阶段 0–3 与阶段 4 开头记录当时的拆分方案、交接版、原始命令和验收证据。
其中“方案 A”指按相同模板复制后独立演进。旧路径和安装组合仅适用于相应历史版本。
当前减法不再要求两个独立仓保留完整业务，也不要求在原仓另建轻量 AI 或 Celery 应用。

| 已交接计划 | 验收归档位置（各自仓库） |
| --- | --- |
| [助手交接版](../pending/AGENT_ASSISTANT_EXTRACTION_PLAN.md) | `agent-assistant/plans/completed/AGENT_ASSISTANT_EXTRACTION_PLAN.md` |
| [任务交接版](../pending/CELERY_TASK_SERVICE_EXTRACTION_PLAN.md) | `celery-task-service/plans/completed/CELERY_TASK_SERVICE_EXTRACTION_PLAN.md` |

## 阶段 0　确定可恢复的拆分起点

**已完成。** [基线与恢复说明](../pending/split/README.md)记录执行时的来源、排除项、完整性校验和测试证据。
本地只读归档标识 `ada808f8b87bde2a`。冻结时为 `main@f3d8716`，暂存区为空，
26 个修改、361 个删除、470 个未跟踪文件。未提交，两个目标均不存在。实际还原 508 个文件，
其中全部 470 个未跟踪文件均在内。排除本地运行配置、占位日志和忽略项，原文件保持不动。

[上一轮重构记录](BACKEND_ARCHITECTURE_REFACTOR_EXECUTION_PLAN.md)
包含阶段 0–6 和归档后十一批修复。只复制 `HEAD` 会漏掉本地新增实现，也可能带回已删除的旧文件。

- [x] 核对当前分支、提交、暂存、未暂存和未跟踪清单，区分本次来源、其他工作与运行产物。确认两个目标目录
  均空闲，遇到同名目录、符号链接或已有 Git 仓库时先核对归属，禁止覆盖。
- [x] 建立可恢复基线。优先使用获准的本地基线提交，逐项核对纳入范围。若暂不提交，使用经核对的安全文件
  清单复制，保留源树，记录相对路径、文件模式和内容摘要。清单只能证明一致性，移除源文件前必须有可还原
  未跟踪内容的持久副本或提交，并在隔离目录实际还原核验。
- [x] 明确复制白名单。仅带源码、必要数据文件、模板、锁文件、测试、脚本、文档及许可声明。排除
  `.git`、`.venv`、真实 `.env`、`.secrets`、运行用 `configs/app.toml`、日志、缓存、数据库和本地发布目录。
  验收凭据现场合成，禁止从开发环境读取或复制。
- [x] 记录拆分前可比较的证据。按下文命令收集用例并运行离线回归，分别记录核心、AI、Celery 的选中范围、
  已知失败、跳过原因和集成前提。保存路由及认证方式、任务注册名和队列、迁移版本、配置模板及入口清单。

**退出条件**　两仓能引用同一个明确来源，未提交内容不会遗漏，旧实现仍在。执行中若源文件再变化，
只复核受影响的复制项和验证项，先同步差异再继续移除工作。

### 阶段 0 验证记录

独立还原副本使用 Python 3.14.7、uv 0.13.15 和锁定全量开发依赖。[测试选择及分配](../pending/split/tests.tsv)
覆盖全部 1531 项，离线 1474 通过、57 项集成仅收集。Ruff 规则通过，Ruff 格式检查 36 个文件、
Black 56 个文件不通过，mypy 报 366 个错误，详见[质量对照](../pending/split/quality.tsv)。
本阶段记录现状，未修订代码，不能据此认定所有质量检查通过。阶段 0 时本机 Docker socket 不存在，镜像未核实。
[路由表](../pending/split/routes.tsv)由临时合成配置装配并核对认证注册。任务注册核对见任务交接单，未执行真实投递。

## 阶段 1　确定共同模板，分配测试与文档

**已分发。** [助手交接单](../pending/split/assistant.md)和[任务交接单](../pending/split/celery.md)
分别指定目标、复核版计划摘要、资源分配、入口与迁移契约、用例归属和回报要求。
[工程清单](../pending/split/files.tsv)和[完整 pkg 清单](../pending/split/pkg.tsv)均已在空目录验证。实际目标仓的
首次复制由主会话另行核对，两仓均为 111 项一致，无额外源码。Docker Desktop 已启动，
本地 Unix socket 可用，三项预检镜像均在本机。此结果不证明集成验收通过。

| 交接 | 本机实施会话 | 目标仓归档路径与交接版 SHA-256 前缀 |
| --- | --- | --- |
| 助手 | `01a293d4-f8c8-7693-9077-3feaf32bff1d` | `agent-assistant/plans/completed/AGENT_ASSISTANT_EXTRACTION_PLAN.md` · `fb3779fc1c833ae5` |
| 任务 | `01a293d4-ed9d-7721-8c99-8d35a55fb827` | `celery-task-service/plans/completed/CELERY_TASK_SERVICE_EXTRACTION_PLAN.md` · `f7622c82ac3f21d8` |

先列出源路径、目标路径、保留的行为及验证用例。阶段 2 和 3 均依赖阶段 0、1，彼此独立，可并行执行。
两个实现会话各自只写目标仓，将原仓基线作为只读输入。分别使用独立的临时目录、端口、容器项目名
和数据资源。主会话负责核对两仓交付证据、更新本计划及执行阶段 4–7，避免并发修改原仓。

| 当前来源（相对原仓 `backend/`） | 新仓目标与处理方式 |
| --- | --- |
| `app/`、`entrypoints/` | 直接复用模板的工厂、配置加载、认证、异常、中间件、日志、数据库与 Redis 生命周期、迁移和启动实现。按业务调整注册与装配，每仓只维护自己的应用入口和配置链 |
| `examples/apps/<应用>/` | 业务按职责并入路由、服务、模型和基础设施。逐文件处理 `config.py`、`app.py`、`models`、`dao` 等同名项，禁止目录覆盖 |
| `pkg/` | 两仓均完整复制到 `backend/pkg/`，保留 `pkg.*` 导入路径、包内实现、文档和配套数据文件。沿用阶段 0 的安全排除项，不按初步导入清单删减。保持公共包独立于 `app` |
| 应用的 `alembic.ini`、`migrations/` | 转为新仓唯一应用迁移入口和历史。用户表已在各自历史内，不叠加核心历史 |
| 应用的 `configs/app.example.toml`、`.secrets.example` | 作为各自工程根对应位置的模板，核对 API、迁移、Worker 和部署使用的应用根与身份 |
| `conftest.py`、`examples/conftest.py`、应用 `tests/` | 迁入新仓测试目录，拆出需要的隔离环境、配置工厂、容器与子进程夹具，去掉对其他示例目录的假设 |
| `pyproject.toml`、`uv.lock`、仓库根的 `scripts/` 与镜像配置 | 各自拥有依赖声明、锁文件、构建上下文和入口。保留必要执行权限 |

- [x] 从阶段 0 基线生成完整 `backend/pkg/` 文件清单，记录相对路径、文件模式和内容摘要。两仓在 A2、C2 首次调整前分别与该清单比对，包含未跟踪源码和配套字典。两仓均从同一来源复制，不从先完成的项目反向复制。
- [x] 为两仓分别列出所需运行依赖、测试依赖和可选依赖。完整复制源码无需默认安装全部 SDK。
  列出 Python 3.14、uv、项目名、聚合 extra、锁文件和安装检查的调整点。检查动态导入、Shell、Celery 字符串、Alembic、
  镜像标签、配置挂载及测试中拼接的旧路径。
- [x] 标注 [应用集成测试](../../backend/tests/orm/test_application_integration.py) 中的 Worker、命名空间和
  Uvicorn 场景，以及 [迁移集成测试](../../backend/tests/orm/test_migrations_integration.py) 中的应用历史和
  自动生成场景分别由哪个项目接收。核心继续验证独立登录、错误历史拒绝、迁移及生命周期。跨应用断言改用本仓两套隔离身份
  或合成错误历史验证，禁止通过移除断言、扩大跳过范围掩盖缺失。
- [x] 标记文档归属。助手接收 [打断恢复设计](../pending/AGENT_INTERRUPT_RESUME_DESIGN.md) 及相关 Agent、RAG 资料，
  任务项目接收 [幂等设计](../../docs/celery/CELERY_IDEMPOTENCY_PG_DESIGN.md)。列出未验收事项及复现条件，
  保留历史证据的原版本和环境。核心配置迁移计划继续留在原仓。

### 分发、监督与交接

准备工作完成后，主会话向每个实现会话单独交付以下输入。缺少共同基线时暂不启动并行复制。

- 同一只读来源的位置、可恢复版本或快照摘要、完整 `backend/pkg/` 清单、对应子计划文件与版本。
- 目标绝对路径、允许的操作、文件和用例映射、已知失败与未验收事项。各自独立建仓，不复制原仓 Git 历史。
- 不同的临时目录、回环端口、Docker 项目名和镜像标签、数据库、Redis、任务队列或向量集合。资源不足时
  错开集成验收，禁止共用服务、修改另一项目或清理对方资源。

子计划在原仓只作交接输入。新仓初始化时复制到目标 `plans/pending/`，核对内容一致后由目标会话接管。
主会话核实接收后，在原仓索引和本计划登记项目、计划文件名和接收版本，移交入口改为目标仓定位说明。
原仓子计划不再记录执行状态。最终移出原仓副本前核对目标可恢复且所有引用已切换。未发布时不构造远程链接。

阶段 A2/C2 回报复制比对，A7/C7 回报完整副本验收，A9/C9 回报最终交付。每次包含来源、目标版本、验证命令
及结果、风险和下一步。主会话按实际回报核实文件和证据，不假定聊天间会自动同步。共性问题由主会话
统一判断影响范围，子会话分别落实并复验。单仓受阻不影响另一仓，改变来源时重新标明版本和受影响检查。

- [x] 分别核实两份交接输入可用，所有业务、入口、配置、数据文件和高风险用例均有归属。明确子会话
  启动时读取的版本和隔离范围。将未满足的实施依赖列入对应交接说明，不把规划完成记为基线已建立。

### 独立复核及修订

- 对照 Git 路径集合、删除清单和解包内容，复核权限、摘要、未跟踪实现和配套字典。
  工程来源锁定在恢复包，两个子计划使用交接单明确指定的复核版，禁止从快照覆盖现行计划。
- 逐项核对共享装配与 ORM 参数化用例。共享审计列断言实际使用 `CeleryTaskRecord`，已改由任务项目接收。
  助手保留自己的审计测试、冷导入与部署断言。主会话在阶段 4 保留跨应用用例中的核心断言。
- 本地归档受 Git 忽略，未随仓库发布。后续实施前核对归档可用性、计划版本及目标归属。
  若源文件或资源分配变化，先确认影响再交接。原仓删除不属于并行实施范围。

## 阶段 2　接收 agent-assistant

- [x] 对照 A9 交付版本核实助手独立安装、唯一迁移历史、独立镜像、认证、工具确认、RAG 授权及
  SSE 断连恢复证据。核对遗留问题 R22–R24、A2 和适用的共性问题有归属。记录最终版本、证据位置、未验证范围和回退点。

接收 A9-doc1。目标仓 `runtime/extraction/` 中完整版本 `a7-portable.tar.gz`（摘要前缀
`c5861c928a1014c5`）保留 111 项 pkg。裁剪队列和调度两组实现后剩 106 项。
交付版本为 `a9.tar.gz`（`7c50c18c21bc9b5a`）加 `a9-doc1.patch`（`c5eb0efd5a9f71dd`）。
主会话在空目录恢复并应用文档补丁，核对全部 364 个文件与归档前交付内容一致。
复核中发现的两处包说明旧路径和一处身份指南范围已修订，修订后的命令 124 项通过。

助手会话记录 A7 离线 1262、助手集成 7、ORM 15、独立消费 32 项通过。A9 离线 1260、助手集成 7、
ORM 15、Milvus 后端 2、独立消费 30 项通过。真实供应商 8 项未运行。SIGTERM 下托管请求完成，
未验证生产最长退出、外部供应商取消和真实模型效果。R22–R24、问题 A2 及共性问题保留。
Ruff 规则通过，格式 34 文件、Black 51 文件与 mypy 348 个既有错误仍未通过。

## 阶段 3　接收 celery-task-service

- [x] 对照 C9 交付版本核实独立安装、唯一迁移历史、四进程入口、真实投递、取消、超时收敛和队列隔离证据。
  核对 R25 和适用的共性问题有归属。记录最终版本、证据位置、未验证范围和回退点。

接收 C9。目标仓 `runtime/split/` 保留 `c7.tar.gz`（`917ce938130cc1ff`）及
`c9.tar.gz`（`cd938aaea9940598`），校验清单为 `SHA256SUMS`。
完整版本 111 项 pkg，移出 agents、llm、embeddings 和 vectors 后剩 77 项。主会话核对 C9 全部
268 个文件内容与模式匹配。C7 离线 1205、ORM 16、任务集成 13 项通过。C9 离线 1058、ORM 16、
任务集成 13 项通过，另有 25 项独立消费者通过。默认及自定义维护队列的独立四容器验收通过。
API 收到 SIGTERM 后退出码 143，另三个进程退出码 0。结果通道归零仅代表本轮采样，R25 尚未排除。
Ruff 规则通过，格式 23 文件、Black 31 文件与 mypy 73 个既有错误仍未通过。共性问题 A1、A3、R26
继续跟踪，未把迁移视为缺陷修复。

两项接收都要求完整 `pkg` 的运行验证先于裁剪，裁剪后在干净环境重新验收。缺必要证据时退回对应项目补验。
两个接收项均完成才进入阶段 4，接收本身不授权删除旧应用。

## 阶段 4　确认独立性，切换原仓示例与部署

以下两项是独立项目拆分时的验收记录，均已完成。**原仓的实施起点为下方 4A**，不重做子仓实施或验收。

- [x] 独立复核两仓的完整复制清单和裁剪前后证据，确认对应各自最终版本。在两个互不可见的干净副本中
  分别核验最小安装、测试收集、迁移、启动和代表业务。清除继承的
  `PYTHONPATH`，核对实际模块来源、依赖路径、符号链接、Docker 构建上下文和挂载，禁止借用原仓镜像或虚拟环境。
- [x] 对照文件清单和测试映射核验两仓独立可恢复版本。检查阶段 0 后的源文件变化，补齐遗漏。迁移未验证、
  核心行为回退、未解释的测试丢失或目标仓无法恢复时，保留旧应用和部署路径。

### 主会话独立验收记录

两个新仓分别从交付文件复制到全新临时目录，清除继承环境，使用锁定依赖、独立虚拟环境和合成配置。
首轮镜像装配检查与最终独立安装分开记录。对照原始 508 项基线，原仓仅四份计划与索引文档有变化，
业务文件未漂移。两个新仓完整版本的可移植归档均重新比对了 111 项 pkg，先前含 AppleDouble 的本机包不作分发。
复核迁移链、测试断言、资源隔离、队列、部署入口、脚本及文档，未发现仍需阻止项目接收的拆分回退。

| 主会话重跑的检查 | 助手 | 任务服务 |
| --- | --- | --- |
| `uv sync --offline --locked --no-default-groups` 加对应 extra，运行 `tests/check_install.py` | ai 通过 | celery 通过 |
| API 装配与路由清单，含两个健康入口 | 19 项一致 | 9 项一致，注册 11 任务、4 队列、5 调度 |
| `alembic upgrade head --sql`，两条 revision 与原文件逐字节比对 | ai_assistant_0002，通过 | celery_tasks_0002，通过 |
| 加 dev 组后真实进程、独立历史与发布预检 | 31 通过 | 34 通过 |

在各副本 `backend/` 分别执行以下选定测试。仅使用一次性本机 PostgreSQL 和 Redis。
这些复跑与子会话的全量结果有重合，不叠加计数。

```bash
# agent-assistant
uv run --offline --no-sync python -B -m pytest -q --tb=short -rs --run-postgresql-migrations \
  tests/assistant/test_live_assistant.py tests/orm/test_migrations_integration.py::test_separate_application_history \
  tests/architecture/test_release.py
# celery-task-service
uv run --offline --no-sync python -B -m pytest -q --tb=short -rs --run-postgresql-migrations \
  tests/tasks/test_delivery.py tests/orm/test_application_integration.py::test_real_uvicorn_and_worker_gates \
  tests/orm/test_migrations_integration.py::test_separate_application_history tests/architecture/test_release.py
```

两仓均已归档。本轮恢复包对应归档前版本，移入 `plans/completed/` 后仅变更计划、索引与文档，
核对独立复验所用副本，运行源码、模板、测试和锁文件均未再变化。当时两仓均未提交或发布，后续本地提交见首节。

### 4A　建立本仓实施前的可恢复基线

- [x] 重新核对仓库根、分支、HEAD、暂存、未暂存、未跟踪、符号链接与忽略项边界。规划时为
  `main@f3d8716`，26 修改、361 删除、478 未跟踪，暂存为空。`backend/examples/` 的 190 个文件
  全部未跟踪，不能从 HEAD 找回。按当前现场重新生成文件清单，不把这些数字作为删除条件。
- [x] 对比[原清单](../pending/split/files.tsv)和当前工作树，补齐冻结后新增的交接材料、计划修订和其他应保留变更。
  核对 `runtime/split-baselines/ada808f8b87bde2a/` 摘要。原归档覆盖当时的 508 项，不包含本次计划版本。
  保留旧归档。若核对 Git 基线，注意当前 `.gitattributes` 的 `export-ignore`，不能以普通 `git archive` 代替完整清单。
  只按白名单取源码、测试、运行所需静态数据、模板及文档，排除真实配置、凭据、日志、
  缓存和运行产物。特别保护已修改的 `configs/app.local.toml`，不读取、不提交、不清理。
- [x] 建议获准后先做本仓本地基线提交，逐项检查与本次无关的改动。没有提交授权时不操作索引，
  对仍无恢复来源的内容补做持久安全副本。在空目录还原并比对路径、模式及内容摘要，验证删除项未复活。
  核对应用代码、示例、迁移、脚本、模板与测试可恢复后，才能移除相应路径。不要用旧 HEAD 覆盖当前工作区。
- [x] 记录实施前的路由、认证、安装组合、脚本目标、迁移 head、全量收集与离线结果。以[测试分配](../pending/split/tests.tsv)
  和[质量对照](../pending/split/quality.tsv)为起点，按实际版本刷新差异，逐项标记保留、迁移或随能力退出。
  对本地 Git 标签、当前用户改动、未知外部使用方及数据归属有疑问时，先核实受影响部分。

**4A 已核验。** 原仓 main@f3d8716，状态与上表一致。旧归档 SHA256SUMS 全通过，508 项中仅三份计划与 pending 索引变化，
新增 split 下八项。按原清单加八项重建白名单，拒绝符号链接，排除本地配置和日志占位。
本机忽略目录 `runtime/split-baselines/4A/` 保留只读 source.tar.gz
（SHA-256 `e592c7f6203af30dbd31aaff43e2c4d34d95e069d3000d0799218f6b1b19774a`）
和 files.tsv（`baee41bf18ac500e5fbe6703e265a049be2c9d86c75e3ebba1b3b7e3e251338e`）。
空目录还原逐项比对 516 个路径、模式和内容一致，未复活删除项。仅限本机工程恢复，不含运行数据。
运行源码、入口、迁移、依赖与测试均未漂移，沿用 split 下路由、认证、质量和用例对照，核心 head 为 core_0002。
在还原副本 backend 按阶段 0 离线命令重跑锁定全量开发环境，收集 1531，离线 1474 通过，57 集成未选。

### 4B　退出业务应用与独立技术示例

- [x] 仅在取得实施授权后，先从 4A 的隔离副本演练 4B 和 4C。原仓真正移除文件前，复核清单、授权、
  依赖替换和回退点。按应用分批完成配套改动，每批保持测试可收集，不留下失效入口。

| 原路径（相对 `backend/`） | 目标处置与应保留的价值 |
| --- | --- |
| `examples/apps/ai_assistant/` | 整体退出路由、订单支付、审计、托管运行、会话、RAG、配置和迁移工程。完整参考实现见助手标签。保留本仓公共 Agent、LLM、Embedding、向量组件的独立契约测试 |
| `examples/apps/celery_tasks/` | 退出任务记录、幂等与取消、业务和维护 Worker、Beat、Shell、配置和迁移工程。完整参考实现见任务标签。保留公共队列及调度组件仍有价值的消费和释放测试 |
| `examples/apps/identity_provider/` | 退出微信登录应用、用户绑定、专属表和迁移。不得将匿名登录入口挂回核心。需要保留的 provider 操作移到公共包文档和模拟传输测试，移除前核实数据与外部使用方 |
| `examples/llm/func_call/`、`examples/llm/mcp/` | 移除原生工具调用、MCP 服务端、客户端、模型桥接及仅服务这些脚本的测试。核对是否仍有包依赖 MCP，依赖取舍归 6C、6D |
| `examples/apps/__init__.py` 与旧共享辅助 | 最后一个应用退出后清理失去职责的包文件。仅属于 HTTP 的辅助合并到 `examples/api/tests/`，通用隔离能力留在真正复用的测试层 |

- [x] 对照文件清单逐项处理实际存在的文件，保留被忽略的本地配置与历史资源。退出示例迁移工程只涉及
  源文件，不对现有数据库执行迁移、降级、删表或 stamp，不接管旧 Redis、队列或向量集合。
- [x] 在本仓 README 草拟变更说明，列出退出的路径、启动命令、部署参数及替代阅读入口。对非仓内消费者无法确认的事项
  标为未知并保留回退依据。不得用独立 Demo 的现行四个接口承诺兼容旧业务 API。

### 4C　解除部署、迁移与共享测试耦合

下表的 `examples/` 和 `tests/` 均相对 `backend/`。4B 与 4C 按应用配套进行。先接好 HTTP 的
`write_template`、`serve` 和 `example_project`，调整两个 HTTP 测试文件的 `examples.tests.support` 导入。
迁移夹具时显式定位示例根，复核 `request.path.parents[1]`、`source.name` 和复制核心迁移目录的分支。
在不再需要旧路径后撤掉原共享辅助，避免 pytest 在收集阶段直接失败。

| 操作面 | 必须同步的调整和验证 |
| --- | --- |
| 镜像和编排 | 退出 `backend/Dockerfile.ai`、`backend/Dockerfile.http`、各自的 `.dockerignore`、根 `compose.ai.yaml` 和 `compose.http.yaml`，以及示例专属发布模块（含 `examples/api/deploy.py`）。保留核心 Dockerfile、忽略规则、`compose.yaml`、`.env.compose.example` 与发布核验 |
| `scripts/deploy` 与 `backend/entrypoints/deploy.py` | 保留默认核心调用及显式 `--app core`。旧 `--app ai`、`--app http`、缺值和未知值在执行任何操作前非零退出，禁止回落核心。核对展开结果、发布身份、只读挂载、镜像探针及独立迁移 |
| `examples/tests/test_assembly.py`、`test_deployment.py`、`support.py` 与 `examples/conftest.py` | 去掉顶层被移除应用导入和专属参数化用例，保存 HTTP 启动、模板校验、拒绝错误服务地址及子进程清理。原示例部署断言改为核心预检和旧参数拒绝测试 |
| `tests/orm/test_application_integration.py` | 拆开 `test_real_uvicorn_and_worker_gates`。核心用例独立验证版本、就绪、认证和多实例。HTTP 隔离用例移入 HTTP 测试。删除任务专有的 `_task_config`、Worker 订阅及命名空间场景，核心副本不再默认复制 examples |
| `tests/orm/test_migrations_integration.py` | 用测试内的 JSONB 模型替代生成测试对助手的依赖，用合成外来历史验证双向错库拒绝与数据未变。保留漂移、失败回滚、带样本升级与用户唯一性验证，删除三组示例历史导入 |
| 架构及依赖检查 | 核对 `tests/architecture/` 的扫描根、负例和导入隔离。保留禁止核心反向依赖示例、禁止 pkg 依赖 app 的断言。无示例副本不依赖删除目录中的夹具、命令和模块 |

- [x] 在隔离副本先验证全量收集、核心与 HTTP 适用测试、旧部署参数拒绝和无示例运行，再按已核实的
  4B、4C 范围应用到实际工作区。重跑相关用例，记录删除节点与替代断言。按使用方同步根和后端 README、
  文档索引及旧命令，避免在阶段之间保留失效链接。
- [x] 核对交接文档中指向已移除路径的引用。保留 `plans/completed/`、`plans/pending/split/` 原始证据和版本，
  历史路径用原版本说明，不能将两仓已归档的旧业务能力描述成当前 Demo。打断恢复计划保留其未验收项，
  后续去向指向助手参考版本，不据此认定已完成。

**阶段 4 退出条件**　原仓运行时只剩核心和一个 HTTP 示例。核心部署只有一条路径，示例目录可以整体排除。
旧服务、凭据和数据未被操作。新仓验证不能替代本仓验证。

**4B、4C 已核验。** 以 4A 为回退点，隔离副本配套退出应用、脚本、示例部署和专属测试，逐文件复核原仓摘要与模式后移除 183 个清单项，未递归清理原仓目录。
HTTP 测试辅助迁入 api/tests，抽取 tests/support/uvicorn.py 保留配置访问审计、错配拒绝、跨身份会话隔离与核心多实例断言。
用 JSONType 合成表和双向外来 revision 替代助手与三份历史，保留数据、版本、漂移检查。
按阶段 7 命令在副本 backend 收集 1104 项，tests/api、tests/architecture、examples/api 离线 172 通过，实际工作树复跑同样通过。
无 examples 的 core 最小安装检查通过，加 dev 后 160 通过。一次性 PostgreSQL 与 Redis 的 ORM、HTTP 集成 23 通过。
旧参数拒绝及核心预检通过，sh -n scripts/deploy 通过。未访问既有服务或旧数据，仓外调用方未知。

## 阶段 5　精简 HTTP 示例与核心装配

### 5A　只保留最小 HTTP 开发示例

目标是让开发者读完一个工厂和一份路由定义就能新增自己的接口。沿用 `examples.api.app:create_demo_app`，
保留 `backend/examples/README.md` 导航、必要的包文件和 `api/` 下的简短教程、`app.py`、`routes.py`、
最少配置模板、指向核心历史的 `alembic.ini` 与针对性测试。优先将 `hello.py` 合并入路由文件。
不新增部署脚本、业务表、独立迁移历史、专属服务分层或新的演示平台。

- [x] 复用 `app.main.create_app` 和 `load_api_config`，HTTP 保留独立身份、应用根、模板及回环端口 8001。
  通过 `history=BASE_DIR / "migrations"` 和示例 Alembic 配置共用核心迁移脚本，使用隔离空库与专用 Redis。
  不回退到主应用运行文件、不关闭启动预检。最小指示例业务规模，运行仍需核心基础服务。
  `examples/api/alembic.ini` 现指向 `../../migrations`，保留该关系，不新增 `examples/api/migrations/`。
- [x] 建议保留以下四个示例操作，核心工厂已有认证和健康接口不重复实现。新路径是设计建议，落地时按
  实际注册核对冲突、方法、认证依赖和 README。

| 操作 | 展示目标与验收 |
| --- | --- |
| `POST /v1/public/test/test_validation_error` | 复用一组匿名 Schema 和响应信封。正常请求、字段校验及一个明确的业务错误分支，保持错误码语义 |
| `GET /v1/user/hello-world` | 通过 `api.build_router` 挂载，缺失或无效 Token 被拒，有效会话成功，登出后被拒 |
| `GET /v1/internal/demo/ping`（拟新增） | 用 `internal.build_router` 注册无副作用的签名示例。验证合法签名、缺签、错误签名和仅 Token，不输出签名材料 |
| `GET /v1/public/test/events` | 只保留一个有限 SSE。验证首帧、心跳、唯一结束及断连释放，禁止引入模型、会话恢复或额外后台任务 |

- [x] 撤下裸异常、专用抛错、后台上下文实验、慢速模拟聊天和重复 SSE 接口。通用异常、ContextVar 和仍保留的
  超时行为移入相应测试。同步 `test_demo_app.py` 中的路径及方法对照，避免按下标推断 POST。
  `test_live_http.py` 不再访问已退出的抛错与慢流路径，保留业务错误、真实首帧、心跳、断连、
  停机关闭和资源释放断言。用 `tests/api/test_internal_auth.py` 核对内部签名边界，不能只测路径前缀。
  更新示例说明。用核心 OpenAPI
  和实际请求验证所有示例路径均不可用，HTTP 入口不包含已退出的 AI、任务或微信路由。

### 5B　撤下仅由示例驱动的核心资源

- [x] 重新追踪 `ScopedOperationLock` 的模型、DAO、服务、表注册、外部调用与并发测试。确认没有受支持的
  使用方后再移出专有实现和测试。独立保留核心 metadata 选择、事务与锁行为测试，不改写既有 revision。
- [x] 在助手审计和 HTTP 上下文实验退出后，检查 `app/utils/background_tasks.py` 的提交方以及
  `app/main.py` 中常驻 TaskGroup 初始化和清理。无使用方时去除常驻装配，保留 `pkg.concurrency`
  的独立使用能力和真实的失败清理测试。复核 `app/utils/stream.py` 的剩余使用方，单一 SSE 不引入新抽象。

### 5C　评估配置与可选装配

- [x] 核实 Endpoint Guard 的实际规则来源、启用方式与默认失败策略。优先评估仅保留静态规则，
  无需求时再讨论整体退出。动态配置不能被静默忽略或转为放行，不能削弱认证。影响现有部署的改变
  先列出使用方、配置迁移、切换和回退方式，未确认时保留。
- [x] 保留内部签名及 HTTP 示例使用能力。仅在有明确收益时改为按需初始化。OpenTelemetry 保留基础追踪，
  只评估 exporter 可选化的安装收益与复杂度。保持原有导入隔离、启动失败清理、重复生命周期与关闭行为。

**4C 补验与阶段 5。** 移除 entrypoints/deploy.py 的 Target、overlay、动态工厂与应用根分支，固定核心镜像身份、入口和迁移。
Uvicorn 测试改用预绑定 socket 和 pass_fds。4A 派生副本 backend 的 tests/architecture、tests/orm/test_application_integration.py、
examples/api 带 --run-postgresql-migrations 复跑 96 通过。tests/api、tests/lifecycle、examples/api 和同一应用集成文件 125 通过。
保留四个拟定操作，年龄限制仅用于示例。单块超时独立测试，通用异常和上下文由中间件与日志测试覆盖。
撤下无提交方的后台管理器，扩展上下文仍在原任务关闭，连接清理保留取消保护。
操作锁无默认表，锁选型文档承诺可选接入，有真实竞争和事务测试，外部使用未知，保留。流工具保留独立超时契约。
Guard 默认 settings，Redis 与混合源有命名空间、TTL、上次有效规则和 fail_open 策略，无迁移依据故保留。
签名供 HTTP 使用，追踪 exporter 已有消费与生命周期契约，拆分收益未证实，维持原方式。回退点为 4A。

## 阶段 6　按消费者精简原仓公共包与依赖

阶段 6 的候选项按证据决定，不因删除示例自动删除模块。逐包记录核心调用、独立消费者（`b0f85dd:backend/tests/pkg/consumer.py`）、
文档承诺、第三方和同仓依赖、资源所有权、替代方式、相关测试及去留理由。对外导出与持久化格式的改变单列影响。

### 6A　基础包

- [x] 保留数据库、Redis、日志、请求上下文、安全、配置、响应、ID、并发和追踪等有实际价值的实现。
  检查重复代理、简单转发和无使用方的工具。保留冷导入、按需依赖、异常和关闭契约，不统一重写核心分层。

### 6B　AI 组件

- [x] 保留 `pkg.agents` 的基础工具循环、参数校验和执行上限，审查仅为托管运行存在的状态与 checkpoint
  接口。已有序列化数据或独立消费契约时先评估兼容性，不能因旧助手已归档直接删除。
- [x] 核对 `pkg.llm`、`embeddings`、`vectors` 的客户端、后端与安装边界，保留基础调用及向量检索。
  将 `pkg/agents/README.md` 和 `pkg/llm/README.md` 的旧业务链接与命令改为包内接口、
  既有单测或独立消费入口。基础 LLM 使用不应要求 Milvus。独立 Demo 不作为本仓测试依赖。

### 6C　可选组件和专项工具

- [x] 检查 `celery_queue`、`scheduler` 提供的资源释放、Worker 钩子、上下文和投递语义。
  有独立价值则保留，无价值的转发层列出替代调用再处理。第三方身份获取与本地绑定分开判断。
  对 `identity_provider`、`http_client`、`oss`、`files` 保留有证据的按需能力。
- [x] 优先评估 `chars_matcher`、`smart_types`、零散 `toolkit`、独立 gRPC 工具和未落地的 AgentScope 安装组合。
  检查移除 MCP 示例后 `mcp` extra 及其余消费者。区分独立工具和 Milvus 的 `grpcio` 等传递依赖。

### 6D　依赖、测试和文档

- [x] 同步 `backend/pyproject.toml`、`uv.lock`、[安装检查](../../backend/tests/check_install.py)、
  `tests/pkg/test_consumers.py` 和公共包说明（`b0f85dd:backend/pkg/README.md`）。逐个验证保留的安装组合，
  核心最小安装不要求 OpenAI、Milvus、Celery、MCP。使用真实独立环境验证每个保留包的最小操作。
- [x] 核对项目入口、配置示例、可选 SDK 错误、测试标记、文档导航和持续约束。通用组件示范只在
  现有文档和测试中给出。使用模拟传输或合成输入，禁止增加平行 Demo 或触发真实模型及外部副作用。

**退出条件**　按保留能力和可验证的接口验收，不以代码行数、模块数量或删减比例替代正确性。

**阶段 6 复核。** 消费矩阵（`b0f85dd:backend/pkg/README.md`）与 CASES（`b0f85dd:backend/tests/pkg/test_consumers.py`） 记录依赖与资源所有权。
数据库、Redis、认证、日志、上下文、响应、配置、ID 与追踪有核心使用方。保留公共并发、文件、存储、身份、HTTP、
字符匹配和类型工具的独立契约。Agent 状态与 checkpoint 已公开，LLM、Embedding 和向量组件有分离安装与独立测试，保留。
队列与调度保留客户端、关闭和钩子契约。gRPC 工具有文档承诺，新增通道复用、关闭和重建验证，显式初始化日志。
MCP 脚本退出后、AgentScope 未落地，查无运行消费者，移除两个 extra 和安装分支，仍检查误装。
uv lock --offline 减少 46 项，无版本升级。恢复方式为取回 4A 的依赖声明、锁文件和检查脚本。
在隔离 backend 为 core、dev、llm、vector、ai、celery、identity、aliyun、s3、storage、chars、grpc
逐一新建环境，uv sync --offline --locked 用 --no-default-groups 加对应 extra（dev 用 --group dev），
uv run --no-sync python tests/check_install.py 加组合名均通过。gRPC 首轮缺日志初始化，修订后复验通过。
全量开发环境执行 python tests/pkg/test_consumers.py 逐项隔离安装 33 项通过，未使用真实外部 SDK 账号。

## 遗留问题移交

以下编号沿用前次审查。A1–A3 指遗留问题，区别于助手计划的阶段号。助手和任务的旧业务仅在参考版本中保留。
迁移或取消功能不能记为缺陷已修复。复制到多仓的公共代码按实际受影响范围逐仓核对。

| 编号 | 首要归属 | 最小复核场景 |
| --- | --- | --- |
| R22 | 助手 | 流式执行中撤权，检查后续中间步骤和结果可见性 |
| R23 | 助手 | 中断恢复时检查 checkpoint 与 run 跨表版本不一致 |
| R24 | 助手 | 双模型配置变化后恢复，检查运行使用的模型身份 |
| R25 | 任务 | Beat 周期投递后检查结果订阅及释放 |
| R26 | 原仓测试 | 真实请求使用通用 client 夹具，检查可用性和是否仍有消费者 |
| A1 | 原仓及复制认证实现的项目 | 用户写入成功但会话签发失败，再次注册或登录时核对实际状态 |
| A2 | 助手优先 | 小缓冲和慢客户端下核对终态事件与持久化结果，先查助手 `services/agents/execution.py` 的 `_emit` |
| A3 | 保留动态规则的各仓 | 连续启动和关闭后检查规则来源及缓存隔离 |

R26 已移除无消费者的失效夹具。A1 保留原错误码并明确部分成功后的登录路径，未实现数据库与会话原子提交。
A3 已修复应用重启后继承规则缓存的问题，纯 Redis 与混合规则均已复验。其余旧问题保留在参考版本记录中。

## 阶段 7　独立复核与交付

各阶段结束时复核最终文件和真实调用方，在对应复选框下记录仓库版本或工作区标识、执行目录、命令、
依赖组合、结果、跳过原因、剩余风险与回退点。失败项修正后重跑原检查。以下为当前原仓基线命令，
在仅含本仓交付文件的隔离副本 `backend/` 下使用 Python 3.14 和 uv。先核对锁文件及安装来源。

```bash
uv run --locked --all-extras --group dev python -m pytest --collect-only -q
uv run --locked --all-extras --group dev python -m pytest -m "not integration"
uv run --locked --all-extras --group dev ruff check .
uv run --locked --all-extras --group dev ruff format --check .
uv run --locked --all-extras --group dev mypy .
uv run --locked --all-extras --group dev black --check .
```

本地集成验收使用独立项目名、回环端口、空库、专用 Redis 目标和合成配置。预检本机 Docker Unix socket、
`postgres:17`、`redis:7.4-alpine`，向量用例另需 `milvusdb/milvus:v2.6.7`。按各入口选择
`--run-postgresql-migrations` 与明确的测试路径，排除外部供应商用例。只清理本轮创建的资源。
缺少环境时保留对应待验收状态，不用 SQLite、模拟调用或旧记录替代真实服务证据。

以下为改造后的验证入口，以最终目录和测试映射复核路径。第一组使用不含示例的全新副本，
从 `backend/` 执行。最小安装先独立跑通核心，之后才添加测试工具。最小环境缺少可选依赖时不要全量收集。

```bash
uv sync --locked --no-default-groups
uv run --no-sync python tests/check_install.py core
uv run --locked --group dev python -m pytest tests/api tests/architecture -m "not integration"
```

第二组在包含唯一 HTTP 示例的另一个交付副本中，从 `backend/` 执行。仅在确认测试目标均为本轮一次性资源后运行集成项。
保留的可选组件在各自独立环境验证。若本地依赖源不齐或测试被跳过，记录缺口，不计入已通过。

```bash
uv run --locked --all-extras --group dev python -m pytest examples/api -m "not integration"
uv run --locked --all-extras --group dev python -m pytest tests/orm examples/api -m integration --run-postgresql-migrations -rs
uv run --locked --all-extras --group dev python tests/pkg/test_consumers.py
```

独立连接和就绪验证需覆盖本机一次性 PostgreSQL 与 Redis。若上面选中的 ORM 用例仍依赖 HTTP，
先将其拆分，再在完全无示例副本中单独复跑 `tests/orm/test_application_integration.py::test_core_login_without_examples`。
对现行文档、脚本、动态导入、锁文件、构建上下文和安装检查逐项搜索旧引用。保留明确的拒绝测试和历史引用。


- [x] 核心副本完全排除 `examples/`。执行最小安装，验证启动、空库迁移、错库拒绝、就绪、注册、
  登录、受保护访问与登出。加 dev 组后独立运行核心适用测试，不靠全量环境证明依赖隔离。
- [x] 完整副本验证全量收集、离线、静态检查、保留的本地集成与独立消费者。单独按 HTTP 教程运行回环服务，
  核对上述认证矩阵、业务错误和断连。对质量基线已有失败逐项归因，新增回退必须修复，禁止放宽检查。
- [x] 从本仓独立构建核心镜像，检查非 root、只读挂载、发布清单、日志轮转、回环端口、单 Uvicorn Worker、
  默认与显式核心入口、失效参数拒绝。验证镜像无示例和运行配置，错误配置或历史不能启动。
- [x] 检查本仓最终文件、链接和所有可执行引用，区分负例与真实失效路径，逐项解释用例数量变化。
  交付去留表、验证证据、遗留问题与回退点。完成主会话复核及归档索引切换。阶段 0–3 的历史证据不替代当前结果。

### 本轮交付证据

- [x] 主会话独立复核、修订和复验完成，本计划已归档。以下先记录实施会话的交付，再记录主会话修订。

原仓 main@f3d8716 的 4A 派生工作树，未暂存、未提交、未推送。交付清单 336 项，逐项核对实际工作树路径、
模式和内容（执行计划正文另行更新），相对 516 项移除 185 项、新增 5 项。使用 4A 只读包按路径回退。
本轮的 26 修改、361 删除、298 未跟踪是 Git 工作树统计，不能据此推断本轮退出范围。
本机 macOS、Python 3.14.7、uv 0.13.15，在上述两个隔离副本 backend 执行阶段 7 命令，
先按锁定组合离线 sync，再以 uv run --offline --no-sync 复用该环境。

| 核对范围 | 结果 |
| --- | --- |
| 完全排除 examples | core 最小安装验证通过，加 dev 后 tests/api、tests/architecture 和 ORM 的 test_application_integration.py 共 165 通过，另跑 test_separate_application_history 通过 |
| 全量开发环境 | 收集 1096 项，离线 1067 通过，29 集成未选。PostgreSQL 17、Redis 7.4 的 ORM 和 HTTP 集成 23 通过，独立 Milvus 2.6.7 两项通过。4 项真实模型未运行 |
| HTTP | 独立副本按教程使用专属配置和核心迁移，预绑定 127.0.0.1:8001 后传入 fd。就绪、文档、匿名请求和 SSE 完成事件通过。夹具导入格式修正后 examples/api 全部 10 项复验通过，含签名、登出、断连、停机和身份隔离 |
| 静态检查 | Ruff 规则通过。Ruff format 34 文件、Black 42 文件未通过，均在 split/quality.tsv 对应历史集合。mypy 对 252 份源文件报 105 个错误，涉及 40 文件，逐文件错误码和次数与原表相符。未放宽配置 |
| 核心镜像 | 在副本根 docker build 本地唯一标签，核对镜像用户 10001:10001、无示例与运行文件。隔离 Compose 默认与显式 core check 通过，配置漂移与空库启动被拒，migrate 后显式 core up 就绪。检查实际双只读挂载、local 驱动、回环端口、进程参数和单 Worker。轮转参数按 compose.yaml 核对，未施压触发轮转。首次 docker top 参数不可用，改查容器 /proc 后全流程重跑通过 |
| 文件与引用 | 当前文档本地链接与围栏、脚本语法、Git 跟踪改动空白检查通过。保留架构负例、旧参数拒绝、原交接和 completed 历史证据。旧助手和任务文档的路径按历史版本解释 |

**用例差异。** 从 1531 项减至 1096 项。原 apps 409、llm 6、共享装配和部署 15 项退出。
HTTP 路由参数化减少 4 项，新加隔离与真实跨身份各 1 项。独立单块超时增加 1 项、旧部署参数拒绝增加 4 项。
应用后台管理器专属生命周期减少 6 项，Worker 命名空间减少 1 项，三套业务历史改为一个双向合成历史减少 2 项。
独立 gRPC 通道增加 1 项。替换的同数节点包括核心 Uvicorn 就绪测试、JSONB 自动生成、HTTP 签名与业务错误断言。

**遗留项复验。** 在副本临时探针中使用 SQLite 与模拟 Redis 写失败，A1 注册返回 50300，重复注册返回 40000，
随后登录成功 20000，用户已写入，未改动跨存储一致性语义。A3 在一次性 PostgreSQL 与 Redis 依次启动两个不同身份的应用，
第一套动态规则阻断返回 40007，第二套无该规则返回 40001，未观察到跨身份缓存串用；同实例再次启动未单独覆盖。
R26 通过 pytest --fixtures-per-test 核实通用 app/client/async_client 无消费者，隔离请求在夹具初始化时报
Application settings have not been initialized，主会话接手修订及复验。真实模型、外部环境和旧数据不在本轮验收范围。

### 主会话独立复核与最终结果

- **4A**　独立生成 516 项清单，与实施会话的清单逐字节一致。对只读包做空目录还原，
  核对全部文件路径、内容和模式。旧 508 项之外的新增文件为八份交接材料。
- **4B、4C**　核对清理范围、双向错库拒绝和 JSONB 自动生成，复跑无示例副本 17 项。
  发现部署仍保留多目标工厂和 overlay 分支、Uvicorn 测试释放随机端口后重新绑定。已分别收敛到
  核心唯一入口和预绑定 fd。旧参数拒绝测试、真实进程和实际镜像复验通过。
- **5A、5B**　校验示例仅新增四个业务操作。R26 在隔离副本调用通用 client 时复现配置未初始化错误。
  全量收集检查表明没有用例使用这组三个通用夹具，移除 `tests/conftest.py` 中的 app、client、async_client，
  保留局部同名夹具、真实认证测试和独立 HTTP 服务测试。
- **5C**　补验同一应用对象重复进入生命周期。修订前第二次启动会沿用上次禁用规则，返回 40007，
  未按首次读失败策略返回 50300。现在 Redis 和混合源按生命周期更新规则提供方。回归覆盖同次 TTL 命中、
  重启后首次读取失败和下一次重启读取空规则后恢复 Token 认证。静态规则、认证方式和 fail_open 策略未改。
- **A1**　主库创建成功、Redis 会话签发失败的路径仍返回 50300 和空数据，提示账号已创建、稍后登录。
  新增内存 SQLite 与 Redis 写失败替身测试，核对不返回令牌、重复注册 40000 与随后登录成功。
  该处理不提供跨存储原子性，不自动重投或删除用户。两项新增回归均先复现失败再验证修正。
- **6A–6D**　核对独立消费矩阵、包使用方和锁文件。保留公共包能力，退出无运行消费者的 MCP、
  AgentScope 安装组合。公共包和依赖在实施会话的 12 种安装、33 个独立消费和两项 Milvus 验证之后未再变更。
- **7**　用最终代码清单重新构建两个临时副本，从本地缓存锁定安装。在不含 examples 的副本中，
  `tests/check_install.py core` 通过，Alembic 唯一 head 为 `core_0002`。加 dev 后运行
  `tests/api tests/architecture tests/orm/test_application_integration.py`、错历史与 JSONB 自动生成，共 168 通过。
  包含示例的全量副本按前述离线命令通过 1069 项。使用
  `python -m pytest -m integration --run-postgresql-migrations --ignore=tests/vector/backends/test_milvus_integration.py --ignore=tests/llm/test_chat_completions_integration.py`
  复跑 23 项全部通过。加上先前两项 Milvus，合计 1094 项通过，四项真实模型未运行。无示例复跑不重复计数。
- **质量与部署**　Ruff 规则通过。Ruff 格式 34 文件、Black 42 文件、mypy 105 个错误（40 文件）
  仍未通过。逐文件检查格式集合与类型错误码次数，未发现基线以外的新增项。使用最终源码重建核心镜像，
  检查非 root 与内容，独立回环 Compose 项目实测默认及显式核心预检、错误选择器拒绝、空库迁移、
  就绪、四个认证操作及注销后拒绝。只使用合成配置与本轮一次性容器。未发布、未迁移旧数据。

### 归档后交接复核

交接消息到达时，总计划已归档。按 4A 相同范围核对工作树，336 项文件清单的 SHA-256 为
`bb9fd535e0eb765b49b3a7dbdc620f8d9c9565d728194a023c0a2613df5d5fbd`，与首次主会话复核后的状态一致。
R26、A1 和 A3 修订均在。此次只修正两级 README 的核心部署与示例说明、扩展测试并更新本记录，未改运行实现。

- 同一应用三次启动的回归扩展至 `settings+redis`。首次读取后复用规则，重启遇到 Redis 故障按
  `fail_open=false` 返回 50300。再启动读取空规则后，用户接口恢复 Token 验证，静态禁用仍返回 40007。
- 在新隔离副本的 `backend/` 按锁文件离线安装。dev 组定向验证 73 项通过，改动的测试文件通过
  Ruff 规则、格式与 Black。全量开发环境离线回归 1070 项通过，29 项集成未选，Ruff 规则通过。
  mypy 仍有 40 个文件共 105 项错误，按文件和错误码对照阶段 0 清单无新增。
- 另以 `--run-postgresql-migrations -m integration` 复跑 `tests/orm/test_application_integration.py`
  与 `examples/api/tests/test_live_http.py`，一次性 PostgreSQL 和 Redis 下 6 项通过。
  这 6 项已包含在前次 23 项中。其余集成及镜像未重复执行，未请求真实模型。

## 中断与回退

| 时点 | 处理方式 |
| --- | --- |
| 4A 发现基线漂移或旧归档不完整 | 停止移除相关路径。核清后续变更并验证可恢复来源，不从两个独立 Demo 反向还原原仓 |
| 无示例环境收集失败或 HTTP 误挂核心 | 先修复隐式导入、夹具和路由边界，复跑正反场景，不跳过失败用例 |
| 准备移除旧应用时发现遗漏 | 暂停相关移除，按来源清单补齐遗漏的代码、测试或运行数据文件，再重做受影响验收 |
| 原仓精简后出现回退 | 按应用、部署、核心、公共包分批反向恢复。同步恢复相关模板、锁文件、测试及入口，核对无关工作未受影响 |
| 发现已有环境、旧消息或外部消费者 | 停止触及该目标，单列版本兼容、在途任务处理与回切方案。源码回退不能回滚数据库、外部副作用或已消费消息 |

恢复仅针对本次变更，不使用整仓重置、清空队列、删库或 `stamp head`。涉及共享环境切换、数据改写或
不可逆操作时另行明确目标、恢复条件与授权。
