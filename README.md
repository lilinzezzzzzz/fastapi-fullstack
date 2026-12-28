# fastapi-fullstack

FastAPI 后端脚手架、Python 基础库和应用示例。后端工程集中在 [backend/](backend/README.md)。
[frontend/](frontend/README.md) 目前只保留协作说明。

| 需要做什么 | 从这里开始 |
| --- | --- |
| 启动核心 API | [后端配置与启动](backend/README.md#快速开始) |
| 查找路由、业务实现或公共包 | [HTTP 路由](backend/app/routers/)、[业务服务](backend/app/services/)、[基础库](backend/libs/) |
| 运行 HTTP 示例 | [示例索引](backend/examples/README.md) |
| 了解数据库迁移与应用运行约束 | [数据库迁移指南](docs/development/database_migrations.md)、[技术文档](docs/README.md) |

旧版 Agent 执行器及恢复协议仅供历史参考，见[迁移说明](backend/README.md#版本迁移)。

## 开发入口

- 增加常规业务接口，按[核心业务开发步骤](backend/README.md#新增普通业务)接入路由、认证和数据访问。
- 需要独立的 SDK 或存储后端，按[可选组件接入步骤](backend/libs/README.md#新增可选组件)验证最小安装。
- 为应用增加检索能力，参阅[向量检索与 RAG 接入指南](docs/rag/vector_retrieval_guide.md)。
- 接口开发见 [HTTP 教程](backend/examples/api/README.md)。

## 本地开发

安装 uv 后，可在仓库根目录用 GNU Make 调用 [Makefile](Makefile) 中的开发命令。
直接执行 `make` 或 `make help` 查看全部命令。

```bash
make install     # 按锁文件同步全部 extras 和 dev 组
make test        # 全量非集成测试
make typecheck   # Pyright 检查后端和测试基础设施，排除 test_*.py
make check       # Ruff 规则、Ruff 格式、Pyright，遇错停止
```

Ruff 的规则检查和格式化覆盖测试用例。用 `make -k check` 一次查看三项结果。
`make lint-fix` 和 `make format` 会修改源码，需单独执行。
测试筛选和最小依赖环境见[后端测试与质量检查](backend/README.md#测试与质量检查)。

不用 Make 时，可从仓库根使用 `./scripts/backend` 转发 uv 命令，或进入 `backend/` 执行相同的 uv 命令。两者使用
`backend/pyproject.toml`、`backend/uv.lock` 和 `backend/.venv`。Python 模块从 `app`、`libs`、`examples` 导入。

```bash
./scripts/backend sync --locked --all-extras --group dev
```

核心应用从 `backend/configs/app.toml` 和 `backend/.secrets` 读取本地配置，详见[后端启动说明](backend/README.md#2-准备配置)。
仓库根的 `.env` 只用于 Compose 编排。离线回归无需创建运行文件。
旧版用户请先按[本地配置迁移](docs/development/fastapi_fullstack_migration.md#本地配置迁移)核对现有文件。

按[数据库初始化说明](backend/README.md#3-初始化全新-postgresql-数据库)核对目标和迁移状态后，
运行 `make dev`（热重载）或 `make run`（无热重载），默认监听 `127.0.0.1:8000`。
`make db-current` 和 `make db-check` 分别查看迁移版本和模型差异。
`make db-upgrade` 会对当前配置指向的数据库执行 `alembic upgrade head`，仅在确认是本地开发库后使用。
部署迁移仍使用 `./scripts/deploy`。

## 现有环境升级

新模板的核心身份和追踪服务名为 `fastapi-fullstack-backend`，数据库为 `fastapi_fullstack`。HTTP 示例继续用 `http`。
现有环境升级时显式保留原 `app.name`、`app.environment`、`otel.service_name`、数据库和 Compose 项目名。
会话与动态规则按 `app.name:app.environment` 隔离。若改身份，提前在新命名空间配置禁用规则，安排重新登录，
核对监控并保留回退窗口。不要复制令牌、清空 Redis 或同时启动两组指向同一资源的服务。

将编排参数 `AGENT_BACKEND_IMAGE` 改为 `BACKEND_IMAGE`。仅旧变量或新变量为空时展开失败。两者并存时
只读取新变量，必须与独立清单一致。新镜像需带 `io.fastapi-fullstack.application=core`，旧镜像无法通过新预检。
回切时配套使用原镜像、预检脚本、编排文件、配置和清单。

## Docker Compose

部署仅支持核心。需要本地 Docker Unix socket、Compose、Python 3.14 和已同步的后端环境。
从仓库根运行命令。部署脚本接受显式 `DOCKER_HOST` 或 `DOCKER_CONTEXT`，同时设置、空值、无效或非本地目标均拒绝。
两者都未设置时解析当前上下文。若指定 `DOCKER_CONFIG`，必须是现有绝对目录。每次执行只解析一次，后续命令共用该 Unix socket。
跨命令操作时，先核实目标，在同一个 shell 中取消 `DOCKER_CONTEXT` 并导出已核实的 `DOCKER_HOST=unix:///绝对路径`，
保持到清理结束。不要在编排文件中指定 Docker 连接参数。

先准备已确认的本地镜像、独立 PostgreSQL 空库和 Redis。容器通过自身网络访问依赖，
不能将容器内的回环地址当成宿主机。

仅在需要 Compose 且根目录没有 `.env` 时，才运行 `cp -n .env.compose.example .env`。
已有文件时，`cp -n` 不会补齐参数。先按[本地配置迁移](docs/development/fastapi_fullstack_migration.md#本地配置迁移)
核对旧字段，再对照模板设置 `COMPOSE_PROJECT_NAME`、`BACKEND_IMAGE`、`BACKEND_CONFIG_DIR` 和端口等参数。
也可通过 `--env-file` 指定独立编排文件。部署前先核验目标和发布清单。

- `BACKEND_CONFIG_DIR` 是唯一配置根，示例值 `./backend` 相对仓库根解析。也可给出外部绝对路径。
  目录中只使用 `configs/app.toml` 和 `.secrets`，两者分别只读挂载至容器应用根 /app。
  普通文件不可越界或共用 inode。凭据仅允许所有者读写及可选的组读，容器用户 `10001:10001` 必须可读。
  使用受控交付的不可变目录，文件发生变化必须重新预检。部署关闭 `debug` 和 `log.sql_statements_enabled`，仅用 JSON 控制台日志。
- `BACKEND_IMAGE` 指定已构建镜像，使用受控的不可变版本。构建命令示例为
  `docker build -t fastapi-fullstack-backend:release-1 backend`。每容器一个 Uvicorn Worker，默认直接绑定 `127.0.0.1:8000`。
  `API_HOST`、`API_PORT` 只控制宿主机绑定。外部开放时另行提供访问控制和 TLS。
- 由发布负责人通过独立渠道交付以下 TOML 清单。根目录、身份、镜像、项目、资源目标和两个 SHA-256 摘要必须
  与批准的发布记录一致。不可从待检查目录现场生成预期值。清单留在仓库外并限制访问，以下占位符不能用于部署。

```toml
application = "core"
root = "/srv/releases/release-1"
project = "fastapi-fullstack"
image = "fastapi-fullstack-backend:release-1"
name = "fastapi-fullstack-backend"
host = "127.0.0.1"
port = 8000
environment = "preview-42"
database = ["db", 5432, "fastapi_fullstack", "backend"]
# 有读库时还需 replica = ["reader", 5432, "fastapi_fullstack", "backend"]
redis = ["cache", 6379, 0]
config_sha256 = "<approved-config-sha256>"
secrets_sha256 = "<approved-secrets-sha256>"
```

`application` 选择已发布产物，`name` 与 `environment` 核对应用身份。旧核心清单可省略 `application`。
`host`、`port` 省略时要求默认绑定。自定义时必须与编排文件一致，包含从模板复制后显式保留的 8000。
预检核对 Compose 展开结果、镜像应用标签、入口及运行用户，隔离同名 shell 覆盖，用无网络的只读容器检查实际文件权限和摘要。
探针使用目标镜像的 Python 和实际应用入口装配路由，文档路径冲突会使预检失败。探针不运行 lifespan，不验证依赖就绪。
`migrate` 和 `up` 各自重新预检。预检失败不执行业务操作。仅在确认目标库、发布版本、迁移和部署授权后执行后两行。

```bash
./scripts/deploy check --release /trusted/release.toml
./scripts/deploy migrate --release /trusted/release.toml
./scripts/deploy up --release /trusted/release.toml
```

所有命令可用 `--env-file` 选择编排文件，相对路径均以仓库根为准。部署前检查现有端口占用。
访问 `GET /health/live` 判断进程存活，`GET /health/ready` 确认主库版本及数据库、Redis 可用。
未就绪时返回 503，连接失败或超时也视为未就绪。健康检查不负责流量切换。
正常停机时先停 API，再撤除依赖。Uvicorn 停止接入，等待 30 秒后取消仍未结束的请求。
Compose 退出宽限为 45 秒。核心使用 `compose.yaml`，容器应用根为 `/app`，默认端口为 8000。
部署脚本可显式指定 `--app core`。

### 示例变更

本仓只保留 HTTP 开发示例。原 `backend/examples/apps/` 的助手、任务和身份应用及其迁移入口、
Worker、Beat 与 `backend/examples/llm/` 的工具调用和 MCP 脚本均已退出。
`--app ai`、`--app http` 不再接受，示例镜像和 Compose 覆盖文件已移除。
旧数据库、队列和凭据不会自动转换。外部消费者未知，继续使用旧应用前请核对原版本和独立资源。
旧应用的协议边界见[迁移指南](docs/development/fastapi_fullstack_migration.md#示例与旧协议)，
可独立使用的组件见[公共库说明](backend/libs/README.md)。

### 双实例直连验证

为 A、B 准备独立项目名、不同宿主机端口、对应的编排文件和受信清单。使用相同应用身份与同一组可达的
隔离业务资源，只迁移一次，分别执行预检和 `up`。例如 A、B 分别用 `core-a`、`core-b` 和 8000、8001，
不要让 HTTP 示例同时占用 8001。同机固定端口不使用 `--scale api=2`，客户端直接选择端口。
在 A 注册、B 查询当前用户并登出，A 再次查询应返回 40001。停止 A 后确认 B 仍就绪。
每个 API 进程的主库连接上限为 10 + 20，启用读库时另有 20 + 30。
业务 Redis 连接池上限由 `redis.max_connections` 控制，默认每进程 20。
双实例对应主库 60、读库 100、Redis 40。滚动期间按新旧实例同时在场的峰值计，再为迁移、其他客户端和运维预留余量。
核心部署只启动 API，不启动 Celery Worker 或 Beat。CPU 和内存需另行核算，这些理论上限不代表生产可承载副本数。
Docker `local` 按容器轮转日志。删除重建前完成必要的外部采集，详见[日志说明](docs/logging/log_rotation.md)。
