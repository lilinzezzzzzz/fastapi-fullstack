# 技术文档

从[项目首页](../README.md)了解仓库布局。核心 API 只有认证和健康检查；
[HTTP 与 SSE](../backend/examples/api/README.md) 是独立运行的开发示例。

## 适用状态

每篇领域文档在标题后标明主要用途。索引、协作规则和开发事项不使用这套分类。

| 状态 | 阅读范围 |
| --- | --- |
| 当前实现 | 本仓维护的功能、操作步骤及其限制。局部示例和备选方案以章节说明为准。 |
| 通用参考 | 可跨项目使用的原理、语言特性或选型方法。 |
| 设计方案 | 拟议的架构或功能，需核对实际落地范围。 |
| 技术预研 | 尚未决定采用的候选技术及验证思路。 |
| 历史资料 | 原项目的实现、旧设计或已移交的功能。原命令和验收结论仅适用于当时版本。 |

## 配置与运行

| 任务 | 阅读入口 |
| --- | --- |
| 安装依赖、选择可选组件、检查锁文件 | [uv 工作流](development/uv_use_guide.md) |
| 准备应用配置、启动服务、运行测试 | [后端快速开始](../backend/README.md#快速开始) · [测试与质量检查](../backend/README.md#测试与质量检查) |
| 从 agent-backend 升级 | [配置迁移、导入路径和旧协议](development/fastapi_fullstack_migration.md) |
| 部署核心服务 | [Compose 发布预检与部署](../README.md#docker-compose) · [日志输出与轮转](logging/log_rotation.md) |

## 开发与数据

- [认证与会话](auth/auth_module_guide.md)涵盖注册、登录、当前用户、登出和历史会话读取。
- [数据库迁移](development/database_migrations.md)说明 PostgreSQL 初始化、版本升级、离线 SQL、回退及 SQLite 的使用范围。
- [数据库生命周期](development/database_lifecycle.md)说明连接池、Session、事务和资源释放。涉及并发写入时参阅[锁选型指南](development/lock_selection_guide.md)。
- [新增普通业务](../backend/README.md#新增普通业务)介绍路由与应用分层。复用基础组件时参阅[公共库依赖与独立安装](../backend/libs/README.md)。
- [向量检索与 RAG 接入指南](rag/vector_retrieval_guide.md)从离线示例开始，介绍仓储、检索模式、权限过滤和上下文组装。

## 追踪与排查

- [项目接入与验证](opentelemetry/project_integration_and_persistence.md)说明如何配置追踪、关联请求日志、确认导出结果。
- [上下文传播与 OTLP 原理](opentelemetry/opentelemetry_context_and_otlp.md)解释 Trace 的传播、上报、存储与查询。

## 技术参考与历史方案

以下资料按领域维护并随 Git 分发。每篇开头标明适用状态。设计和预研供选型参考，历史资料保留拆分前的设计和验证边界。
原技术文档可在仓库根运行 `git show dbcbdb2:docs/<领域>/<文件名>` 查阅。打断与恢复设计由事项归档迁入。

### 助手设计

- [Agent 记忆与 200k 上下文工程方案](agent/agent_memory_context_design.md)
- [Agent 存储后端技术方案](agent/agent_storage_backend_design.md)
- [AgentScope 2.0 Agent Service 接入方案](agent/agentscope_service_integration.md)
- [Agent 打断与原 run 恢复技术设计](agent/agent_interrupt_resume_design.md)
- [Agent 受管理运行（打断与恢复）使用说明](agent/managed_run_lifecycle.md)

### 身份应用

- [第三方登录集成指南](auth/third_party_login_guide.md)

### 任务系统

- [Celery PostgreSQL 状态机设计](celery/CELERY_IDEMPOTENCY_PG_DESIGN.md)

### 检索与入库方案

- [RAG 知识库 / 文档 / Chunk ORM 管理后台技术方案](rag/kb_orm_admin_design.md)
- [Lightweight Agentic RAG 技术方案](rag/lightweight-agentic-rag.md)
- [PDF 文档解析与入库技术方案](rag/pdf_ingestion_design.md)
- [RAG 工程分类与技术选型](rag/rag-engineering-classification-selection.md)

### AI 平台

- [AI 中台数字人算力动态调度](ai-platform/AI中台数字人动态算力调度.md)

### Python 工程笔记

- [Python `@dataclass` 实战指南](development/dataclass_use_guide.md)

## 开发事项

仍需执行或验收的工作见[待办事项](issues/pending/README.md)。
事项归档和验收记录仅在本地 `issues/archived/` 保存，保护方式见[开发事项索引](issues/README.md)。
