# OpenTelemetry 项目接入与验证

> **适用状态**　当前实现。区分本仓的追踪导出能力和部署方负责的存储与查询。

本仓负责请求关联、Span 生成和 OTLP/HTTP 导出。Collector、持久化存储和查询服务由部署方提供。
有关传播、采样和交付语义，参阅[上下文传播与 OTLP 原理](opentelemetry_context_and_otlp.md)。

## 1. 当前状态

| 能力 | 当前状态 | 代码或配置依据 |
| --- | --- | --- |
| Trace 生成 | 已实现 | `libs.tracing` 提供进程级 runtime 和 `span_context` |
| FastAPI 请求与框架 Span | 已实现 | FastAPI 原生 telemetry 创建 `SERVER` Span，以及依赖解析、endpoint、序列化和 `BackgroundTasks` Span |
| 业务与校验错误响应 | 已实现 | FastAPI exception handler 返回现有错误信封；请求 Span 仍显式标记错误，校验失败日志使用框架原生采集 |
| 业务 Span | 已实现 | 业务代码使用 `async with span_context(...)` 手动埋点 |
| OTLP Trace 上报 | 已实现 | `BatchSpanProcessor + OTLPSpanExporter` 使用 OTLP/HTTP 上报 |
| 请求 ID 与日志关联 | 已实现 | recorder 将当前 Trace ID 写入 request context 和日志，响应返回 `traceparent`，关闭 tracing 后仍可使用 |
| W3C 入口上下文 | 已实现 | 使用标准 Propagator 提取 `traceparent` / `tracestate`；开启采集时 FastAPI 保留远端父 Span 和采样决定 |
| 下游自动传播 | 未实现 | HTTP client 和 Celery message 尚未接入自动上下文注入、提取 |
| Metric / Log 的 OTel pipeline | 项目尚未配置 | 采集开关已配置化，可复用外部组件提供的 MeterProvider / LoggerProvider；当前仅由项目创建 Trace Exporter |
| Collector 部署与 pipeline | 仓库内未实现 | 仓库没有 Collector receiver、processor、exporter 配置 |
| 可观测性数据持久化 | 仓库内未实现 | 没有存储 schema、写入配置、迁移或保留策略 |
| 真实 Trace 查询 | 未实现 | 仓库不提供 Trace 查询 API 或可观测性后端查询 client |

## 2. 当前项目如何接入 OpenTelemetry

### 2.1 应用侧链路

开启追踪并采样时，主要数据流如下。

```mermaid
flowchart LR
    Client[浏览器或调用方] -->|traceparent 可选| Native[FastAPI 原生 telemetry]
    Native --> RootSpan[HTTP SERVER Span]
    RootSpan --> Middleware[recorder 关联 ID / 日志 / 异常信封]
    Middleware --> Framework[依赖解析 / endpoint / 序列化 / BackgroundTasks]
    Framework --> BusinessSpan[span_context 业务 Span]
    BusinessSpan --> Processor[BatchSpanProcessor]
    Processor --> Exporter[OTLPSpanExporter]
    Exporter -->|OTLP/HTTP| Receiver[外部 OTLP Receiver]
    Receiver -.仓库外待建设.-> Storage[持久化后端]
    Storage -.仓库外待建设.-> Query[查询 API / UI]
```

应用只依赖 OTLP Receiver 地址，不应直接依赖 Collector 或某种存储产品的内部协议。
这样可以在不修改业务埋点的前提下更换 Collector、Trace 后端或存储实现。
调用方不需要安装 OpenTelemetry SDK；追踪头均为可选，服务端可以为未接入遥测的调用方创建新的关联 ID。

### 2.2 配置所有权

OpenTelemetry 配置由 [`app/config.py`](../../backend/app/config.py) 声明，实际环境值维护在
`configs/app.toml`：

| 配置项 | 作用 |
| --- | --- |
| `otel.tracing_enabled` | 控制 FastAPI 原生和业务 Span 的创建、上报；不关闭请求 ID、日志关联和响应头 |
| `otel.operation_spans_enabled` | 独立控制 FastAPI 的依赖解析、endpoint、序列化和 BackgroundTasks Span；仅在 tracing 开启时生效，不影响手动业务埋点 |
| `otel.metrics_enabled` | 控制 FastAPI HTTP 请求指标采集，需要已配置的 MeterProvider |
| `otel.logs_enabled` | 控制 FastAPI 校验失败和 recorder 捕获的未处理异常的 OTel 日志，需要已配置的 LoggerProvider；Loguru 仍由原有日志开关控制 |
| `otel.auto_configure` | 控制 FastAPI 从进程环境自动增加 exporter；当前 Settings 自管模式只允许 `false`，开启会在配置校验时报错 |
| `otel.service_name` | 写入 OTel Resource 的 `service.name` |
| `otel.exporter_otlp_traces_endpoint` | OTLP/HTTP Trace 接收地址，应包含与接收端匹配的 `/v1/traces` 路径 |
| `otel.exporter_otlp_timeout_seconds` | 单次 Exporter 请求超时 |

当前配置校验要求：`otel.tracing_enabled=true` 时必须提供 Trace endpoint。
endpoint 可以指向 Collector，也可以指向原生支持 OTLP/HTTP 的可观测性后端。
认证凭证、Token 或 TLS 私钥不得写入普通环境模板或文档示例。

配置示例取自[核心模板](../../backend/configs/app.example.toml)。修改应用已有的 `[otel]` 表，
保留实际服务名。启用导出前先核对目标地址、权限和数据脱敏要求。

```toml
[otel]
tracing_enabled = false
operation_spans_enabled = true
metrics_enabled = false
logs_enabled = false
auto_configure = false
service_name = "fastapi-fullstack-backend"
exporter_otlp_timeout_seconds = 10
```

### 2.3 进程生命周期

[应用生命周期](../../backend/app/main.py)调用 `init_tracing()` 和 `shutdown_tracing()`。
开启追踪时，[运行时](../../backend/libs/tracing/otel.py)创建进程级 `TracerProvider`，
使用 `ParentBased(ALWAYS_ON)` 采样、`BatchSpanProcessor` 批处理，并通过 `OTLPSpanExporter` 导出。
顺序重启时，框架 tracer 会解析新生命周期的 Provider。关闭时尽力刷出队列，强制终止仍可能丢失数据。

保持 `auto_configure = false`，由应用统一管理导出器，避免重复安装。程序不需要另行调用
`FastAPIInstrumentor`。Metrics 和 OTel Logs 依赖外部组件提供的全局 Provider，其创建方负责导出和关闭。
普通日志使用 [Loguru](../logging/log_rotation.md)。

### 2.4 Trace ID 与上下文传播

请求关联与遥测采集是两个独立能力。项目统一使用 [W3C Trace Context](https://www.w3.org/TR/trace-context/)
的 `traceparent`，不再读取或返回 `X-Trace-ID`。
已有调用方需要同步切换；只关心关联查询的调用方可以从合法 `traceparent` 提取其中的 `trace-id`。

| 调用方输入 | 开启 tracing | 关闭 tracing |
| --- | --- | --- |
| 合法 `traceparent` | 延续远端 Trace ID，以远端 Span 为父节点创建请求 Span，保留采样决定和 `tracestate` | 提取并保留传播上下文，用同一 Trace ID 关联日志；保留上游 parent-id 和采样标志 |
| 无追踪头或输入非法 | 由 FastAPI / SDK 创建新请求 Span 和 Trace ID | 创建随机、非零的 Trace ID 和 parent-id，采样标志为 `00` |

`traceparent` 的 version、trace-id、parent-id 和 trace-flags 均由标准 Propagator 解析、校验。
无效父上下文不会用于日志关联；丢弃无效 `traceparent` 时也丢弃关联的 `tracestate`。
W3C Trace ID 不要求是 UUIDv7，有效的 32 位 hex ID 均可使用。
采样标志按位解释，保留其他合法标志；不能把完整 trace-flags 硬编码为 `01` 或 `00`。

开启 tracing 时，FastAPI 在用户 middleware 之前创建请求 Span，recorder 使用该 Span 的实际上下文。
远端决定不采样时，Trace ID 仍可用于日志关联。关闭 tracing 时，recorder 使用 `NonRecordingSpan`
保存传播上下文，不初始化 Provider/exporter，也不记录或导出 Span 数据。
上下文只在当前请求期间 attach，结束、异常或取消时 detach，避免继承无关调用方的活跃 Span 或污染后续请求。
仅启用 Metrics/Logs 时，中间件保留 FastAPI 的请求元数据，独立提取传播身份，使校验日志仍可关联同一 Trace ID。

响应头返回当前请求的 `traceparent`，这是本项目为客户端关联查询提供的约定；W3C Trace Context 的主要
标准用途是请求和下游调用的上下文传播。CORS 显式暴露该响应头，浏览器可以读取并解析 Trace ID。
开启 tracing 时，响应中的 parent-id 对应实际请求 Span；关闭 tracing 且有合法上游头时，返回透传的父上下文。

未接入遥测的项目可以省略追踪头，也可以只实现标准头的生成、提取和透传，无需部署 Collector 或上报数据。
若调用方主动生成头，需要同时生成合法 Trace ID、parent-id 和采样标志；采样策略不能只看调用方是否安装 SDK。
HTTP client、Celery message 或其他下游载体的自动注入、提取仍需另行实现；当前业务代码可以从已 attach 的
上下文显式注入标准头，入口支持不代表整个跨服务工作流已经打通。
Trace ID 只能用于关联查询，不能用于认证、授权或幂等判断。

### 2.5 业务埋点与日志关联

业务代码在异步函数中使用 [span_context](../../backend/libs/tracing/span.py)。下面演示为检索结果添加数量属性，不记录查询或文档内容。

```python
from libs.tracing import span_context


async def unique_result_ids(ids: list[int]) -> list[int]:
    async with span_context("search.deduplicate") as span:
        result = list(dict.fromkeys(ids))
        span.set_attribute("search.result_count", len(result))
        return result
```

Span 名称和属性名应保持稳定，不要把动态值拼入 Span 名称；使用高基数属性前应评估存储和索引成本。
Span 和属性不得包含密码、Token、完整请求体或个人敏感信息。
FastAPI 原生 server span 会记录 `url.query`，框架只 redact `sig`、`X-Amz-*`、`X-Goog-Signature`
等少量签名参数；业务不得在 query string 中传递 token、授权 code 或其他敏感值，应改用 header 或 body。
若无法保证该约定，需要在 SpanProcessor / Exporter 层增加 redaction。
异常由 `span_context` 记录为 exception event 并设置错误状态；业务异常仍按原有应用语义传播或转换，
不能因为可观测性链路失败而改变业务结果。

日志处理器只从 `libs.request_context` 读取 `trace_id`，由 recorder 保证它与实际请求 Span 的 ID 一致；
关闭 tracing 后仍保留同一日志关联入口。普通日志不输出 `span_id`；
Span 身份和父子关系由 Trace 数据自身保留。日志中的 `trace_id` 只建立关联字段，不代表 Log 已通过
OpenTelemetry 导出；当前 Log 仍走项目既有日志处理链路。

升级后的请求 Span 名称采用 FastAPI 的 `GET /route/{id}` 等模板形式，替代 `middleware.request`。
框架操作使用 `fastapi.dependencies`、`fastapi.endpoint`、`fastapi.serialization` 和
`fastapi.background_task`；业务 Span 名称保留原值。Token 和内部签名认证作为 FastAPI 依赖，
其执行和错误归入原生 `fastapi.dependencies`，不再单独生成 `middleware.auth.token` 和
`middleware.auth.internal` Span。依赖解析 Span 覆盖整个解析阶段，不提供原有两个认证 Span 的独立耗时；
关闭 `operation_spans` 后也不再生成认证 Span，显式业务 Span 仍可使用。
现有仪表盘或查询若按旧名称、父子层级过滤，需要同步适配。FastAPI 的 BackgroundTasks 在响应 Span 结束后
继续保持同一 Trace。

路由内的 `AppException` 和 `RequestValidationError` 通过
[`app/middlewares/exceptions.py`](../../backend/app/middlewares/exceptions.py) 中的 FastAPI exception handler
转换为现有错误信封，不再重新抛给 recorder。FastAPI 已在校验失败时生成 `fastapi.validation.failed` 日志，
应用不重复发送该日志。错误信封仍可能使用 HTTP 200，因此保留对当前请求 Span 的 exception event 和
`ERROR` 状态标记，避免将业务失败误判为正常请求。

recorder 只兜底未处理异常和用户 middleware 抛出的异常，并保留响应开始后不发送第二个错误响应的行为。
这类异常被转换后不会再到达 FastAPI 外层的异常观察器，因此开启 `logs_enabled` 时仍补发一次
`http.server.request.exception`，instrumentation scope 使用记录所在模块的
`app.middlewares.exceptions`。错误信封使用 HTTP 200，显式错误标记和异常日志是该响应语义所需的
当前功能；关闭 tracing 后仍保持日志与响应的 Trace ID 一致。
其余框架采集继续交给 FastAPI，Provider/exporter、业务 Span 和无采集传播保留现有实现。

## 3. 验证与排查

在 `backend/` 准备[完整开发环境](../development/uv_use_guide.md#首次安装)，执行以下离线回归。
测试覆盖请求传播、异常、应用重启和资源释放，无需真实 Receiver。

```bash
uv run --no-sync python -m pytest -q tests/tracing tests/logger/test_middleware_span.py tests/lifecycle/test_process_lifecycle.py -m "not integration"
```

### 从请求追踪到外部查询

只有在已获授权的隔离环境中才向外部 Receiver 发送测试数据。使用合成请求，避免记录凭据与原始业务载荷。

| 观察结果 | 下一步检查 |
| --- | --- |
| 收到 `traceparent`，后端查不到 Trace | 先核对采样决定、`tracing_enabled` 和日志中的 Trace ID。关闭追踪时也会返回关联头。 |
| 已记录 Span，接收端没有数据 | 检查地址、信号路径、网络、认证、批处理延迟和导出错误。确认进程正常关闭时有时间刷出队列。 |
| 接收端确认成功，查询暂未命中 | 检查下游写入、索引延迟和查询时间范围。按[交付阶段](opentelemetry_context_and_otlp.md#5-可观测性数据如何持久化)逐段定位。 |
| 查询命中，但链路不完整 | 对照父子关系、时间、状态和异常事件，检查下游是否显式注入与提取上下文。 |

查询使用外部后端的 API 或 UI。本仓不提供 Trace 查询路由。部署方应独立验证限流、重试、丢弃、
接收端重启和保留策略，限制查询范围并执行访问审计。仓库内的测试结果不能证明外部存储已完成验收。
