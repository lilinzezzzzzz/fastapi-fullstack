# 从 agent-backend 迁移到 fastapi-fullstack

> **适用状态**　当前实现。用于从 agent-backend 迁入本仓，旧路径仅供对照。

后端工程根目录为 `backend/`，以下 Python 导入均相对该目录。项目更名后，已有环境应显式保留原运行身份。
升级部署前先读[现有环境升级](../../README.md#现有环境升级)，再按[部署预检](../../README.md#docker-compose)核对镜像、清单和挂载。

## 本地配置迁移

以下路径相对仓库根。切换版本前先妥善保存旧运行文件，尤其是已被 Git 跟踪且在本机改过的配置。
如果目标文件已存在，逐项合并并保留本地设置，避免直接覆盖。

| 旧来源 | 新位置 | 核对内容 |
| --- | --- | --- |
| `configs/app.local.toml` | `backend/configs/app.toml` | 按[核心模板](../../backend/configs/app.example.toml)逐组迁移，补齐应用身份与 Redis 连接、读写超时，去掉旧业务分组。 |
| 仓库根 `.secrets` | `backend/.secrets` | 仅迁入[核心凭据模板](../../backend/.secrets.example)声明的字段。旧业务凭据单独保管，核对引号和特殊字符，避免依赖变量插值。 |
| 根 `.env` 的 `APP_ENV` | `backend/configs/app.toml` 的 `app.environment` | 显式填写环境。根 `.env` 仅供 Compose 使用，编排参数见[编排模板](../../.env.compose.example)。 |

确认应用能从新配置加载后，若根 `.env` 仅含旧的 `APP_ENV`，将原件移到受限的本地恢复目录，
避免占用 Compose 的默认文件名。目标已有同名文件时先核对，禁止覆盖。
若还包含编排参数，保留有效值并按模板逐项合并。单独运行后端无需创建根 `.env`。
需要部署时，按[Compose 初始化与预检](../../README.md#docker-compose)准备编排参数，并单独核对容器网络、日志和调试设置。

按[连接池与慢 SQL 配置说明](../../backend/README.md#业务-redis-超时与升级)核对
`redis.max_connections` 与 `db.slow_query_threshold_seconds`。旧文件省略这两项时继续使用 20 和 0.5 秒。
如需回切旧版，应同时回切配置文件，旧模型会拒绝新字段。

保留数据库和 Redis 目标、原应用名和追踪服务名。旧配置缺少 `app.name` 时，先核对原部署身份。
已有命名空间的会话和规则依赖相同的 `app.name` 与 `app.environment`。更早版本的无前缀会话键不会自动转换。
切换前核对动态禁用规则，必要时安排重新登录。相对日志和 SQLite 路径以新应用根为基准，需复核实际落点。

按[后端配置说明](../../backend/README.md#2-准备配置)限制文件权限，确认运行文件被 Git 忽略。
HTTP 示例仍从 `backend/examples/api/` 下读取独立配置与凭据。迁移前后都不要将真实配置或凭据加入 Git。

## 导入路径

| 旧导入 | 迁移方式 |
| --- | --- |
| `pkg.toolkit.*` | 保留的工具从 `libs.utils` 对应子模块导入，例如 `from libs.utils.json import orjson_loads` |
| `pkg.agents` | 已移除，没有 `libs.agents` 或兼容别名 |
| 其余 `pkg.*` | 保持子包名，切换到 `libs.*` |
| `app.utils.signature` | `app.infra.signature`，签名实现仍由 `libs.security` 提供 |
| `app.utils.stream` | `app.core.stream`，单块超时参数为 `chunk_timeout` |

同步检查动态导入、测试替换目标、子进程脚本、镜像和目录复制清单。独立使用组件时按
[公共库依赖表](../../backend/libs/README.md#依赖和释放责任)携带子包和静态资源，按需安装 SDK。
移动工程目录后从锁文件重建虚拟环境，避免启动脚本仍指向旧路径。

## 工具取舍

[工具目录](../../backend/libs/utils/)保留 JSON 编解码、Decimal 精度判定、ISO 时间转换、脱敏、
控制字符和 LIKE 转义、异常摘要、中间件上下文及 gRPC 通道。下表列出已移除的函数及迁移时需保留的行为。

| 原模块与函数 | 迁移注意事项 |
| --- | --- |
| `timer.convert_to_utc`、`get_utc_timestamp` | 原逻辑将无时区时间视为 UTC，带时区时间转换为 UTC。时间戳取整数秒。 |
| `string.hash_to_int` | 原实现使用 `xxhash.xxh64_intdigest`。已有持久化值须沿用原算法，调用方自行声明依赖。 |
| `string.generate_unique_filename`、`template_substitute` | 原文件名前缀为 UUID 的十六进制字符串和下划线。模板按需选择 `Template.substitute` 或 `safe_substitute`。 |
| `string.validate_phone_number`、`build_url` | 在业务层明确号码地区规则。用 `urllib.parse` 组装 URL 时显式处理协议、主机、路径前缀和查询编码。 |
| `dict.extract_dict`、`deep_compare_dict` | 按键筛选时保留原字典顺序。比较前限定输入为字典或 `None`。 |
| `list.unique_list`、`unique_iterable` | 对可哈希元素用 `dict.fromkeys` 保序去重。前者默认过滤 `None`，后者对集合输入排序。 |
| `list.ensure_list`、`diff_list`、`merge_list` | `ensure_list` 将 `None` 转为空列表，列表原样返回，单值包装为列表。后两者分别计算无序对称差和并集。 |

## 示例与旧协议

当前只保留[独立 HTTP 示例](../../backend/examples/api/README.md)。旧助手、任务和第三方登录应用已移出，
核心不提供原业务路由、Worker、Beat 或示例部署入口。需要在自己的应用中接入检索时，请参阅
[向量检索与 RAG 接入指南](../rag/vector_retrieval_guide.md)。旧数据库、队列、凭据与检查点不会自动迁移。

旧执行器和工具可在本仓提交 `b0f85dd` 的 `backend/pkg/agents/` 与 `backend/pkg/toolkit/` 查阅。
恢复旧 run 还需要匹配的业务版本和存储协议。恢复前核对检查点版本、执行权和工具重放策略；
副作用结果未知时先查业务回执。即使未传入 runtime，旧执行器也可能向 `IDEMPOTENT` 工具传入
`_agent_tool_call_id`。模型的 `call_id` 不能替代这个业务幂等键。

有完整 Git 历史的读者可从仓库根只读查阅旧协议及其验证边界。

```bash
git show dbcbdb2:docs/agent/managed_run_lifecycle.md
```
