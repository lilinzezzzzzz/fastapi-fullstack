# 未完成计划

本目录保存尚未执行、实施中、待验证或待拆分的开发计划。

- [fastapi-fullstack 项目更名与公共库迁移执行计划](FASTAPI_FULLSTACK_LIBS_MIGRATION_PLAN.md) 代码迁移和本地验收已完成，实际目录及远程更名待确认。
- [Agent 打断与原 run 恢复技术设计](AGENT_INTERRUPT_RESUME_DESIGN.md) 仅适用于助手完整参考版本。已补验 PostgreSQL 并发领取、租约接管、真实 SSE 断连与跨进程恢复、容器 SIGTERM 与真实 SDK 接入合成服务的收尾。最长退出预算及外部供应商取消仍待验证。
- [配置目录迁移到嵌套 TOML 与配置模型实施计划](CONFIG_TOML_MIGRATION_EXECUTION_PLAN.md)：已实施并通过单元/配置测试；Docker CLI 不可用，Compose 配置和实际部署验证待补，因此暂留 `pending/`。

## 历史交接材料

[架构减法总计划](../completed/BACKEND_PROJECT_SPLIT_AND_SIMPLIFICATION_PLAN.md)已归档。[拆分基线](split/README.md)与以下交接版保留原路径，实际执行记录在相应目标仓的 `plans/completed/` 下。

- [助手交接单](split/assistant.md) · [A0–A9 交接版](AGENT_ASSISTANT_EXTRACTION_PLAN.md)
- [任务交接单](split/celery.md) · [C0–C9 交接版](CELERY_TASK_SERVICE_EXTRACTION_PLAN.md)
