# Agent 受管理运行（打断与恢复）使用说明

> 历史资料。下文业务路径、命令与结果对应拆分前的本地 4A 快照，当前仓库不再提供该应用。参见[拆分记录](../../plans/completed/BACKEND_PROJECT_SPLIT_AND_SIMPLIFICATION_PLAN.md)。

本文记录当前已实现的行为，不是目标设计。协议、状态机和存储事实分别以
`pkg/agents/`、`examples/apps/ai_assistant/services/agents/storage.py` 与 `examples/apps/ai_assistant/migrations/versions/` 为准；
更完整的取舍与验证矩阵见
[Agent 打断与原 run 恢复技术设计](../../plans/pending/AGENT_INTERRUPT_RESUME_DESIGN.md)。

## 实现职责

- `router.py`、`order.py`、`payment.py` 处理普通 JSON 会话，直接调用 DatabaseAgentStorageBackend（旧路径 `../../backend/examples/apps/ai_assistant/services/agents/storage.py`）。
- `storage.py`：会话与受管理运行的数据库状态机，统一执行 claim、lease/fence、checkpoint、步骤和终态事务。
- `runtime.py`：把存储提交结果适配为通用 Agent runtime 协议，持有当前 attempt 的 fencing token。
- `execution.py`：路由、恢复校验、Builder 选择、流式推送、取消和收尾编排。
- `examples/apps/ai_assistant/schemas/agent/`：`chat.py`、`managed_run.py`、`stream.py` 和 `common.py` 分别维护相关协议；
  应用仍通过 `examples.apps.ai_assistant.schemas.agent` 导入公开符号。

助手独立装配。恢复 final_ready 仍需递增检查点版本，暂停期间不提前提交最终步骤。
会话上下文使用同一个短生命周期的主库 Session 读取会话与最近消息，在调用模型前释放连接，
避免只读副本延迟导致新会话不可见或消息缺失。

## 能力边界

- 受管理运行把执行现场（checkpoint）持久化到数据库，支持协作式打断与恢复**同一个 run**。
- 打断是安全边界上的协作式语义：不强制杀死任意工具调用；只有取消收尾预算到期时才会取消执行任务
  （见「请求取消与收尾」）。恢复也不保证复现未完成 LLM 调用的相同输出。
- 不提供进程内存快照、token 级续生成、任意业务副作用的 exactly-once、自动恢复定时任务或 SSE 事件重放。
- 现有六个聊天/支持接口保持原有请求与响应语义；它们不会因为有 `run_id` 就自动变为可恢复。

## 生命周期

1. `POST /v1/agent/runs/create` 创建会话、用户消息、`ready` 状态的 run 和初始 checkpoint，
   不调用模型。统一入口初始阶段为 `routing`，专业入口为 `before_action`。
2. `POST /v1/agent/runs/{run_id}/resume` 或 `.../resume/stream` 原子 claim 该 run，
   获得新的 fencing token 后执行；第一次执行发送 `run_started`，后续 attempt 发送 `run_resumed`。
3. 执行器在每个安全点提交 checkpoint；提交与打断检查是同一个原子控制操作。
4. `POST /v1/agent/runs/{run_id}/interrupt` 只提交控制意图；响应返回 `interrupt_requested`
   表示已受理，客户端继续用 `GET /v1/agent/runs/{run_id}` 查询。
5. 暂停以 `run_interrupted` 结束本次流，不发送 `run_completed`，也不写 assistant 消息。
6. 恢复继续执行到暂停或终态；终态提交在同一个事务中写入 final step 和唯一 assistant 消息。

创建幂等键按用户隔离。同键同输入返回已有运行及其当前状态，不按最新会话历史重新生成检查点。
同键不同输入返回幂等冲突。显式指定会话时先在主库核对已提交的请求摘要和会话 ID，
未命中才读取上下文。写事务内再次检查，并在并发插入发生唯一键冲突时核对获胜请求。

状态取值与允许的迁移：

| 状态 | 含义 | 允许的后续状态 |
| --- | --- | --- |
| `ready` | 初始 checkpoint 已提交，尚未执行 | `running` |
| `running` | 某个有效 lease 持有者执行中 | `interrupt_requested`、`interrupted`、`completed`、`max_steps_reached`、`failed`、`recovery_required` |
| `interrupt_requested` | 打断请求已持久化，正在到达安全点 | `interrupted`、`failed`、`recovery_required` |
| `interrupted` | 安全 checkpoint 已提交，无活动执行者 | `running` |
| `recovery_required` | 工具结果不确定或状态无法安全重放 | 首期禁止普通恢复 |
| `completed` / `max_steps_reached` / `failed` | 终态 | 不允许恢复为运行中 |

## 请求取消与收尾

执行请求取消（客户端断连、应用关闭或慢消费）不会立刻打断正在执行的工具：

- 取消先转换为持久化打断意图，执行者不再启动新的动作或工具；
- 生产者执行与响应发送分离并带 shield，当前工具在取消收尾预算内有界地执行完并提交结果；
- 预算到期后显式取消执行任务：若取消时工具仍在飞行中，run 落为 `recovery_required`（结果不确定，
  不自动重放），否则落为 `interrupted`；状态提交与 lease 释放在同一事务完成；
- 收尾预算来自 `agent.cancel_grace_seconds`；预算内未能完成收尾时保留最近已提交 checkpoint，
  由 lease 到期后的下一次查询或恢复按「恢复判定」收敛，不会宣称暂停已成功。

## 打断状态的读取路径

打断意图只写数据库，不使用 Redis；执行者与查询四处都以数据库为唯一权威：

| 读取点 | 连接 | 说明 |
| --- | --- | --- |
| 安全点控制检查 | 主库 | `read_managed_control_state`，每个 `before_action` 前调用 |
| 原子提交内的暂停判定 | 主库（行锁事务） | 决定本次提交是推进现场还是转为 `interrupted` |
| heartbeat / control 轮询 | 主库（行锁事务） | 持续续租并回带打断状态，覆盖长工具等待 |
| 状态查询 `load_managed_run` | 主库（行锁事务） | 收敛已失去执行者的现场，并作为写后响应的事实来源 |

安全点检查必须读主库：只读副本的复制延迟会让 `interrupt_requested` 晚一个周期才可见。
查询路径同样读主库的 `load_managed_run`：它在同一个行锁事务里完成「过期执行者收敛 + 状态读取」，
因此 `GET /v1/agent/runs/{run_id}` 既能挡住丢失执行者的 run 永久停在 `running`，也不会在
`create` / `resume` 之后把已经提交的状态回退成副本上的旧值。代价是每次查询都会取一次 run 行锁，
与同一 run 的 heartbeat / 提交事务短时互斥。

Redis 只服务旧的确认动作路径（`confirmation_token`、幂等结果、执行锁）；受管理运行只在恢复前
读取它校验确认 token 是否仍有效。

### 暂停耗时的观测

每次真正暂停（`run.status` 由 `interrupt_requested` 转为 `interrupted`）都会记录一行：

```text
managed run paused by interrupt: run_id=... phase=... source=... wait_ms=...
```

- `wait_ms` = `interrupted_at - interrupt_requested_at`，即"打断受理 → 实际暂停"的耗时；
- `source` 是归类标签（`client_requested` / `client_cancelled` / `slow_client`），
  不记录客户端提供的自由文本；
- 只在暂停发生的那一刻记录：`interrupt_requested_at` 与 `interrupted_at` 会在下一次 claim
  时清空，run 一旦被恢复，这对时间戳就查不到了。

这行日志用于判断是否需要引入进程内或分布式加速通知；观测本身不会影响执行结果，
日志写入失败也不会把已提交的暂停变成执行失败。

## 恢复判定

暂停或进入终态时，同一事务更新 run、结束当前 attempt 并累计一次耗时。异常和取消收尾也需持有
有效执行权。过期收敛时，先锁定 run，再锁定并结束最近一次尝试。旧执行者迟到的收尾不能改写新尝试，
也不会重复累计耗时。进程失联时无法还原确切退出时间，使用最后一次租约截止时间估算结束时间，
缺少截止时间时使用发现失联的时间。结束时间最早取本次尝试的开始时间，运行和尝试采用同一校正值。
本机制不回填旧版本已结束运行的历史尝试。

过期 `running` / `interrupt_requested` 在查询或 resume 时先原子废止旧 token，再按 checkpoint 阶段判定：

| 最近阶段 | 恢复处理 |
| --- | --- |
| `routing` / `before_action` | 转 `interrupted`，允许重做未完成的模型调用 |
| `before_tool` | 工具尚未开始，执行已保存 action，不重新调用模型 |
| `tool_in_flight` + `replay_safe` | 允许重新调用 |
| `tool_in_flight` + `idempotent` | 按稳定调用键重新调用，由下游按该键去重或查询既有结果 |
| `tool_in_flight` + `non_replayable` | 转 `recovery_required`，不自动重复 |
| `final_ready` | 无需模型调用，继续原子完成提交 |

判定失败（无效载荷、缺失工具、步骤不连续、`definition_version` 或冻结模型配置不兼容）时拒绝恢复，
不会丢弃现场重跑，也不会静默切换 prompt、工具或供应商。

GET、同键重试和新键恢复对过期执行权使用相同的回收规则。若检查点超限或损坏，先提交
`recovery_required`、释放执行权并结束旧尝试。GET 返回运行状态，恢复请求返回 `40904`，不创建新尝试。
若现场可以安全恢复，同键只返回当前快照，使用新键才可领取下一次执行权。

订单和支付知识工具按工具固定的业务域、原请求范围和每条历史证据的 `kb_id` 复核当前用户权限。
这也适用于 `final_ready`。授权收紧或无法确认时，拒绝继续执行，持有有效执行权的尝试将运行置为
`recovery_required`。同键重试也要复核授权，失败时 JSON 返回恢复不安全错误，SSE 返回 `error`。
详情查询保留状态信息，隐藏无法确认授权的答案。

### 跨运行的会话历史

普通 JSON 和受管理运行把助手回答依赖的业务域、原请求知识库范围、实际证据知识库 ID 写入
`AgentMessage.message_metadata` 的 `knowledge_sources`。消息已有的 `run_id` 标识来源运行。
即使本轮没有调用检索工具，也继承本轮模型可见的历史回答来源。授权元数据不进入模型提示词或公开响应。

- 新一轮加载最近消息时，用当前用户权限逐条筛选助手回答。缺少来源的旧助手消息、来源无效或失权的回答均省略，
  保留数据库原文。显式空列表代表该回答没有知识依赖。优先保留最近消息，历史来源去重后最多 160 组，
  放不下整条消息的来源时省略该消息。
- 已冻结的上下文保持不变。含助手回答却没有来源信息的旧检查点拒绝自动恢复，仅含用户消息的旧现场仍可用。
  专业模型调用前和返回后均复核来源，等待期间失权时丢弃返回动作。已经发送给模型的输入无法撤回。
- 升级时应统一切换同一会话范围内的实例。旧版本无法复核新增来源信息，回退前应停止相关会话的自动恢复。

### 检查点大小

写入和读取数据库 JSON 对象均按相同的紧凑 UTF-8 序列化计算大小。直接传入 JSON 文本或二进制时按输入字节数检查。
若下调 `agent.checkpoint_max_bytes` 后已有 `ready` 或 `interrupted` 现场超限，恢复请求返回
`AgentResumeUnsafe`，不创建新尝试、不调用模型或工具。原现场保留，详情显示不可恢复。

## 受管理运行审计

审计以入口对应的 Agent 名称和 `run_id` 保存一条最新尝试摘要。统一入口固定使用 `agent_chat`，
实际路由和尝试序号保存在审计元数据中。新尝试可更新较早的暂停摘要，终态不接受覆盖。
受管理运行的后台写入任务按入口、`run_id` 和 `attempt_no` 去重。前一次暂停审计尚未完成时，
恢复尝试的审计仍可独立入队。数据库按尝试序号处理乱序写入，仍只保留一条摘要。普通运行的任务 ID 保持不变。
执行服务分别包装路由和专业模型客户端，同一次尝试共用审计上下文。注册表接收装配好的客户端，
不依赖审计服务。`llm_calls` 按调用顺序记录模型、响应类型、耗时、
可用的用量及失败类型，不记录模型输入、解析后的动作正文或异常原文。规则路由不增加调用次数。
从 `final_ready` 恢复且没有调用模型时，新摘要的调用列表为空，不累计前一次尝试的调用。
异常收尾只有在本次执行权成功提交运行状态后才写入错误摘要，不复制历史步骤、答案或异常原文。
审计仍为尽力写入，后台任务丢失时可能缺少记录。逐次执行状态以运行尝试表为准。

## 工具恢复策略

工具通过 `StructuredTool.replay_policy` 显式声明策略，未声明的一律按 `non_replayable` 处理：

| 工具 | 策略 |
| --- | --- |
| `get_order_status`、`get_return_policy`、`search_order_knowledge`、`calculate_refund_amount` | `replay_safe` |
| `get_supported_payment_methods`、`search_payment_knowledge`、`calculate_payment_total` | `replay_safe` |
| `prepare_invoice_request` | `non_replayable`（会写入随机 Redis pending token） |

`idempotent` 工具在重放时会额外收到参数 `_agent_tool_call_id`，其值为服务端按
`run_id + step_index` 生成的稳定调用键；工具必须据此去重或查询既有结果，否则应声明 `non_replayable`。

## 接口

| 方法和路径 | 说明 |
| --- | --- |
| `POST /v1/agent/runs/create` | `entrypoint`（`chat` / `order_support` / `payment_support`）、`question`、可选 `session_id`、`max_steps`、必填 `request_key`；不接受 `confirmation_token` |
| `GET /v1/agent/runs/{run_id}` | 状态、阶段、checkpoint 版本、attempt、完成步骤数、可恢复性、停止原因、可用 final answer；不暴露原始 checkpoint |
| `POST /v1/agent/runs/{run_id}/interrupt` | 可选有界 `reason`（≤200） |
| `POST /v1/agent/runs/{run_id}/resume` | 必填 `request_key`；不接受 `question`、`max_steps`、工具参数或替换上下文 |
| `POST /v1/agent/runs/{run_id}/resume/stream` | 同上，返回 SSE |

`request_key` 长度 8–128。同键重试读取当前 run 快照，不创建第二个执行者。若已有更新的尝试，返回最新状态及对应尝试编号，
不会回放该键首次使用时的历史事件。未使用过的 key 对运行中 run 返回状态冲突（错误码 `40902`）。

执行事件和状态快照的顶层均包含 `run_id`、`session_id`、`attempt_no`、`checkpoint_revision`。
路由已冻结时同时包含 `route`。事件的版本对应它所报告的提交，不能用发送时最新版本替换。

- 统一入口首次确定并提交路由后发出一次 `route`，再发送 `run_started` 或 `run_resumed`。
  专业入口和已冻结路由的恢复直接发送开始或恢复事件，不重新路由。
- 已提交的步骤产生 `step_completed`。暂停和完成分别以 `run_interrupted`、`run_completed` 结束。
- 通过授权复核的重复请求只发一条 `run_status`。保留嵌套 `run` 和 `result`，顶层上下文与当前 `run` 快照一致。
- 首次 `run_completed` 和重试 `run_status` 绑定各自的已提交现场。服务交出事件前和路由从队列取出事件、
  序列化前均复核知识授权。若此时失权或无法确认权限，改发带本次运行上下文的 `error`，不发送原结果，
  不改写已提交的终态或助手消息。已交给传输层的内容无法撤回。
- 执行期间的 `error` 携带最后已提交的上下文。未取得执行权或可见快照时只返回请求中的运行 ID 和错误信息，
  不暴露其他用户的会话、路由或执行进度。

等待工具期间发送 SSE 注释 `: heartbeat`。不支持 `Last-Event-ID` 或历史事件回放：重连先查询状态，
再用原 `request_key` 判定是否已有执行结果；需要新的 attempt 时必须使用新的 key。

## 配置

以下字段由助手的 `config.py` 声明，运行时读取同一目录下的 `configs/app.toml`。

| key | 默认值 | 说明 |
| --- | --- | --- |
| `agent.lease_seconds` | 30 | 执行者 lease 时长 |
| `agent.control_poll_seconds` | 5 | heartbeat / control 轮询周期；必须小于 lease |
| `agent.cancel_grace_seconds` | 70 | 取消收尾预算；必须覆盖 `agent.llm_timeout_seconds` 与提交预算，上限 300 |
| `agent.stream_buffer_size` | 16 | 执行事件到响应发送之间的有界通道容量 |
| `agent.checkpoint_max_bytes` | 1048576 | 单个 checkpoint JSON 上限；超出时明确失败而不是截断后继续推理 |
| `agent.llm_timeout_seconds` | 60 | Agent LLM 调用超时 |

## 已知未验证条件

- 本机 PostgreSQL 并发领取、旧租约拒绝及真实双进程断连恢复已在助手示例（旧路径 `../../backend/examples/apps/ai_assistant/README.md`）验证。
- 真实客户端断连、慢消费、应用 shutdown 预算与 SDK 取消行为需要在部署环境确认。
- 工具实际超时、数据库性能与 checkpoint 体积分布尚无生产数据。
