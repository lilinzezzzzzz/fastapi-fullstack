# 技术文档

从[项目首页](../README.md)了解仓库布局。核心 API 只有认证和健康检查；
[HTTP 与 SSE](../backend/examples/api/README.md) 是独立运行的开发示例。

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

当前开发工作见[待办计划](../plans/pending/README.md)，归档方式见[开发计划索引](../plans/README.md)。
