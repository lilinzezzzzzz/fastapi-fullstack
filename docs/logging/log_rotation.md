# 日志输出与轮转部署方案

> **适用状态**　当前实现。适用于核心 API 容器的日志输出与轮转。

核心应用使用 Loguru。默认模板向控制台写 JSON 日志，Compose 使用 Docker `local` 驱动轮转。
本地调试或直接部署到 Linux 时可显式开启文件输出。应用向固定的 `app.log` 追加内容，轮转与长期采集由部署方负责。

## 应用配置

在各自应用的 `configs/app.toml` 中调整 `[log]` 表。环境名不自动选择输出方式。

| 字段 | 模板值 | 含义 |
| --- | --- | --- |
| `level` | `"INFO"` | 所有应用输出的最低等级。旧配置缺省时沿用 `INFO` |
| `format` | `"json"` | 可选 `"text"` 供本地阅读 |
| `console_enabled` | `true` | 输出到 stderr |
| `file_enabled` | `false` | 向固定文件追加，应用不限制文件大小 |
| `base_dir` | 未设置 | 开启文件输出时必填。相对路径基于所属应用根解析 |
| `sql_statements_enabled` | `false` | 启用后，API 将 `sqlalchemy.engine` 的 INFO 日志转发到当前 Loguru 输出目标 |

至少启用一个输出目标。核心使用 `backend/`，HTTP 示例使用 `backend/examples/api/`。
例如 `base_dir = "logs"` 分别对应 `backend/logs/` 和 `backend/examples/api/logs/`。
Compose 发布预检要求仅启用 JSON 控制台输出。日志中的 `record.extra.app` 和 `record.extra.environment`
来自应用身份，从应用日志初始化的第一条记录起生效。

`level` 接受大写的 `TRACE`、`DEBUG`、`INFO`、`SUCCESS`、`WARNING`、`ERROR`、`CRITICAL`。
它与 `debug`、Uvicorn 的源日志等级相互独立。开启 SQL 语句日志后，仍需将阈值设为 `INFO` 或更低才能看到语句。

## 日志格式

text 格式用于本地阅读，字段顺序为：

```text
time | level | location | trace_id | message
```

控制台自动判断是否着色，文件禁用颜色。TEXT 只展示上述字段及异常栈。
需要在文本中显示的业务标识应写入消息模板，不自动追加 `extra` 数据。

JSON 模式使用 Loguru 的 `serialize=True`，每条日志是一个独立 JSON 对象，实际落盘只占一行。
顶层为 `text` 和 `record`；`text` 保留消息和格式化的异常栈，结构化字段由 Loguru 原生序列化。
下面为便于阅读而格式化展示的部分字段：

```json
{
  "text": "response log, http.request.completed, method=GET, path=/v1/items/42, status=200, elapsed=23.56ms\n",
  "record": {
    "message": "response log, http.request.completed, method=GET, path=/v1/items/42, status=200, elapsed=23.56ms",
    "level": {"icon": "ℹ️", "name": "INFO", "no": 20},
    "name": "app.middlewares.recorder",
    "function": "__call__",
    "extra": {
      "app": "sample",
      "environment": "local",
      "trace_id": "019f9223fc8a72fca871cca296801911",
      "event": "http.request.completed",
      "method": "GET",
      "path": "/v1/items/42",
      "status_code": 200,
      "elapsed_ms": 23.56
    },
    "exception": null
  }
}
```

- `record.time.repr` 使用目标时区，`record.time.timestamp` 是同一时刻的 Unix 时间戳。
- `record.extra.trace_id` 用于关联 Trace；没有请求上下文时为 `-`。普通日志不自动注入 `span_id`。
- 默认情况下，消息的命名参数和绑定的上下文都保存在 `record.extra`。数值和布尔值保留原类型。
- 日志不再预置 `json_content` 字段，也不对这个名称执行特殊处理。
- 异常信息位于 `record.exception`，字段为 `type`、`value` 和布尔型 `traceback`；完整异常栈位于 `text`。
  `diagnose=False` 继续生效，异常诊断不展开局部变量值。
- 原生记录还包含文件、进程、线程等元数据，不再维护项目自定义的 JSON 字段集合。

此前使用顶层 `timestamp`、`severity_text`、`trace_id`、`code`、`attributes` 或
`exception.stacktrace` 的采集和查询规则需要迁移：

| 原字段 | 当前字段 |
| --- | --- |
| `message` | `record.message` |
| `timestamp` | `record.time.repr` / `record.time.timestamp` |
| `severity_text` | `record.level.name` |
| `trace_id` | `record.extra.trace_id` |
| `code.namespace` / `code.function` / `code.lineno` | `record.name` / `record.function` / `record.line` |
| `attributes.*` | `record.extra.*` |
| `json_content` | 已移除专用约定，通过 `bind(...)` 添加业务字段 |
| `exception.type` / `exception.message` | `record.exception.type` / `record.exception.value` |
| `exception.stacktrace` | `text` 中的格式化异常栈 |

### 调用方如何选择日志内容

普通状态日志直接写消息。单条事件优先用命名参数，只有同一操作的多条日志共享字段时才使用
`bind()`。业务字段用 `snake_case`，耗时用数值型 `elapsed_ms`，错误类型用 `error_type`。
入口传给 `init_logger(extra=...)` 的固定字段优先于同名业务绑定。全局配置不能占用
`trace_id`、`logger_name`、`event`，这三项分别由请求上下文、标准日志转发器和事件调用方提供。
初始化与关闭失败时的处理见[公共库日志生命周期](../../backend/libs/README.md#日志生命周期)。

以下片段假设入口已初始化日志。第一条的 `user_id` 同时出现在文本和 JSON 中，`event` 仅作为结构化字段保存。
任务示例在两条日志间复用身份，使用位置参数把已绑定的标识显示在 TEXT 中。

```python
from libs.logger import logger

logger.info(
    "User {user_id} logged in successfully",
    user_id="sample-user",
    event="auth.login.succeeded",
)

task_id = "sample-task"
log = logger.bind(task_id=task_id, task_name="notify")
log.info("Task [{}] started.", task_id, event="task.started", queue_wait_ms=0.2)
log.info(
    "Task [{}] completed in {elapsed_ms}ms.",
    task_id,
    event="task.completed",
    elapsed_ms=15.2,
)
```

默认启用异步队列，日志字段需要能通过进程队列传递。只绑定必要的字符串、数字、布尔值、空值和由它们
组成的小型字典或列表。先将 UUID、日期等转换成约定格式。直接绑定请求、连接、函数等对象可能使整条日志丢失。

由调用方选择可公开的数据。日志库不会自动脱敏消息、异常或 `extra`。命名参数即使未在模板中引用也可能写入 JSON。
HTTP 客户端从 URL 中只取主机，验签失败不记录原始签名和验签输入。异常内容可能带有外部数据时，使用
`logger.error("Operation failed, type={error_type}", error_type=type(exc).__name__)`。
仅在允许记录异常值和堆栈时使用 `logger.exception("Operation failed")`。
不要把标准库的 `exc_info=True` 作为 Loguru 的消息参数。

### 事件查询与统计

按 `record.extra.event` 筛选事件，按 `record.extra.trace_id` 关联同一请求。旧版按
`response log, processing time=` 提取秒数的查询应改用数值字段 `record.extra.elapsed_ms`。
统计请求次数时使用请求结束事件，避免重复计入 DEBUG 开始事件或手动开启的 Uvicorn 访问日志。

请求开始和结束事件使用同一个 `record.extra.path`，取自请求进入中间件时的 ASGI `scope["path"]`，
不含查询串。即使未匹配路由或请求被提前拦截，也保留实际路径。默认 INFO 日志可见路径中的动态值，
请勿将凭据等敏感数据放入路径。应用请求日志不再输出 `route`，路径归一化和接口聚合由下游分析系统处理。
OpenTelemetry 请求 Span 继续使用 FastAPI 的路由模板，例如 `GET /v1/items/{item_id}`。

| 事件 | 字段和含义 |
| --- | --- |
| `http.request.started`（DEBUG） | `client_ip`、`method`、`path` |
| `http.request.completed`（INFO）、`http.request.failed`（ERROR）、`http.request.cancelled`（INFO） | `method`、`path`、HTTP 整数状态码 `status_code`、`elapsed_ms`。尚未开始响应时 `status_code` 为 `null` |
| `http.business_exception`、`http.validation_failed`、`http.unexpected_exception` | 记录 `error_type`。业务异常和校验错误还记录 `error_code`，校验错误包含 `error_count` |
| `http.stream.timed_out`、`http.stream.failed` | SSE 内部处理的单块超时或异常。根据事件记录 `timeout_seconds` 或 `error_type` |
| `http.guard.blocked`、`http.guard.load_failed` | 拦截时记录 `method`、`path` 和 `rule_id`，读取规则失败时只记录错误类型 |
| `database.slow_query` | 单次游标执行耗时严格超过阈值。记录 `database_role`（`primary` 或 `replica`）、`elapsed_ms`、`threshold_ms` 和布尔值 `executemany`，不记录 SQL 和绑定参数 |
| `auth.login.succeeded`、`auth.registration.succeeded`、`auth.logout.succeeded`、`auth.logout.session_not_found` | `user_id` 为字符串。注册成功事件要求账号创建和会话签发均成功 |
| `auth.registration.failed`、`auth.session_storage.failed`、`auth.user_storage.failed` | 记录意外注册错误或存储错误类型。登录凭据错误、注册冲突等预期拒绝由业务异常事件记录 |
| `http.client.started`、`http.client.completed`、`http.client.failed`、`http.client.cancelled` | 出站请求的 `method`、`host` 和布尔值 `stream`。结束时增加 `status_code`、`elapsed_ms`、`error_type`。没有收到响应时状态码为 `null` |
| `http.download.completed` | 下载完成后的 `size_bytes`、`host` 和 `elapsed_ms`，不记录保存路径 |
| `task.started`、`task.completed`、`task.cancelled`、`task.timed_out`、`task.failed` | 后台协程的 `task_id`、`task_name`。开始记录 `queue_wait_ms`，结束记录取得并发额度后的 `elapsed_ms`。排队期间取消时耗时为 `null` |
| `task.offload.*`、`task.batch_item.*` | 单次同步卸载或批量单项。通过 `task_name`、`backend` 和批内的 `task_index` 定位。批量协程开始及正常结束使用 DEBUG |
| `scheduler.job.*` | 用 `job_id` 关联待注册、添加、暂停、恢复、修改和移除。修改只记录 `field_count`，不展开任务参数 |

入站请求的耗时覆盖下游 ASGI 调用，包含流式发送和返回前执行的后台工作。
`X-Process-Time` 在响应头发出时生成，两个值可能不同。正常返回完整响应记为 `completed`，
包括 404、路由和 Endpoint Guard 已完整返回的 HTTP 200 业务错误。未处理异常、响应中断记为 `failed`，
即使已经发出 200 响应头。取消单独记录并继续传播。判断业务成功需结合同一 Trace 的异常事件。

SSE 错误帧保留 `code`、`message`。仅当前单块等待期限触发时记录 `http.stream.timed_out`。
生成器主动抛出的 `TimeoutError` 记录为 `http.stream.failed`，两种超时均沿用错误码 `40800`。
其他异常沿用 `50001`，客户端收到固定提示，异常原文不会进入 SSE 帧。非 SSE 调用继续抛出原有异常类型。

出站请求的 `host` 取绝对 URL 的主机，相对地址取客户端配置的基础地址主机。
普通和流式请求均仅将无异常的 2xx 记为完成。未跟随的 3xx 记为失败，取消单列。
流式请求的耗时包含消费者持有响应的时间，消费阶段的异常也会产生失败事件。

任务名称优先使用函数名或绑定方法名，可调用实例使用类型名，避免展开对象内容。
批量同步调用中已记录的执行失败保留 `None` 占位，日志未初始化等前置错误会向调用方传播。
后台任务和批量单项仅在管理器自身期限触发时记录 `timed_out`，任务内部抛出的
`TimeoutError` 记为 `failed`。线程等待超时并不意味着工作线程已经终止。
批量整体超时使用 `task.batch.timed_out`，与单项超时分开统计。

### Uvicorn 日志接入

`make dev`、`make run`、`entrypoints/run_api.sh` 和 HTTP 示例启动命令使用
`--log-config entrypoints/uvicorn_logging.json --no-access-log`。默认 INFO 下，普通请求只产生一条
应用请求完成日志。需要排查尚未结束的请求时，将应用的 `[log].level` 设为 `"DEBUG"` 后重启。
此时可以看到请求开始日志，Uvicorn 访问日志仍然关闭。

该配置将 `uvicorn`、`uvicorn.error` 和 `sqlalchemy.pool`（WARNING 及以上）接入通用 `InterceptHandler`，
保留原始级别、异常和调用位置，原 logger 名称保存在 JSON 的 `record.extra.logger_name` 中。
Loguru 的格式、时区、stderr 与 `app.log` 输出仍由 `LoggerHandler` 集中管理。
转发日志先经过标准 logging 的源级别过滤，再受 Loguru sink 的 `level` 阈值限制（默认 `INFO`）。
`--log-level debug` / `trace` 不会降低 `[log].level` 阈值。应用直接写入 Loguru 的日志同样遵守该阈值。
应用接入层从 Uvicorn access 的请求目标去掉查询串。ASGI TRACE 的请求和事件字典仅保留类型、
方法、HTTP 版本、协议和状态码，避免记录查询串和应用状态。

Uvicorn 在加载 ASGI 应用前使用同步 JSON 控制台。应用独占进程级 Loguru 配置，
启动时清空已有输出，再按应用配置建立日志。安装输出失败时，API 终止启动并尝试重新建立同步 JSON 控制台，
供 Uvicorn 报告原始错误。此时公共日志代理未初始化，也不会恢复旧文件输出。
正常退出时，应用释放资源后刷出日志队列并恢复同步控制台。引导和退出日志不携带应用身份。

需要查看客户端端口或 HTTP 版本时，可向 `entrypoints/run_api.sh` 追加 `--access-log`。
直接运行 Uvicorn CLI 时，用 `--access-log` 替换 `--no-access-log`。JSON 配置保留了
`uvicorn.access` 的转发规则，单独使用 `--log-config` 就会启用访问日志。开启后同一请求会多一条
服务器访问记录。仅在存在请求上下文时注入 trace ID，进程启动和停止日志的 `record.extra.trace_id` 为 `-`。

## 本地开发

需要同时查看控制台和文件日志时，修改应用配置中已有的 `[log]` 表。

```toml
[log]
level = "INFO"
format = "text"
base_dir = "logs"
file_enabled = true
console_enabled = true
```

重启本地应用后，在对应应用根执行 `tail -F logs/app.log`。调试结束后可关闭文件输出。
长期运行时需配置轮转和磁盘告警。

要查看 SQL 调试日志，在本地 `configs/app.toml` 的 `[log]` 下设置 `sql_statements_enabled = true`。
每条记录按当前日志配置写入各启用的目标。已有配置需移除 `[db]` 下的 `echo` 字段。
发布预检要求 `sql_statements_enabled` 为 `false`。

## Docker Compose

从仓库根按[部署说明](../../README.md#docker-compose)启动。每个 API 容器使用一个 Uvicorn Worker，直接发布容器端口 8000。
核心 API 容器使用 `local` 驱动，`max-size=20m`、`max-file=5`、`compress=true`；
每容器按压缩前约 100 MB 估计，再为轮转、临时解压及元数据留出空间。
保留时长取决于输出速率。

在仓库根查看实际驱动和最近的日志。

```bash
docker compose ps -q | while read -r container_id; do
    docker inspect --format '{{json .HostConfig.LogConfig}}' "$container_id"
done
docker compose logs --tail 100 --since 10m api
docker compose logs --no-log-prefix --since 10m api | grep -F '<trace-id>'
```

容器日志文件由 Docker 管理，不直接读取或清理驱动的内部文件。修改驱动后需重建容器。
删除容器后不能依靠新容器查询旧记录，长期留存应先接入外部采集。参见
[Docker local 驱动](https://docs.docker.com/engine/logging/drivers/local/)。

需要长期保留时，在容器删除前将日志送至外部采集系统。用受控请求验证采集端可按应用、环境和
`trace_id` 查到完整记录，并明确保留期限、访问权限和采集失败时的处理方式。

旧版 Compose 使用的 logrotate sidecar 已退出。归档配置和脚本可从历史提交 `117597d` 查阅，
例如在仓库根执行 `git show 117597d:deploy/logrotate/agent-backend.conf`。不要混用旧编排参数与当前镜像。

## Linux logrotate

直接在 Linux 主机上运行且需要固定日志文件时，可使用宿主机的 logrotate。
先准备运行用户可写、访问受限的日志目录。以下为新实例示例，已有环境应沿用实际路径。

```toml
[log]
format = "json"
base_dir = "/var/log/fastapi-fullstack"
file_enabled = true
console_enabled = false
```

下面是与该目录对应的轮转规则。使用前确认同一文件只有一个轮转者，按写入速率与容量调整周期。

```text
/var/log/fastapi-fullstack/app.log {
    daily
    rotate 30
    missingok
    notifempty
    compress
    delaycompress
    copytruncate
}
```

先在隔离目录使用合成日志测试。核对轮转后的文件权限、应用能否继续追加、归档压缩和过期清理。
`copytruncate` 复制与截断之间存在丢失日志的窗口。对审计完整性有要求时，采用能确认交付的外部采集方案。
参见 [logrotate manual](https://man7.org/linux/man-pages/man8/logrotate.8.html)。
