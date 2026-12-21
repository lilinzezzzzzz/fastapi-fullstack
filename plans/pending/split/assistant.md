# agent-assistant 交接单

实施会话只负责 `/Users/lilinze/Developer/local-workspace/agent-assistant`。当前未建仓。
收到实施授权后，先读[共同基线与恢复步骤](README.md)和[助手计划](../AGENT_ASSISTANT_EXTRACTION_PLAN.md)，
按 A0–A9 执行。只读工程来源为 `/Users/lilinze/Developer/local-workspace/agent-backend/runtime/split-baselines/ada808f8b87bde2a/source.tar.gz`。
子计划从原仓 `plans/pending/AGENT_ASSISTANT_EXTRACTION_PLAN.md` 另取复核版，SHA-256 为
`fb3779fc1c833ae54eb99d73e2257679dd4968a7174c23649dfb1096187e6844`。
核验后原样交给新仓同名路径，原仓不写入。不要从还原副本复制旧计划。

## 隔离与安装

- 验收项目名建议 `extract-ai-ada808f8`，镜像 `agent-assistant:ada808f8`。宿主机 API 优先回环 8004，
  双实例及 PostgreSQL、Redis、Milvus 使用本轮动态回环端口。专用空库 `extract_ai` 和独占 Redis，
  集合名按运行添加唯一后缀。启动前检查资源归属，遇到冲突另选空闲资源并记录，不复用旧资源。
- 运行依赖取 `backend/pyproject.toml` 的基础组及 `ai`（`llm` + `vector`），覆盖 OpenAI、HTTP 客户端、
  PyMilvus、gRPC、NumPy 等。开发测试加 `dev`。保留模板自引用时改为新项目名，核对安装检查中
  `llm`、`vector`、`ai` 所验证的能力。全量开发环境仅用于完整检查，不用其证明最小安装。
- A2 从[完整清单](pkg.tsv)逐项核验 111 个文件，保留全部源码至 A7 通过。
  不要求运行环境安装 Celery，A8 再判断队列和调度组件去留。

## 来源与目标

源目录为 `backend/examples/apps/ai_assistant/`，基线共 93 个文件。下表的目标均相对新仓 `backend/`，
文件全集以 [files.tsv](files.tsv) 为准。表内同名模块逐项合并，保留模板工厂的扩展点。

| 来源 | 目标及核验 |
| --- | --- |
| `app.py`、`config.py`、`deploy.py` | 复用 `app/main.py`、`app/config.py`、`entrypoints/api.py` 和 `entrypoints/deploy.py`。原工厂 `examples.apps.ai_assistant.app:create_app`，身份 `ai_assistant`，模型 `AISettings`。保留 RequestDrain、错误脱敏、客户端释放 |
| `configs/app.example.toml`、`.secrets.example` | 同名置于工程根对应位置。使用 mock + memory，禁止真实模型。检查新根解析、缺配置拒绝、错误应用标签及只读挂载 |
| `agents/`、`rag/`、`demo.py`、`infra/`、`services/`、`routers/`、`cache/`、`schemas/`、`dao/`、`models/` | 对应 `app/` 下职责，合并包导出。保留模拟工具、确认、流式与托管运行。用户表加七张助手表，由 `assistant_metadata()` 选择 |
| `alembic.ini`、`migrations/` | 置于工程根，`ai_assistant_0001 → ai_assistant_0002`。第二条校验活跃账号及手机号唯一性，带样本验证，不叠加核心历史 |
| 原仓根 `compose.ai.yaml`、`backend/Dockerfile.ai` 和专用忽略文件 | 合并模板后独立构建，去掉核心派生镜像、旧 overlay 和旧挂载根。主机端口与容器 8000 分开 |
| `tests/`、README、订单与支付说明 | `tests/assistant/` 与本仓文档。接收原仓 `plans/pending/AGENT_INTERRUPT_RESUME_DESIGN.md`、`docs/agent/`、`docs/rag/` 相关资料，保留历史环境、限制和未验收项。目录约束按目标职责整理 |

## 验收对照

- [路由](routes.tsv)中助手 17 个 OpenAPI 操作及 2 个健康入口。登录与注册匿名，业务和会话操作使用用户
  Token，内部评测仅走签名。复验跨用户拒绝、重复确认、断连后跨实例恢复、旧执行权失效、证据过滤与审计。
- [测试](tests.tsv)按 A 和共同职责取用。助手目录离线 213 项通过。集成 11 项中 4 项真实供应商默认排除，
  其余 7 项覆盖 PostgreSQL 并发领取、Redis 命名空间与会话过期、三项本机真实进程、隔离 Milvus。
  必须保留 `test_live_assistant.py`，排除 `test_live_provider.py`。共用模板、三项冷导入、两项 AI 部署
  和拒绝外部目标单独核对。审计行为迁移 `test_agent_audit.py`，共享任务表审计列断言交由 C。
- 接收 `test_separate_application_history[ai_assistant]`、`test_autogenerate_freezes_json_types_and_renders_new_revisions`
  的助手部分，保留 JSONB、错库拒绝及无数据改写断言。共享会话、就绪、异常退出按本仓配置验证。
- [质量基线](quality.tsv)中助手目录 mypy 257 个错误，Black 涉及 9 文件，另核对公共包。
  遗留问题 R22、R23、R24、A2 和适用的 A1、A3、R26 按子计划移交。A2、A7、A9 阶段及阻塞时回报主会话。
