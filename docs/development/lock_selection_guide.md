# 并发控制与锁选型指南

> **适用状态**　当前实现。涵盖本仓并发控制工具与选型建议，备选锁表方案仅供比较。

先确定哪些操作必须互斥、需要持续多久，再选择数据库约束、事务锁或跨进程协调机制。

## 快速选择

| 场景 | 优先选择 | 原因 |
| --- | --- | --- |
| 同一条业务数据可能被低频并发修改，允许失败后重试 | 乐观锁 | 写入时检查版本，适合读多写少和冲突概率低的路径 |
| 防止重复创建或检查库存后扣减 | 唯一约束或原子条件更新 | 数据库直接判断写入条件 |
| 需要独占已有业务行再修改 | PostgreSQL 行锁 | 锁定参与决策的记录 |
| 记录尚不存在或多个入口必须按同一业务键串行写入 | PostgreSQL 事务级咨询锁 | 用稳定的业务键协调同一主库中的短事务 |
| 多进程或多实例需要短时间互斥，但关键资源不完全在同一数据库事务内 | Redis 分布式锁 | 获取成本低，适合跨进程协调短任务 |
| 需要保证资金、库存、订单状态等强一致写入 | 数据库约束 + 事务锁或乐观锁 | Redis 锁只能做协调，不能替代数据库一致性约束 |
| 后台 worker 批量领取任务 | `FOR UPDATE SKIP LOCKED` | 多 worker 可并发领取不同记录，避免相互等待 |

## 唯一约束与原子更新

能用唯一约束表达的规则直接交给数据库，例如同一组织内的请求编号唯一。
扣减库存可使用 `UPDATE inventory SET quantity = quantity - :n WHERE id = :id AND quantity >= :n`。
调用方先验证扣减量为正，再检查受影响行数。单独的写前查询无法防止并发请求同时通过检查。

## 乐观锁

乐观锁假设冲突较少，不在读取时阻塞其他事务，而是在写入时检查数据是否仍是读取时的版本。常见做法是在业务表上增加 `version`、`revision` 或使用可控的 `updated_at` 条件：

```sql
UPDATE resource
SET value = :new_value, version = version + 1
WHERE id = :id AND version = :expected_version;
```

受影响行数为 `0` 表示版本已变化，调用方应返回冲突错误、重新读取后重试，或让用户重新确认。

适合：

- 读多写少，冲突概率低。
- 更新逻辑可以安全重试，或者可以把冲突反馈给调用方。
- 不希望长事务持有数据库锁。
- API 需要防止用户基于旧页面覆盖新数据。

不适合：

- 写入冲突频繁，重试会放大数据库压力。
- 关键区内包含不可重复执行的外部副作用。
- 业务要求进入关键区后必须独占执行，不能到提交时才发现失败。

项目现状：当前仓库没有通用乐观锁 helper。新增时应优先把版本字段放在具体业务模型上，并在 DAO / Service 层通过条件更新和受影响行数判断冲突，不要在 Router 中直接拼接更新逻辑。

## 数据库悲观锁

已有业务行可以作为互斥对象时，在主库事务中用 `SELECT ... FOR UPDATE` 锁定必要记录，
根据锁定后读到的状态决定是否写入。`NOWAIT` 遇到行锁冲突会报错。
多个 Worker 分批领取任务可用 `SKIP LOCKED` 跳过已锁定的记录，避免等待同一批任务。
空查询结果没有可锁定的行，不能靠它串行化首次创建。

## 业务级事务互斥

### PostgreSQL 事务级咨询锁

[公共数据库模块](../../backend/libs/database/advisory_lock.py)封装了两个
[PostgreSQL 事务级咨询锁函数](https://www.postgresql.org/docs/17/functions-admin.html#FUNCTIONS-ADVISORY-LOCKS)，无须建表。

| 调用 | PostgreSQL 函数 | 竞争时的行为 |
| --- | --- | --- |
| `acquire_transaction_lock` | `pg_advisory_xact_lock` | 等待，成功返回 `None`。按业务预算配置数据库超时 |
| `try_acquire_transaction_lock` | `pg_try_advisory_xact_lock` | 成功返回 `True`，锁被占用立即返回 `False`，当前事务仍可用 |

两个函数都要求调用方在同一主库显式开启可写事务，拒绝驱动自动提交和由查询隐式开启的事务。
PostgreSQL 的[热备节点也允许获取本机咨询锁](https://www.postgresql.org/docs/17/hot-standby.html)，
主库和副本的锁无法互斥。因此两个入口都在加锁 SQL 中检查
[`transaction_read_only`](https://www.postgresql.org/docs/17/runtime-config-client.html#GUC-TRANSACTION-READ-ONLY)。
只读事务会直接抛出 `RuntimeError`，即使目标锁已被占用也不会等待或返回 `False`。
检查只能确认事务可写，调用方仍须选对主库。

锁与业务操作共用同一个 `AsyncSession` 和事务，详见[事务锁归属](database_lifecycle.md#实际操作锁的归属)。
需要多把锁时，各入口按相同顺序获取。两个函数均不改写 `lock_timeout`。
若调用方用 `SET LOCAL lock_timeout` 限制等待时间，WAIT 超时会传播数据库异常（SQLSTATE `55P03`）。
调用方应让异常退出事务上下文并回滚，再决定是否重试。TRY 遇到锁竞争只返回 `False`，其他数据库错误照常传播。

以下示例展示文档导入任务的创建过程，假设主库使用 `READ COMMITTED`，
`session`、`jobs` 和请求参数由应用提供。

```python
from libs.database import acquire_transaction_lock

async with session.begin():
    await acquire_transaction_lock(
        session,
        scope="document_import",
        resource_key=str(organization_id),
    )
    # 在获取锁后的新语句中检查请求幂等性、活动任务，再按需创建任务和明细。
    job = await jobs.create_if_idle(session, organization_id, request)
```

如需快速报告资源忙，改用 `try_acquire_transaction_lock`，返回 `False` 时退出受保护流程。
所有入口都要在读取决策数据前取得同一把锁。咨询锁不会自动阻止其他代码更新业务表，
也不会刷新已加载的 ORM 对象或已有事务快照。使用更高隔离级别时应另行验证可见性和重试策略。

### 锁键协议

- `scope` 标识一组互斥操作，最多 64 个字符。`resource_key` 标识组内资源，最多 128 个字符。
  两者不能为空或纯空白，按原文编码，区分大小写及首尾空白。参数不合法抛出 `ValueError`，
  事务或方言不符合要求抛出 `RuntimeError`。
- 在同一数据库中，共享业务规则的入口使用相同键。例如发布和修改候选版本都用
  `scope="release_state"` 与组织 ID，从而串行化跨表变更。不同租户的资源键应包含租户标识。
- 将 scope 的 UTF-8 字节长度用两字节大端整数表示，依次拼接 scope 和资源键的 UTF-8 字节。
  取 SHA-256 摘要前八字节，按大端有符号 `BIGINT` 解释。所有实例必须遵守同一编码协议。
  64 位键可能碰撞，导致无关操作等待或尝试加锁失败。不要将锁键当作业务唯一标识。

### Celery 任务创建与执行

假设一个组织只允许一个活动导入任务。两个请求即使使用不同的幂等键，也可能同时查到没有活动任务。
创建方应在上面的短事务里先检查幂等记录，再检查活动任务，最后写入新任务和明细。只为新任务安排投递，
提交后再联系 Broker，并对投递失败或结果未知设计恢复流程。Worker 另行认领任务、校验执行权和保护重复写入。
不要跨 Celery 执行、文件处理或外部调用持有数据库事务。

### 专用锁身份表（备选方案）

在 MySQL 等缺少事务级咨询锁且支持行锁的数据库上，或业务要求精确区分字符串键时，
可以采用原 `ScopedOperationLock` 的设计。用 `(operation_scope, resource_key)` 唯一约束保存稳定的锁身份，
处理并发首次建行后，在业务事务中对该行执行 `SELECT ... FOR UPDATE`。事务结束释放行锁，身份行保留复用。
这使尚无业务记录的操作也能共享一个锁定目标，代价是额外的表迁移、首次插入竞争及高基数键的清理成本。

本项目已移除旧模型、DAO 和 Service。旧调用方将 `operation_scope` 传给 `scope`，
按原等待策略选择上面的函数，无须传入审计主体。原 WAIT 调用成功时改为返回 `None`，
原 TRY 调用仍返回布尔值。旧行锁与新咨询锁彼此独立。
自行接入过旧实现的应用需先暂停相关写入、等待在途事务结束，统一切换所有入口后再恢复。
回退同样需要协调，已有锁表应留到回退窗口结束后单独评估清理。

### SQLite 边界

SQLite 用于测试和轻量本地存储。它不提供上述行锁或咨询锁，两个函数都会明确拒绝 SQLite。
优先使用唯一约束、条件更新和短事务。锁竞争和释放必须在真实 PostgreSQL 上验证，
见[数据库生命周期验证](database_lifecycle.md#验证)。

## Redis 分布式锁

项目内 Redis 锁由 `RedisClient.acquire_lock()` 和 `RedisClient.release_lock()` 提供：

- 实现：[`libs/redis/client.py`](../../backend/libs/redis/client.py)

获取锁使用 Redis `SET key identifier NX PX expire_ms`。释放锁使用 Lua 脚本先比较 owner identifier，再删除 key，避免误删其他调用方已重新获取的锁。

适合：

- 多进程、多实例之间做短时间互斥。
- 任务可以通过 TTL 自动兜底释放锁。
- 保护的是短流程协调，例如防止同一个确认 token 被并发执行。
- 失败后可以通过幂等记录、数据库状态或补偿逻辑恢复。

不适合：

- 单靠 Redis 锁保证数据库强一致性。
- 业务执行时间不可预测，可能超过 TTL。
- 需要严格 fencing token、防止锁过期后旧 owner 继续写入。
- Redis 不可用时业务仍必须正确串行执行。

使用注意：

- `expire_ms` 必须大于正常关键区耗时，并保留网络抖动余量，但不要无限延长。
- `timeout_ms` 和重试间隔要有上限，避免请求线程长期堆积。
- 锁过期不等于业务完成；关键写入仍应有数据库唯一约束、状态机条件、幂等记录或 fencing 校验。
- 当前实现是单 Redis 实例语义，不是 Redlock。

## 组合原则

- 数据库内的不变量由数据库负责：唯一索引、条件更新、事务、行锁是最终防线。
- Redis 锁只作为跨进程协调层，不能替代数据库约束。
- 乐观锁适合低冲突更新；悲观锁适合必须先独占再写入；Redis 锁适合短时间跨实例互斥。
- 外部副作用要配合幂等键、状态机或 outbox，不能只依赖任何一种锁。
- 先缩小锁粒度，再选择锁类型；锁住用户、租户或全局资源通常会制造不必要的热点。

## 决策问题

新增并发控制前，先回答这些问题：

- 冲突资源的最小唯一键是什么？
- 关键写入是否都在同一个数据库事务里？
- 冲突时应该等待、立即失败，还是重试？
- 锁持有期间是否会调用外部服务或执行慢任务？
- 锁过期、进程崩溃、数据库回滚时，业务状态如何恢复？
- 是否已有唯一约束、状态机条件或幂等记录作为最终一致性保护？
