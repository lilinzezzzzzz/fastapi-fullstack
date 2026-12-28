# 日志输出与轮转部署方案

> **适用状态**　当前实现。适用于核心 API 容器的日志输出与轮转。

核心应用使用 Loguru。默认模板向控制台写 JSON 日志，Compose 使用 Docker `local` 驱动轮转。
本地调试或直接部署到 Linux 时可显式开启文件输出。应用向固定的 `app.log` 追加内容，轮转与长期采集由部署方负责。

## 应用配置

在各自应用的 `configs/app.toml` 中调整 `[log]` 表。环境名不自动选择输出方式。

| 字段 | 模板值 | 含义 |
| --- | --- | --- |
| `format` | `"json"` | 可选 `"text"` 供本地阅读 |
| `console_enabled` | `true` | 输出到 stderr |
| `file_enabled` | `false` | 向固定文件追加，应用不限制文件大小 |
| `base_dir` | 未设置 | 开启文件输出时必填。相对路径基于所属应用根解析 |
| `sql_statements_enabled` | `false` | 启用后，API 将 `sqlalchemy.engine` 的 INFO 日志转发到当前 Loguru 输出目标 |

至少启用一个输出目标。核心使用 `backend/`，HTTP 示例使用 `backend/examples/api/`。
例如 `base_dir = "logs"` 分别对应 `backend/logs/` 和 `backend/examples/api/logs/`。
Compose 发布预检要求仅启用 JSON 控制台输出。日志中的 `record.extra.app` 和 `record.extra.environment`
来自应用身份。采集时避免写入令牌、凭据或未经脱敏的业务内容。

## 日志格式

text 格式用于本地阅读，字段顺序为：

```text
time | level | location | trace_id | message
```

业务上下文统一通过 `logger.bind(task_id="task-123", elapsed_ms=23)` 等方式绑定。
TEXT 模式只展示上述字段及异常栈；需要在文本中显示的业务标识应写入消息模板，不自动追加 `extra` 数据。

JSON 模式使用 Loguru 的 `serialize=True`，每条日志是一个独立 JSON 对象，实际落盘只占一行。
顶层为 `text` 和 `record`；`text` 保留消息和格式化的异常栈，结构化字段由 Loguru 原生序列化。
下面为便于阅读而格式化展示的部分字段：

```json
{
  "text": "request completed\n",
  "record": {
    "message": "request completed",
    "level": {"icon": "ℹ️", "name": "INFO", "no": 20},
    "name": "app.middlewares.recorder",
    "function": "__call__",
    "line": 194,
    "extra": {
      "trace_id": "019f9223fc8a72fca871cca296801911"
    },
    "exception": null
  }
}
```

- `record.time.repr` 使用目标时区，`record.time.timestamp` 是同一时刻的 Unix 时间戳。
- `record.extra.trace_id` 用于关联 Trace；没有请求上下文时为 `-`。普通日志不自动注入 `span_id`。
- 调用方绑定的上下文保存在 `record.extra`，字典、数组等结构由 Loguru 原生序列化；
  例如 `logger.bind(task_id="task-123", details={"elapsed_ms": 23}).info("task completed")`。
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

### Uvicorn 日志接入

`entrypoints/run_api.sh` 默认传入 `--log-config entrypoints/uvicorn_logging.json`。
从后端工程根目录直接使用 Uvicorn CLI 时也应传入该参数，才能统一启动早期和 reload / 多 Worker
父进程的日志。省略该参数时，Uvicorn 继续使用自身的默认日志配置。

该配置将 `uvicorn`、`uvicorn.error`、`uvicorn.access` 和 `sqlalchemy.pool`（WARNING 及以上）接入通用 `InterceptHandler`，
保留原始级别、异常和调用位置，原 logger 名称保存在 JSON 的 `record.extra.logger_name` 中。
Loguru 的格式、时区、stderr 与 `app.log` 输出仍由 `LoggerHandler` 集中管理。
转发日志先经过标准 logging 的源级别过滤，再受 Loguru sink 的 `level` 阈值限制（默认 `INFO`）。
`--log-level debug` / `trace` 不会降低 sink 阈值，因此较低级别的日志仍会被丢弃；应用直接写入
Loguru 的日志同样遵守 sink 阈值。

Uvicorn 在加载 ASGI 应用之前建立独立同步 JSON 控制台。应用启动后使用其显式配置，
资源清理完毕后刷出队列并恢复同步控制台。启动、退出和错误路径不会回读默认配置。
引导阶段没有业务 Trace ID，只有正式日志带应用与环境身份。

access log 默认保留，`--no-access-log` 仍可关闭它。现有请求中间件日志包含 trace ID 和耗时，
Uvicorn access log 补充响应状态码，两者会对同一请求分别记录。仅在存在请求上下文时注入
trace ID；进程启动和停止日志的 `record.extra.trace_id` 为 `-`。

## 本地开发

需要同时查看控制台和文件日志时，修改应用配置中已有的 `[log]` 表。

```toml
[log]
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
