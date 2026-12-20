# celery-task-service 交接单

实施会话只负责 `/Users/lilinze/Developer/local-workspace/celery-task-service`。当前未建仓。
收到实施授权后，先读[共同基线与恢复步骤](README.md)和[任务计划](../CELERY_TASK_SERVICE_EXTRACTION_PLAN.md)，
按 C0–C9 执行。只读工程来源为 `/Users/lilinze/Developer/local-workspace/agent-backend/runtime/split-baselines/ada808f8b87bde2a/source.tar.gz`。
子计划从原仓 `plans/pending/CELERY_TASK_SERVICE_EXTRACTION_PLAN.md` 另取复核版，SHA-256 为
`f7622c82ac3f21d888fdef5ca5d1ccc5c1808e8a94575c8d8f4d75e526ebfd26`。
核验后原样交给新仓同名路径，原仓不写入。不要从还原副本复制旧计划。

## 隔离与安装

- 验收项目名建议 `extract-tasks-ada808f8`，镜像 `celery-task-service:ada808f8`。API 优先回环 8003。
  本轮另建 PostgreSQL 空库 `extract_tasks` 和独占 Redis，服务选用动态回环端口。会话、Broker、结果
  分别使用独立目标，可在本轮同一 Redis 内用库号 0、1、2。隔离命名空间与 Beat 文件。遇到冲突改用
  空闲资源并记录，不清理他人资源。禁止接管旧消息。
- 运行依赖取 `backend/pyproject.toml` 基础组和 `celery`，含 Celery、Kombu、Billiard、APScheduler、
  RedBeat 及声明的传递约束。开发测试加 `dev`。检查 `celery` 安装组合和测试进程实际导入来源。
  不用全量开发环境证明无需 AI SDK。C2 从[完整清单](pkg.tsv)核验 111 个文件，C7 通过前不删源码。

## 来源与目标

源目录为 `backend/examples/apps/celery_tasks/`，基线共 48 个文件。目标相对新仓 `backend/`，
文件全集以 [files.tsv](files.tsv) 为准。

| 来源 | 目标及核验 |
| --- | --- |
| `app.py`、`config.py`、`configs/app.example.toml`、`.secrets.example` | 工厂 `examples.apps.celery_tasks.app:create_app` 并入本仓 API 装配，`TaskSettings` 与身份 `celery_tasks`。模板置于工程根对应位置 |
| `routes.py`、`service.py`、`dao.py`、`models.py`、`schemas.py` | 分别并入 `app/routers/api/`、`app/services/`、`app/dao/`、`app/models/`、`app/schemas/`，与用户模块共存。保留 `task_metadata()` 的用户表与任务记录 |
| `application.py`、`worker/`、`tasks/`、`scheduler/`、`run_celery_worker.sh` | 本仓装配、任务与入口。替换 `examples.apps.celery_tasks.application:celery_app` 的 CLI、脚本、进程测试和 include 路径，保留消息名。API 生产者不订阅结果 |
| `alembic.ini`、`migrations/` | 置于工程根，`celery_tasks_0001 → celery_tasks_0002`。第二条校验活跃账号及手机号唯一性，不叠加核心历史 |
| `tests/`、README、原仓 `docs/celery/CELERY_IDEMPOTENCY_PG_DESIGN.md` | `tests/tasks/` 及项目文档。更新 `processes.py`、`probe.py`、CLI 参数和测试中的应用根。保留历史限制，按目标职责整理约束 |

## 注册与验收对照

合成配置加载 `celery_app.loader.import_default_modules()` 后观察到 11 个应用任务、4 个队列、5 项调度。
下表结合 `tasks/scheduler.py` 的路由和调度定义解读。未启动 Worker 或实际投递。

| 任务名 | 目标 |
| --- | --- |
| `app.tasks.celery_tasks.` 后接 `clean_expired_tokens`、`generate_daily_report`、`heartbeat`、`number_sum`、`send_welcome_email`、`sync_user_data`、`warmup_cache` | 普通路由 `celery_queue`。Beat 每 15 分钟的加法指定 `cron_queue`，30 秒加法不指定队列，保留普通路由 |
| `app.tasks.celery_idempotency_demo.sum_numbers` | `celery_queue`，保留参数摘要及同键冲突语义 |
| `app.tasks.celery_task_submitting_reconciler`、`app.tasks.celery_task_queued_reconciler`、`app.tasks.celery_task_execution_reconciler` | 三项维护调度，默认 `celery_maintenance_queue`，与 `celery.reconciler_queue` 同步 |

- 业务 Worker 还订阅 `default`。维护 Worker 单独订阅维护队列，仅一个活跃 Beat。原模板
  `verify_release` 和 `run` 只接受或启动 API，须一并调整预检、服务启动和非 HTTP 健康检查。
- [路由](routes.tsv)中任务项目有 7 个 OpenAPI 操作和 2 个健康入口。验证授权、提交、查询、取消、
  40900 与 40901、主库终态、结果库载荷及未知副作用不重投。
- [测试](tests.tsv)按 C 和共同职责取用。任务目录离线 135 项通过，集成 13 项仅收集。
  接收模板、缺配置拒绝、Worker/Beat 共享实例、状态机 DDL 和任务审计列。另接收
  `test_correct_worker_consumes_only_its_namespace`、`test_separate_application_history[celery_tasks]`、
  `test_real_uvicorn_and_worker_gates` 中错误历史下拒绝订阅且哨兵消息仍在的部分。原仓保留核心和 HTTP 分支。
- [质量基线](quality.tsv)中任务目录 mypy 4 个错误，Black 涉及 2 文件，另核对公共包。跟踪
  R25 及适用的 A1、A3、R26。C2、C7、C9 阶段及阻塞时回报主会话。
