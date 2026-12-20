# Celery 任务服务独立建仓执行计划

> 以下业务路径和命令为原拆分阶段记录。完整实现见本地 celery-task-service 的 `reference/full-implementation` 标签。原验收缺口继续保留。

从 `agent-backend` 的同一份只读基线派生 `celery-task-service`，接收 `backend/examples/apps/celery_tasks/`
的完整业务。以模板搭建独立 Git 仓库，业务直接进入 `backend/app/`，交付可单仓安装、迁移、运行、
构建和验证的参考项目。保留现有契约和已知限制，不扩建平台，不与另一新仓建立运行时依赖。

**执行顺序**　C0–C6 整合，C7 保留完整 `pkg` 做独立运行验证，C8 才可裁剪，C9 全新环境复验。
每个复选框只在有证据时勾选。移交前原仓文档是任务说明，移交后仅更新目标仓
`plans/pending/CELERY_TASK_SERVICE_EXTRACTION_PLAN.md`。主会话负责原仓变更与最终接收。

## C0　核对输入和隔离范围

- [ ] 接收主会话提供的只读来源路径、可恢复版本标识、完整 `backend/pkg/` 清单、基线测试结果、
  文件与用例归属、目标路径和本轮资源分配。核对来源包含未跟踪实现且不含已删除旧文件。发现差异先反馈，
  不从变化中的工作区或其他项目补拷。模板及业务来源以交付的基线根为准。
- [ ] 核对目标为原仓同级 `../celery-task-service/`。只写该仓及本轮隔离资源。已有文件、符号链接或归属不明时
  停止覆盖，重入时先核对上次记录。只使用本机独立 Docker 项目、镜像标签、回环端口、空库和专用 Redis，
  禁止借用其他会话的进程、数据、虚拟环境或挂载。

只复制核准源码、模板、依赖文件、文档、测试、资源和许可声明。排除原 `.git`、`.venv`、缓存、日志、
数据库、发布目录和真实 `.env`、`.secrets`、`configs/app.toml`。仅用合成凭据，日志与证据脱敏。
不操作旧服务、共享数据库或远程仓库。建仓、提交、删除等按授权范围执行，本计划不授予发布或部署权限。

## C1　以 agent-backend 初始化目标工程

- [ ] 在获准的目标建立独立历史，保留 `LICENSE` 和来源标识。沿用根 README、`docs/`、`plans/`、
  `scripts/`、Compose 及忽略规则。把本计划原样复制到目标仓同名路径，先比对版本，再在目标仓
  补记 C0 结果、更新索引并通知主会话。原仓副本只读。
- [ ] 使用 `backend/` 作为 Python 工程根，沿用 `app/`、`pkg/`、`entrypoints/`、`configs/`、
  `migrations/` 和 `tests/` 分工。保留 Python 3.14、uv、pytest、Ruff、Black、mypy。
  从模板 `backend/pyproject.toml` 和 `backend/uv.lock` 起步，调整项目名、聚合 extra 的自引用、开发组和路径。
  审阅锁文件差异，避免顺带升级。按本仓职责调整开发约束、目录说明和文档索引。
  不得使用指向原仓的路径依赖、软链接或依赖原仓构建的镜像。

## C2　完整复制公共包与复用基础实现

- [ ] 从基线完整复制 `backend/pkg/` 至同名路径，保留 `pkg.*`、包内文档、字典、动态注册和惰性导入。
  首次调整前逐项核对相对路径、模式、内容摘要及多余文件。差异为零后记录结果并回报主会话。完整源码保留至 C7 通过，
  初始副本与验收版本间的必要适配须有差异记录。不得因默认安装不带全部 SDK 而提前删包。
- [ ] 直接复用 `backend/app/` 的应用工厂、配置加载、认证、主库用户校验、会话、统一响应和异常、
  中间件、日志追踪、数据库与 Redis 生命周期。保留 Router、Service、DAO 边界和 `pkg` 不反向依赖
  `app` 的约束。逐文件合并同名入口、模型和配置，禁止用目录覆盖。导入业务定义不应启动外部资源。

## C3　迁入任务业务与进程装配

本节相对路径以基线 `backend/examples/apps/celery_tasks/` 为源，以新仓 `backend/` 为目标。

- [ ] 将 `routes.py`、`service.py`、`dao.py`、`models.py`、`schemas.py` 按模板分层并入 `app/`，
  与认证模块共存。保留任务所有权、幂等摘要、取消门禁、主库状态及异常脱敏。`tasks/`、`worker/`、
  `scheduler/` 进入本仓对应目录，继续使用 `pkg.celery_queue` 和 `pkg.scheduler`。邮件等外部副作用保持模拟。
- [ ] 将 `application.py` 及 `worker/application.py` 的装配移至本仓。Worker 和 Beat CLI 引用同一
  `celery_app` 入口，API 生产者由自身生命周期管理。API 只发布，不启用本地结果后端或订阅结果，
  消息保留 `ignore_result=false`，Worker 写入结果库。不得将 API 的配置直接套用到 Worker 或 Beat。
- [ ] 逐项核对 `tasks/scheduler.py` 的 `CELERY_INCLUDE_MODULES`、任务装饰器、`tasks/constants.py`、
  路由和 Beat 调度表。更新 Python 模块路径，保持 `app.tasks.*` 消息名、队列、参数摘要和序列化契约。
  保留按配置投递的超时检查。APScheduler 演示不随服务自动启动。

## C4　统一配置、资源和迁移历史

- [ ] 以 `TaskSettings` 和 `celery_tasks` 应用身份统一 API、Worker、Beat 及迁移。应用模板放在
  `backend/configs/app.example.toml` 和 `backend/.secrets.example`。验证 `redis`、`broker`、`result`
  的目标组合互异，分别使用合成凭据。保留业务 Redis、Broker 与结果库的超时和重试边界，禁止环境变量
  覆盖地址。发布未确认不代表未投递，不能盲目重发。
- [ ] 只迁入任务应用 `alembic.ini` 和 `migrations/`，调整 `env.py` 的导入和应用根，
  使用 `task_metadata()`。保留 `celery_tasks_0001 → celery_tasks_0002` 及基线后续 revision，
  不叠加模板用户表历史。核对唯一 head、任务状态约束和索引，API 就绪及 Worker 订阅前均须校验所属历史。

## C5　独立构建并启动四个进程

- [ ] 将 API 工厂和 `examples.apps.celery_tasks.application:celery_app` 的所有调用点改成本仓入口，
  包括 `entrypoints/api.py`、`run_celery_worker.sh`、CLI、进程测试、发布预检和文档。清除模板固定
  `core` 身份。脚本迁移后修正原 `../../..` 跳转。模板最终镜像不含构建阶段的 uv，容器直接使用
  已安装的 Celery CLI，宿主机脚本才使用 uv。分别验证本机 solo 路径与 prefork 脚本的并发和队列参数，二者时间限制语义不同。
- [ ] 基于原仓 `backend/Dockerfile` 与 `compose.yaml` 为本仓编排 API、业务 Worker、维护 Worker 和
  唯一活跃 Beat。原仓没有任务专属 Compose 覆盖文件。统一镜像版本、应用身份和只读配置，进程命令分开。
  API 每容器一个 Uvicorn Worker，端口仅发布至回环。保持非 root、控制台日志与 Docker 本地轮转。
- [ ] 调整 `backend/entrypoints/deploy.py` 的 `verify_release` 和 `run`。模板只接受 `api` 且只启动它。
  对四个服务逐一核对展开后的镜像、入口、只读挂载、权限、队列和端口，漏项、额外服务或错误身份均拒绝。
  迁移仍只用 API 镜像独立执行。启动使用同一份已核验的展开结果，验证四个服务实际运行。
  仅对非 API 服务替换模板镜像的 HTTP 健康检查，Worker 按指定节点和实际队列、Beat 按周期投递确认就绪。
  负向用例至少包括维护队列配错、重复 Beat 和任务进程误用 API 命令。
- [ ] 业务 Worker 订阅 `celery_queue,default,cron_queue`，维护 Worker 单独订阅
  `celery.reconciler_queue` 指定的队列，模板值为 `celery_maintenance_queue`。核对实际消费者和定时消息，
  修改队列配置后验证路由与订阅一致，防止两个 Worker 都采用脚本默认全队列。检查停机时连接释放。

## C6　接收测试、文档和未决问题

- [ ] 将业务测试放在目标 `backend/tests/tasks/`，移植模板 `tests/pkg/`、`tests/check_install.py` 与
  保留能力的认证、配置、入口和生命周期断言。以目标 `backend/` 为唯一应用根。原 `example_project`
  根据 `request.path.parents[1]` 和目录名选择模板与凭据，移动后改为显式指定本应用。保留
  `--run-postgresql-migrations`、一次性容器和拒绝外部地址的保护，确认从错误工作目录启动仍选中本仓配置。

- [ ] 迁入应用 `tests/`，结合基线 `backend/` 下的 `conftest.py`、`examples/conftest.py` 和
  `examples/tests/support.py` 保留一次性服务、合成配置和进程夹具。调整 `processes.py`、`probe.py`、
  `test_delivery.py` 及测试替换路径。接收 `examples/tests/test_assembly.py` 的任务模板、CLI、共享实例、
  任务状态机 DDL 和 `test_audit_actor_type_migration_matches_model_contract` 的任务审计字段断言，
  以及 `tests/orm/` 中的 Worker 启动、命名空间、独立历史和错误历史用例。按用例记录新位置。
- [ ] 将 `docs/celery/CELERY_IDEMPOTENCY_PG_DESIGN.md` 及适用操作说明迁入本仓，区分历史设计与当前保证。
  README 提供安装、独立配置、迁移、四进程启动、提交、查询、取消和结果未知时的人工核查步骤。
- [ ] 登记 R25（Beat 周期投递后结果订阅与释放，独立于 API 生产者）。复制认证、动态规则或通用测试客户端时
  分别跟踪 A1（注册部分成功）、A3（跨生命周期规则）和 R26（夹具失效）。记录复现前提和未验证部分。

## C7　完整 pkg 下的独立运行验收

在仅含本仓的临时副本预检本机 Docker Unix socket、`postgres:17`、`redis:7.4-alpine`。
仅可终止本轮测试创建的进程和容器。隔离队列与结果库，不能连接或清空已有实例。

- [ ] 清除继承的 `PYTHONPATH`，从锁文件最小安装，核对模块来源。无需 AI SDK 或向量服务。
  独立构建镜像，检查空库到 head、从早期 revision 带样本升级、重复升级及 `alembic check`。
  运行 `test_worker_startup.py` 与真实进程验证，错误配置或错误历史下 API 不就绪且 Worker 不消费。
- [ ] 启动四个进程，从注册、登录到 `POST /v1/celery-tasks/idempotent-sum/create` 提交 7 与 11，
  用 `GET /v1/celery-tasks/{record_id}` 确认主库为 `SUCCEEDED`，按相同 `task_id` 核验结果库
  消息中 `result` 为 `{"x": 7, "y": 11, "result": 18}`。确认同用户同键同载荷返回
  原记录，换载荷返回业务码 40900。验证越权读写被拒和命名空间隔离。
- [ ] 运行 `test_celery_task_postgresql_integration.py` 和 `test_delivery.py`。在投递与回写竞争中
  核对领取次数与模拟副作用次数。分别验证排队取消、执行中协作取消、门禁关闭返回 40901。
  在模拟操作后中断本轮业务 Worker，保持维护 Worker 和 Beat 工作，观察超时进入 `ORPHANED`、
  旧执行者不能写回且不自动重投。端口连通或仅取得任务 ID 不算通过。
- [ ] 观察 Beat 周期投递与维护队列实际消费，验证 API 不订阅结果，核对停机释放，保留完整副本可恢复版本、
  收集清单和运行证据。将 R25 的观察与拆分引入的差异分开记录。

- [ ] 核对本阶段下列检查的实际选择、退出码和必要集成场景，记录未验证项。仅导入成功、跳过集成或
  只跑单测均不可进入 C8。对照初始清单确认完整包仍在，回报可恢复版本及验证结果。

### C7 和 C9 的验证命令

下列为目标布局下的计划命令。在隔离副本的 `backend/` 运行。以保留 `celery` extra 和 `dev` 组为例，
若依赖已并入默认组，按实际锁文件调整并在本仓 README 记录最终命令。最小运行环境单独执行
`uv sync --locked --no-default-groups --extra celery` 并用 `uv run --no-sync` 验证 API 及进程，
不借用下列开发环境。先检查本机镜像和测试目标。集成命令只覆盖迁入的业务目录，另按映射逐项运行
迁移、部署及进程集成用例，不把未选中或跳过记为通过。

```bash
uv run --locked --all-extras --group dev python -m pytest --collect-only -q
uv run --locked --all-extras --group dev python -m pytest -m "not integration"
uv run --locked --extra celery --group dev python -m pytest tests/tasks -m integration --run-postgresql-migrations -rs
uv run --locked --all-extras --group dev ruff check .
uv run --locked --all-extras --group dev ruff format --check .
uv run --locked --all-extras --group dev mypy .
uv run --locked --all-extras --group dev black --check .
```

以上检查在不同依赖组合间分开运行。核对用例清单、进程退出码和实际业务结果，保留原检查强度。
仅在核实为空且归本轮所有的 PostgreSQL 库上执行 `alembic upgrade head` 和 `alembic check`。
带样本升级另用一次性库。不得修改已使用的 revision、跳过迁移或对旧库执行降级。

## C8　按使用证据裁剪本仓 pkg

- [ ] C7 所有必要场景通过后才开始。结合导入、运行时注册、可选后端、脚本、镜像、数据文件、
  测试及公开说明核对传递依赖。优先核对 `pkg.agents`、`pkg.llm`、`pkg.embeddings`、`pkg.vectors` 等候选项。
  逐项记录使用方、保留或移除理由。证据不足时保留。
- [ ] 按能力分批调整授权范围内的文件，联动 extras、锁文件、镜像、安装检查、独立消费者测试和文档。
  不为通过检查删除有效断言。没有可裁剪项时说明依据，仍需 C9。若回退，按 C7 版本恢复受影响的模块、
  配套数据和依赖，重跑失败场景。禁止整仓重置或通过修改数据库版本绕过错误。

## C9　独立复核、全新环境复验与交付

- [ ] 另做一次针对最终文件的审查，逐项比对来源契约、入口、失败路径、资源释放及测试实际选择。
  搜索旧 `examples.*` 导入、配置路径、镜像依赖、测试替换目标和脚本字符串。修订后复核最终差异。
- [ ] 仅用目标交付文件，在全新环境从最终锁文件重装、重建镜像，重跑 C7 全部场景、保留模块的独立
  消费测试和质量检查。对照裁剪前后用例、失败、跳过与依赖变化，解释差异。按 README 从零复现，
  排除本地缓存、隐式路径或其他仓库掩盖缺件。
- [ ] 将最终版本、来源映射、完整复制比对、裁剪清单、前后验证记录、未决风险和回退点交给主会话。
  保留可恢复副本，不改原仓或另一子项目。

交付后由主会话在总计划阶段 4 独立复核。收到问题后只在本仓修订，复验并回报新版本。
确认接收后再在本仓归档并修订索引。

每阶段先独立复核该阶段的最终差异，修订后复验。在本计划对应项下记录版本、工作目录、命令、依赖组合、观察结果和缺口。C2、C7、C9 及阻塞时
提交阶段摘要，不能假设会话自动同步。仅清理本轮创建的资源，按容器 ID 和进程句柄核对。遇到超时先确认
实际状态，禁止盲目重放。缺少环境时保持待验证，告知主会话，不用旧结果替代。迁移不等于修复历史问题，
新引入的回退必须修正并复验。
