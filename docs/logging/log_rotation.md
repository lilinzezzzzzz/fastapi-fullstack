# 日志输出与轮转部署方案

应用代码路径相对 `backend/`。本地开发可同时输出到终端和文件，根 Compose 的 API 容器使用 Docker `local`。
本文保留旧版文件轮转方案作为历史参考。

## 应用责任边界

Logger 只负责：

- 将日志输出到 stderr。
- 根据配置向固定的 `app.log` 追加日志。
- 输出 text 或 JSON Lines 格式，并补充 trace ID。

Logger 不负责：

- 重命名或切割日志文件。
- 压缩、保留或清理历史日志。
- 向集中日志后端上传日志。

这个边界避免多个应用实例同时轮转同一文件。需要注意，多进程直接追加
同一文件仍不提供严格的全局顺序保证；对顺序、完整性或审计有严格要求时，应使用单一日志采集器。

## 应用配置

| 配置 | 默认值 | 说明 |
| --- | --- | --- |
| `log.format` | `json` | `text` 或 `json` |
| `log.base_dir` | 未配置 | 文件输出目录；开启文件输出时必须显式配置 |
| `log.write_to_file` | `false` | 是否写入固定日志文件 |
| `log.write_to_console` | `true` | 是否输出到 stderr |

日志格式、目录和输出
目标统一写入所属应用的 `configs/app.toml`。相对 `log.base_dir` 基于应用根解析。
`app.name` 和 `app.environment` 在正式日志中对应 `record.extra.app` 和 `record.extra.environment`。

> 开启 `log.write_to_file=true` 后，应用不会自动限制文件大小。长期运行环境必须配套外部轮转，
> 否则 `app.log` 会持续增长。

### 输出目标的选择原则

`log.write_to_file` 和 `log.write_to_console` 描述部署所需的输出目标。本项目选择在
`configs/app.toml` 中显式维护它们，不通过 Compose `environment` 覆盖。各环境按下表选择输出目标。

| 环境配置及对应部署 | `log.write_to_file` | `log.write_to_console` | `log.base_dir` | 日志轮转或采集责任 |
| --- | --- | --- | --- | --- |
| `local`：本地开发 | `true` | `true` | `logs`，解析为项目根下的 `logs/` | 开发者按需清理；不适合长期运行 |
| `dev` / `test`：开发、测试或临时进程 | `false` | `true` | 不配置 | CI / 终端收集标准错误流 |
| `prod` 的 Compose 部署 | `false` | `true` | 不配置 | Docker local |

至少启用一个输出目标。Compose 选择只写控制台的配置，生产 API 使用 JSON。
本地双写只用于调试。长期启用文件输出时需提供可写目录及外部轮转。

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

本地开发默认同时输出到控制台和文件，便于实时调试和回看完整日志。
在 `configs/app.toml` 中配置：

```toml
[log]
format = "text"
base_dir = "logs"
write_to_file = true
write_to_console = true
```

在后端工程根目录启动应用时，日志文件为：

```text
logs/app.log
```

可以在另一个终端持续查看：

```bash
tail -F logs/app.log
```

只需要控制台日志时，可在 `configs/app.toml` 中关闭文件输出：

```toml
[log]
write_to_file = false
write_to_console = true
```

本地开发不配置定时轮转。如果日志过大，先停止应用，再按需清空固定文件：

```bash
truncate -s 0 logs/app.log
```

长时间运行或需要保留历史日志时，应切换到后文的 Docker 或 Linux 部署方案。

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

## Docker Compose logrotate sidecar（参考方案）

本节保留原部署方案，适用于需要持续在宿主机固定目录保存 `.log/.gz` 文件的环境。
当前部署见上文 [Docker Compose](#docker-compose)。

原 `deploy/logrotate/` 和 `scripts/verify_logrotate_sidecar.sh` 已从当前工作区移除，当前 `compose.yaml`、
`.env.compose.example` 和 `configs/app.prod.toml` 均已更新。下文的参数、文件路径和命令均属于
历史版本 `117597dad235c48f8b587ec406860082ee5339b4`，不能直接配合当前工作区执行。

### 历史资产与使用边界

以下路径均相对于上述历史提交，而非当前工作区：

| 历史资产 | 用途 |
| --- | --- |
| `compose.yaml`、`.env.compose.example` | API 与 sidecar 编排、部署参数 |
| `configs/.env.prod` | 历史版本的 JSON 文件输出配置（当时仍使用 dotenv） |
| `deploy/logrotate/Dockerfile` | 固定版本的 logrotate 镜像 |
| `deploy/logrotate/agent-backend.conf`、`deploy/logrotate/crontab` | 轮转策略与调度 |
| `scripts/verify_logrotate_sidecar.sh` | 当时的隔离验收脚本 |

可以在仓库根目录只读查看历史内容，不会恢复或覆盖当前文件：

```bash
git show 117597dad235c48f8b587ec406860082ee5339b4:compose.yaml
git show 117597dad235c48f8b587ec406860082ee5339b4:deploy/logrotate/agent-backend.conf
git show 117597dad235c48f8b587ec406860082ee5339b4:scripts/verify_logrotate_sidecar.sh
```

若要重新采用本方案，应准备完整匹配的历史部署资产或另行适配当前版本，并在隔离 Linux 环境重新验收；
不能只恢复 sidecar service 而继续使用 console-only 的生产配置。本节不表示历史镜像、依赖和脚本已针对
当前版本重新验证。已完成计划中的结果仅属于当时版本。

### 架构与适用范围

API 与 sidecar 共享同一个宿主机 bind source，但使用各自职责对应的容器路径：API 只追加
`/app/logs/app.log`，sidecar 从 `/var/log/agent-backend/app.log` 轮转同一个文件。sidecar 不挂载应用配置、
密钥或 Docker socket，不使用网络，根文件系统只读；轮转 state 单独保存在 `logrotate-state` named volume。

该方案只适合接受 `copytruncate` 丢失窗口的普通业务日志。多进程不负责轮转，但仍共享写入文件；
单 worker 也不能消除复制与截断之间的丢失窗口。严格审计完整性需单独设计可靠存储，不能仅凭采用
日志采集器宣称零丢失。多主机和 Kubernetes 通常由平台统一采集与存储。

### Compose 参数和应用配置

以下初始化命令仅用于已经准备好完整历史资产的新部署；已有 `.env` 应手动合并：

```bash
cp .env.compose.example .env
```

该历史提交的 Compose 固定使用 `--workers 1`，这属于当时的进程约定，并非 sidecar 方案本身要求单 worker。
历史 Compose 固定发布宿主机端口。当前版本的端口配置见[部署说明](../../README.md#docker-compose)。

`.env` 保存唯一的 `APP_ENV` 和 Compose 部署参数：镜像名、宿主机日志目录、端口、资源限制及
Docker 内部日志上限。真实密码、token 和 API key 仍只放在 `.secrets`。关键参数如下：

| 参数 | 作用 |
| --- | --- |
| `APP_ENV` | 唯一应用环境标识；可选值为 `local`、`dev`、`test`、`prod` |
| `AGENT_BACKEND_LOG_DIR` | API 与 sidecar 共享的宿主机绝对目录 |
| `AGENT_BACKEND_IMAGE` / `LOGROTATE_IMAGE` | API 和 sidecar 镜像名 |
| `LOGROTATE_ALPINE_REPOSITORY` | sidecar 构建使用的 Alpine repository 根地址；默认使用官方源 |
| `APP_SECRETS_FILE` | 不含 `APP_ENV` 的应用密钥文件，只读挂载到 API 容器 |
| `DOCKER_LOG_MAX_SIZE` / `DOCKER_LOG_MAX_FILE` | API access/error log 与 sidecar stderr 的 Docker `local` driver 上限 |

Compose 根据同一个 `APP_ENV` 挂载 `configs/app.${APP_ENV}.toml`，并只把该环境选择器注入 API 进程。
历史版本的 `configs/.env.prod` 使用以下 Sidecar 拓扑配置；当前版本已改为 console-only：

```env
LOG_BASE_DIR=logs
LOG_WRITE_TO_FILE=true
LOG_WRITE_TO_CONSOLE=false
```

`logs` 基于容器项目根目录 `/app` 解析为 `/app/logs`。Compose 将宿主机 `AGENT_BACKEND_LOG_DIR` 挂载到该
路径；Sidecar 把同一个宿主机目录挂载到 `/var/log/agent-backend`。两个容器目标路径不同，但底层文件相同。

如果目标网络访问 Alpine 官方 CDN 不稳定，可在 `.env` 中覆盖 repository，例如阿里云主机使用：

```dotenv
LOGROTATE_ALPINE_REPOSITORY=https://mirrors.aliyun.com/alpine/v3.22
```

该变量只影响镜像构建，不进入运行中容器；logrotate 版本仍固定为 `3.21.0-r1`。

### 目录权限和启动

先构建 API 镜像，再根据镜像内 `app` 用户的数字 UID/GID 初始化宿主机目录。以下命令使用模板的默认镜像名和
日志路径；修改 `.env` 后应同步替换：

```bash
docker compose build api logrotate
API_UID=$(docker run --rm --entrypoint id agent-backend:prod -u)
API_GID=$(docker run --rm --entrypoint id agent-backend:prod -g)
sudo chown "$API_UID:$API_GID" .secrets
sudo chmod 0400 .secrets
sudo install -d -m 0750 -o "$API_UID" -g "$API_GID" /var/log/agent-backend
docker compose config
docker compose up -d logrotate
docker compose up -d api
```

API 以镜像内的非 root `app` 用户运行，因此宿主机密钥文件必须由对应数字 UID/GID 持有并保持仅所有者可读；只设置
root `0600` 会导致容器启动时报 `PermissionError`。更换 API 镜像后如果运行用户 UID/GID 发生变化，需要先重新设置
密钥文件和日志目录的权限。

Compose 的 bind mount 设置了 `create_host_path: false`，目录或配置文件缺失时应直接失败，避免 Docker 静默创建
root 所有的目录。先启动 sidecar 可以提前暴露配置、state volume 和权限错误；`missingok` 允许此时 `app.log`
尚不存在。

### 轮转策略和文件名

历史策略位于上述提交的 `deploy/logrotate/agent-backend.conf`，内容为：

```text
daily
maxsize 50M
rotate 30
missingok
notifempty
dateext
dateformat .%Y-%m-%d_%H-%M-%S
extension .log
compress
delaycompress
copytruncate
```

sidecar 每 5 分钟检查一次。`maxsize 50M` 只在检查时生效，活动文件可能在两次检查之间超过阈值；阈值和检查周期
必须根据峰值日志速率与磁盘预算校准。活动文件及归档命名如下：

```text
app.log
app.2026-07-26_14-30-00.log
app.2026-07-25_14-30-00.log.gz
```

`delaycompress` 让最新归档保持未压缩，下一次轮转后才压缩。`rotate 30` 表示最多保留 30 个轮转文件，不等同于
严格保留 30 个自然日。

### 验证与故障排查

调试解析不会执行轮转：

```bash
docker compose exec logrotate \
  logrotate --debug --state /var/lib/logrotate/status /etc/logrotate.d/agent-backend
```

只在测试环境或受控维护窗口强制轮转：

```bash
docker compose exec logrotate \
  logrotate --force --state /var/lib/logrotate/status /etc/logrotate.d/agent-backend
ls -lh /var/log/agent-backend
```

检查状态和错误：

```bash
docker compose ps logrotate
docker compose logs --tail=200 logrotate
docker compose exec logrotate test -s /var/lib/logrotate/status
```

sidecar 停止不会联动终止 API，但 `app.log` 会持续增长。此时应提高磁盘告警等级并恢复原 sidecar；不要临时启动
第二个周期调度 sidecar，以免轮转竞争。`docker compose down` 默认保留 state volume 和宿主机日志，不要在普通回滚中
使用 `--volumes` 或删除归档。

仅在准备好完整历史部署资产的隔离 Linux 环境中，使用该历史版本的脚本验收；当前工作区没有此脚本：

```bash
./scripts/verify_logrotate_sidecar.sh /tmp/agent-backend-logrotate-acceptance
```

脚本要求显式隔离目录，覆盖单 worker 数量检查、并发请求持续写入、JSON Lines、inode、`delaycompress`、`rotate 30`、state 持久化、
API 重建和 sidecar 故障隔离。隔离目录必须位于仓库之外，防止测试 secrets 或日志进入 API 镜像 build context。
脚本结束时清理测试容器、state volume 和唯一测试镜像，但保留隔离日志供复核。macOS Docker Desktop 只能用于功能
冒烟，不能替代 Linux bind mount、权限和 inode 验收。

### 旧版部署的历史记录

2026-10-15 验证记录：在授权 Linux 开发服务器上，Docker Engine 26.1.3、Compose v2.27.0，
当时的主机日志验收脚本退出码为 0。该脚本已移除，这份记录不用于证明当前 Compose 的行为。
两次发布各 3 个 worker、各 20 个并发请求的业务 JSON 均从持久化 journal 读出；容器 ID 改变、
固定标签保持不变，两个容器删除后导出仍包含两次发布的 marker。根配置模板的 Compose 校验也通过。
服务器已有持久化 journal，本次未安装示例 drop-in、未重启宿主机、未修改其他服务。
本地 `uv run --no-sync pytest tests/config/test_config.py -q -p no:cacheprovider`：36 项通过，
存在依赖库弃用警告。shell 语法、YAML 契约和 Markdown 链接检查通过。
以上结果不覆盖前述重启、高负载、长消息、长期保留或业务依赖健康。

## Linux logrotate

本节只适用于仍需固定文件的 Linux 直接部署或既有环境，不是根 Compose 的当前方案。
同一日志文件只能有一个轮转者；启用前需显式改为文件输出。

### 应用配置

在所选 `configs/app.toml` 中配置：

```toml
[log]
base_dir = "/var/log/agent-backend"
write_to_file = true
write_to_console = false
```

目标文件为：

```text
/var/log/agent-backend/app.log
```

### Docker Compose bind mount

本节只讨论自备的文件输出部署。当前根 Compose 使用只读的两份配置和控制台输出，
详见[部署预检说明](../../README.md#docker-compose)。若另行部署文件日志，需要自行准备可写日志目录。

在启动容器前创建目录。`<uid>` 和 `<gid>` 必须替换为容器内应用用户的数字 UID/GID：

```bash
sudo install -d -m 0750 -o <uid> -g <gid> /var/log/agent-backend
```

### logrotate 配置

在 Linux 宿主机创建 `/etc/logrotate.d/agent-backend`：

```text
/var/log/agent-backend/app.log {
    daily
    rotate 30
    missingok
    notifempty

    dateext
    dateformat .%Y-%m-%d_%H-%M-%S
    extension .log

    compress
    delaycompress
    copytruncate
}
```

活动文件始终保持为 `app.log`，轮转文件名使用轮转发生时间，例如：

```text
app.log
app.2026-07-24_03-20-00.log
app.2026-07-23_03-20-00.log.gz
```

`copytruncate` 会复制当前文件，然后在原 inode 上清空内容，使仍持有原文件句柄的 Uvicorn 进程可以
继续写入。复制和清空之间存在很小的窗口，该窗口内的日志理论上可能丢失。严格无丢失场景应改用单一日志
采集器，不依赖 `copytruncate`。参考 [logrotate manual](https://man7.org/linux/man-pages/man8/logrotate.8.html)。

`rotate 30` 表示保留 30 个轮转文件，不等同于严格保留 30 个自然日。如果增加 `maxsize`，阈值只会在 `logrotate`
被调度时检查，因此还需要根据日志增长速度调整 systemd timer 的执行频率。

### Linux 验证

以调试模式检查配置，不执行轮转：

```bash
sudo logrotate -d /etc/logrotate.d/agent-backend
```

在测试环境强制轮转：

```bash
sudo logrotate -f /etc/logrotate.d/agent-backend
ls -lh /var/log/agent-backend
tail -F /var/log/agent-backend/app.log
```

检查 systemd 调度：

```bash
systemctl status logrotate.timer
journalctl -u logrotate.service
```

仓库内只能验证应用不会执行轮转；`logrotate`、systemd、bind mount 权限和多进程运行时行为必须在
Linux 测试环境完成最终验证。
