# 独立使用公共包

从 `backend/` 运行。消费者保留 `libs/__init__.py`、下表的目标目录及同仓依赖，按 `libs.*` 导入。
只导入所需名称。通配导入会请求所有公开实现，可能需要全部 SDK。
使用 Python 3.14，具体版本以 [uv.lock](../uv.lock) 为准。

串联向量化、检索和上下文组装时，参阅[向量检索与 RAG 接入指南](../../docs/rag/vector_retrieval_guide.md)。

## 新增可选组件

以[对象存储](oss/__init__.py)增加一种后端为例。

1. 在 `libs/oss/` 按 [BaseStorage](oss/base.py) 实现后端。由应用传入配置和凭据，创建方负责关闭客户端。
   在注册入口按类型惰性导入，选择缺失的 SDK 时明确报错。仅导入公共接口的消费者不需要安装该 SDK。
2. 在 [pyproject.toml](../pyproject.toml) 增加独立 extra，按需加入聚合组，执行 `uv lock` 并检查锁文件变化。
   将可选模块的安装边界补入 [check_install.py](../tests/check_install.py)。
3. 给 [CASES](../tests/libs/test_consumers.py) 和[独立操作](../tests/libs/consumer.py) 增加用例，
   分别验证不安装、只安装新后端和只安装另一后端。用本地签名或模拟传输断言行为，验证关闭与失败路径。
   下表同步列明直接依赖、同仓依赖和资源所有权。

## 复现最小安装

[依赖组合](../tests/libs/test_consumers.py)中的 `CASES` 列出每个操作需要复制的目录和交给
`uv pip install` 的参数。[消费示例](../tests/libs/consumer.py)可独立运行，无应用、示例工程、运行文件或 pytest 夹具。
下面第二条命令在临时目录逐项新建环境，按锁文件版本约束安装直接和传递依赖，执行后清理。
pytest 只用于外层开发环境。第三条可指定单项或多项。首次安装需要包索引，缓存齐备后可设置 `UV_OFFLINE=1`。

```bash
uv sync --locked --all-extras --group dev
uv run --locked --all-extras --group dev python tests/libs/test_consumers.py
uv run --locked --all-extras --group dev python tests/libs/test_consumers.py vectors milvus aliyun s3
uv run --locked --all-extras --group dev python -m pytest -q tests/libs
```

最后一条在完整开发依赖下为每个用例重新启动进程，检查导入副作用与功能，并测试配置错误。
它复用当前解释器。要证明缺包或单一后端安装，请执行独立环境命令。
所有网络请求均使用替身或在本地计算，消费者禁止 Python 层的连接、域名解析和数据报发送。

## 依赖和释放责任

下表列直接依赖，同仓依赖还需递归携带对应能力。空白依赖用“无”表示。
无长期资源的操作返回即结束。创建方在异常和正常退出时都要释放资源。

| 目标包或能力 | 直接第三方依赖 | 同仓依赖 | 最小操作和释放责任 |
| --- | --- | --- | --- |
| config_loader | 通用读取无，YAML 另加 PyYAML，固定文件用 pydantic、pydantic-settings | 无 | `fixed.load_settings` 校验两份文件，文件由加载器关闭 |
| vectors | pydantic | embeddings | `SearchHit` JSON 往返 |
| vectors.backends.milvus | pymilvus、grpcio、anyio | vectors、concurrency | `create_backend` 延迟建客户端，`close()` 可重连，最终 `shutdown()` |
| llm | 能力描述无，客户端加 openai、pydantic | 仅向量化客户端需要 embeddings | `chat_completion` 请求与 400 错误。用异步上下文关闭自建连接，注入的 SDK 由外层关闭 |
| embeddings | 协议无 | 选 OpenAI 实现时加 llm | `EmbedderProvider.is_valid`，选用实现后 `embed_text` 并关闭客户端 |
| oss | 公共入口无，阿里云加 oss2，S3 加 boto3、botocore | 具体实现加 concurrency | `get_storage_class` 后本地签名，使用结束 `await storage.close()` |
| identity_provider | 无 | 微信实现加 http_client | 构造 `ExternalIdentityProfile`，微信模拟查询后 `await provider.close()` |
| database | SQLAlchemy[asyncio]，SQLite 加 aiosqlite，PostgreSQL 加 asyncpg | ids、request_context、utils.json 和 timer | 用 `new_async_session_maker` 创建会话工厂，调用方管理事务和 [PostgreSQL 咨询锁](../../docs/development/lock_selection_guide.md#业务级事务互斥)，退出会话后 `await engine.dispose()` |
| logger | loguru | lazy_proxy、request_context、utils.timer | 独立进程使用 `init_logger()` 和 `await shutdown_logger()`，见[日志生命周期](#日志生命周期) |
| utils | json 用 orjson，string 仅用标准库，grpc 用 grpcio，middleware 用 starlette | grpc 另需 logger | `orjson_dumps` 与 `orjson_loads` 往返，timer 和 float 仅用标准库 |
| concurrency | anyio | 任务管理器另需 logger | `anyio_run_in_thread` 返回结果。使用管理器时先初始化日志，结束时 `await manager.shutdown()` |
| http_client | anyio、httpx2 | logger | `AsyncHttpClient` 用异步上下文，发请求前初始化日志 |
| api_response | pydantic、starlette | utils.json | `success_response` 封装数据 |
| utils.grpc | grpcio、loguru | logger | 先初始化日志。 `GrpcChannel` 复用通道，所有者等待 `close()`。独立验证用例为 `grpc_channel` |
| celery_queue | celery | concurrency、logger | `CeleryClient` 使用内存 broker 配置，退出时 `client.app.close()` |
| scheduler | APScheduler | logger | `ApsSchedulerManager.start()` 后 `await manager.shutdown()` |
| redis | redis、anyio | ids、utils.json | `RedisClient.get_dict` 解码模拟响应，连接由注入的上下文归还，池由创建方关闭 |
| security | bcrypt、PyJWT、loguru | concurrency、logger | `Hasher.hash` 与 `verify` |
| crypter | cryptography | 无 | `AESCipher` 本地加解密 |
| smart_types | pydantic、annotated-types | utils.float 和 timer | `SmartInt` 解析数字字符串 |
| tracing | opentelemetry-api、opentelemetry-sdk、opentelemetry-exporter-otlp-proto-http | request_context | 复用上下文 Trace ID。启用导出时由初始化方 `shutdown_tracing()` |
| chars_matcher | anyio、pypinyin | concurrency | 携带 `chars/` 字典，`preload()` 后查拼音。重建依赖见[重建拼音字典](#重建拼音字典) |
| files | anyio | 无 | `AnyioFile.write` 和 `read` 自动关闭，提前退出流式迭代时关闭生成器 |
| ids | 无 | 无 | `uuid7_unique_id()` |
| lazy_proxy | 无 | 无 | `lazy_proxy(getter)` 延迟读取属性，目标对象由创建方管理 |
| request_context | 无 | 无 | `scoped_values` 退出后恢复上下文 |

## 日志生命周期

由进程入口串行管理日志。先初始化，再启动业务任务。停止写入后关闭日志。
其他模块从 `libs.logger` 导入 `logger`，在初始化前或关闭后访问代理会抛出 `RuntimeError`。

```python
import asyncio

from libs.logger import LogFormat, init_logger, logger, shutdown_logger


async def main() -> None:
    init_logger(log_format=LogFormat.JSON, extra={"app": "sample"})
    try:
        logger.info("Application started")
    finally:
        await shutdown_logger()


asyncio.run(main())
```

- `init_logger()` 默认使用 UTC、INFO、TEXT 和异步控制台。可以只写文件，也可显式关闭两个输出。
  应用层的 `LogSettings` 另行要求至少一个输出目标。
- 应用独占进程级 Loguru 配置。初始化和关闭会清空全部输出目标，包括其他代码添加的目标。
  在入口串行操作，运行期间不支持动态或并发重配。业务模块不要自行添加或移除输出，也不要替换全局 patcher。
- 参数预检失败时原配置不变。开始替换后，打开文件等操作失败会清理本次已添加的输出并抛出原异常，
  不恢复旧配置。此时代理未初始化，入口应终止启动。
- `is_logger_initialized()` 表示公共入口已成功初始化且尚未关闭，包括静默模式。
  `LoggerHandler.setup()` 仅供引导阶段直接配置输出，不会初始化公共代理。
- 独立服务使用 `await shutdown_logger()` 刷出队列、重置代理并移除输出。未初始化或重复关闭时无操作。
  API 在启动失败和退出时的控制台策略见 [Uvicorn 日志接入](../../docs/logging/log_rotation.md#uvicorn-日志接入)。
- 标准日志通过 `InterceptHandler(output_logger)` 转发。原始记录的名称写入 `logger_name`，
  标准库调用方通过 `extra` 传入的自定义字段不参与转发。
  同步调用支持 `stacklevel`。原调用帧已退出时，只能定位转发位置。
- 单条事件优先使用命名参数，多条日志共享上下文时才使用 `bind()`。调用方应在传参前筛选字段。
  格式示例、队列约束及事件含义见[结构化日志](../../docs/logging/log_rotation.md#调用方如何选择日志内容)。

## 重建拼音字典

仅做匹配时选择 `--extra chars`。维护字典时选择 `--extra chars-rebuild`，它包含 `chars`。
两个发行包 `opencc` 和 `opencc-python-reimplemented` 都提供 `import opencc`，简繁转换结果可能不同。
这里使用锁定的 `opencc-python-reimplemented`，并通过 `wordfreq[jieba]` 安装中文分词依赖。避免混装。

在独立的干净工程副本中，从 `backend/` 执行以下命令验证重建环境。

```bash
uv sync --locked --extra chars-rebuild
uv run --no-sync python tests/check_install.py chars-rebuild
```

安装检查只在临时目录运行重建脚本。两份字典副本末尾各多加一个换行，确保漏写任一文件时检查会失败。
重建结果须使用 LF 换行，并与仓库字典逐字节一致，包括候选字顺序。
完整开发环境可以直接运行以下测试，无需切换安装组合。

```bash
uv run --locked --all-extras --group dev python -m pytest -q tests/libs/test_consumers.py -k chars
```

只有需要更新字典时才直接运行[重建脚本](chars_matcher/scripts/rebuild_chars_matcher_pinyin_mappings.py)。
该脚本以现有字典为输入，会原地覆盖 `chars/pinyin/` 下的 `pinyin_chars.json` 和 `surname_pinyin_chars.json`。
在已安装重建依赖的副本中执行 `uv run --no-sync python libs/chars_matcher/scripts/rebuild_chars_matcher_pinyin_mappings.py`，
检查候选集合、多音字和排序差异后再采用结果。字形字典不参与该操作。

## 第三方客户端边界

- 首次选择 Milvus 应在启动并发线程前经 `libs.vectors` 工厂或 `libs.vectors.backends.milvus` 导入。
  锁定版 SDK 首次导入会自动查找 `.env`。后端在导入期间临时设置进程级 `PYTHON_DOTENV_DISABLED=1`，
  退出时恢复原值。其他线程在这段时间内也会看到该值。第三方先行导入 `pymilvus` 的副作用无法追溯撤销。
- 微信客户端通过查询参数传递凭据。公共 HTTP 客户端的普通请求日志省略查询参数，微信错误不转发上游错误正文。
  部署方还需避免开启记录完整 URL 的 HTTPX2 请求日志，检查代理和其他采集端的脱敏策略。

## 固定文件加载

[固定文件入口](config_loader/fixed.py)由各应用共用。按 [后端说明](../README.md) 启动。
调用方传绝对应用根、继承 `FileSettings` 的模型和普通 Pydantic `BaseModel` 凭据类型。
应用模型以 `secrets` 字段声明传入的凭据类型。顶层字段使用原名，凭据模型内部可用输入别名。
应用、凭据和嵌套模型均设 `extra="forbid"`，密钥用 `SecretStr`。不要覆盖 `settings_customise_sources()`。
模型不得自行读外部来源。业务开关、必填凭据、解密与跨组校验由应用模型负责。

只读取 `configs/app.toml` 和 `.secrets`。后者每行一个 `KEY=VALUE`，键以 ASCII 字母开头，
后续允许字母、数字、下划线，区分大小写。允许空行、整行注释、空值，值两端空白剥除，
可用成对单引号或双引号保留空白。无行尾注释、转义或插值，含引号的值需用另一种引号包裹。
缺文件、重复键、畸形行、保留字段和模型错误均失败。捕获 `ConfigurationError` 只报告安全原因，
不要打印输入、模型或异常栈局部变量。可运行示例见 [config 用例](../tests/libs/consumer.py)。
