"""独立运行的消费示例。每个子进程只提供所选用例的包，不依赖 pytest 或项目夹具。"""

import asyncio
import io
import json
import os
import sys
from collections.abc import Callable
from contextlib import redirect_stderr
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch
from urllib.parse import urlparse


async def config() -> None:
    from pydantic import BaseModel, SecretStr

    from pkg.config_loader.fixed import ConfigurationError, FileSettings, load_settings

    class Secrets(BaseModel, extra="forbid"):
        TOKEN: SecretStr

    class Settings(FileSettings):
        enabled: bool
        secrets: Secrets

    root = Path.cwd() / "sample"
    (root / "configs").mkdir(parents=True)
    (root / "configs/app.toml").write_text("enabled=true")
    os.environ.update(TOKEN="sensitive-marker", ENABLED="false", APP_ENV="test")
    path = root / ".secrets"
    path.write_text("TOKEN=${TOKEN}")

    def read() -> Settings:
        return load_settings(
            app_root=root, settings_type=Settings, secrets_type=Secrets
        )

    result = read()
    assert result.enabled and result.secrets.TOKEN.get_secret_value() == "${TOKEN}"
    path.write_text("TOKEN=sensitive-marker\nTOKEN=other")
    try:
        read()
    except ConfigurationError as exc:
        assert "sensitive-marker" not in str(exc) and exc.__context__ is None
    else:
        raise AssertionError("重复密钥未被拒绝")
    assert "yaml" not in sys.modules
    if isolated:
        from pkg.config_loader import ConfigLoader

        try:
            ConfigLoader.load_yaml(path)
        except ImportError as exc:
            assert "PyYAML" in str(exc)
        else:
            raise AssertionError("未安装 YAML 依赖时应明确失败")


def missing(name: str, select: Callable[[], object]) -> None:
    if isolated:
        assert find_spec(name) is None, name
    try:
        if isolated:
            select()
        else:
            with patch.dict(sys.modules, {name: None}):
                select()
    except ModuleNotFoundError as exc:
        assert exc.name == name, exc.name
    else:
        raise AssertionError(f"缺少 {name} 时未拒绝选择")


async def vectors() -> None:
    from pkg.vectors import BackendProvider, SearchHit, create_backend

    hit = SearchHit(id=1, text="中文")
    assert SearchHit.model_validate_json(hit.model_dump_json()) == hit
    assert "pkg.vectors.backends.milvus" not in sys.modules
    missing("pymilvus", lambda: create_backend(provider=BackendProvider.MILVUS))
    assert "PYTHON_DOTENV_DISABLED" not in os.environ


async def milvus() -> None:
    os.environ["PYTHON_DOTENV_DISABLED"] = "0"
    from pkg.vectors import BackendProvider, MilvusBackend, create_backend

    assert os.environ["PYTHON_DOTENV_DISABLED"] == "0"
    assert "CONSUMER_DOTENV_MARKER" not in os.environ

    backend = create_backend(provider=BackendProvider.MILVUS, timeout=2)
    assert isinstance(backend, MilvusBackend)
    with patch("pkg.vectors.backends.milvus.backend.MilvusClient") as sdk:
        assert backend.client is sdk.return_value
        backend.close()
        sdk.return_value.close.assert_called_once()
        sdk.side_effect = RuntimeError("unavailable")
        try:
            _ = backend.client
        except RuntimeError as exc:
            assert str(exc) == "unavailable"
        else:
            raise AssertionError("初始化失败被忽略")
        backend.shutdown()
        try:
            _ = backend.client
        except RuntimeError as exc:
            assert "shut down" in str(exc)
        else:
            raise AssertionError("关闭后仍能访问客户端")


async def agents() -> None:
    from pkg.agents import (
        AgentActionContext,
        AgentFinal,
        AgentRunStatus,
        AgentToolCall,
        ReActAgent,
        StructuredTool,
    )

    class Actions:
        async def make_next_action(
            self,
            context: AgentActionContext,
        ) -> AgentToolCall | AgentFinal:
            if not context.state.steps:
                return AgentToolCall(tool="echo", args={"text": "hello"})
            assert context.state.steps[-1].action_result == {"text": "hello"}
            return AgentFinal(answer="done")

    tool = StructuredTool("echo", "回显", {"type": "object"}, lambda args: dict(args))
    agent = ReActAgent(action_maker=Actions(), tools=[tool], max_steps=2)
    result = await agent.run(user_input="start")
    assert result.status == AgentRunStatus.COMPLETED
    assert result.final_answer == "done" and len(result.steps) == 2


async def llm() -> None:
    from pkg import llm as models

    assert models.ChatCompletionsCapabilities("demo").name == "demo"
    assert "pkg.llm.openai_client" not in sys.modules
    missing("openai", lambda: models.OpenAIChatCompletionsClient)


async def embeddings() -> None:
    from pkg.embeddings import EmbedderProvider

    assert (
        EmbedderProvider.is_valid("openai_compatible")
        == EmbedderProvider.OPENAI_COMPATIBLE
    )


async def openai() -> None:
    import httpx2
    from openai import AsyncOpenAI, BadRequestError

    from pkg.llm import OpenAIChatCompletionsClient

    def handle(request: httpx2.Request) -> httpx2.Response:
        assert request.method == "POST" and request.url.path == "/v1/chat/completions"
        body = json.loads(request.content)
        assert body["model"] == "sample"
        if body["messages"][0]["content"] == "fail":
            return httpx2.Response(400, json={"error": {"message": "invalid"}})
        choice = {"index": 0, "message": {"role": "assistant", "content": "done"}}
        return httpx2.Response(200, json={"id": "demo", "choices": [choice]})

    url = "https://example.test/v1"
    transport = httpx2.AsyncClient(transport=httpx2.MockTransport(handle))
    async with AsyncOpenAI(base_url=url, api_key="test", http_client=transport) as sdk:
        async with OpenAIChatCompletionsClient(url, "sample", client=sdk) as client:
            result = await client.chat_completion(
                messages=[{"role": "user", "content": "ok"}]
            )
            assert result.choices[0].message.content == "done"
            try:
                await client.chat_completion(
                    messages=[{"role": "user", "content": "fail"}]
                )
            except BadRequestError as exc:
                assert exc.status_code == 400
            else:
                raise AssertionError("未传播 SDK 错误")
        assert not transport.is_closed
    assert transport.is_closed
    async with OpenAIChatCompletionsClient(url, "sample", api_key="test") as owned:
        assert not owned.client.is_closed()
    assert owned.client.is_closed()


async def embedder() -> None:
    import httpx2
    from openai import AsyncOpenAI

    from pkg.llm import OpenAIEmbeddingsClient

    def handle(request: httpx2.Request) -> httpx2.Response:
        assert request.url.path.endswith("/embeddings")
        assert json.loads(request.content)["input"] == ["test"]
        return httpx2.Response(200, json={"data": [{"index": 0, "embedding": [1.0]}]})

    transport = httpx2.AsyncClient(transport=httpx2.MockTransport(handle))
    async with AsyncOpenAI(api_key="test", http_client=transport) as sdk:
        async with OpenAIEmbeddingsClient(
            model="sample", dimension=1, client=sdk
        ) as client:
            assert await client.embed_text(text="test") == [1.0]
    assert transport.is_closed


async def storage() -> None:
    from pkg.oss import StorageType, get_storage_class

    assert not {"pkg.oss.aliyun", "pkg.oss.s3"}.intersection(sys.modules)
    missing("oss2", lambda: get_storage_class(StorageType.ALIYUN))
    missing("boto3", lambda: get_storage_class(StorageType.S3))


async def signed_url() -> None:
    from pkg.oss import BaseStorage, StorageType, get_storage_class

    session: BaseStorage

    if case == "s3":
        cls = get_storage_class(StorageType.S3)
        session = cls("sample", "test", "dummy", region="us-east-1")
        resource = session.client
    else:
        aliyun_cls = get_storage_class(StorageType.ALIYUN)
        session = aliyun_cls(
            bucket_name="sample",
            access_key="test",
            secret_key="dummy",
            region="cn-hangzhou",
        )
        resource = session.bucket.session.session
    with patch.object(resource, "close", wraps=resource.close) as close:
        try:
            url = urlparse(await session.generate_presigned_url("example.txt"))
            assert url.path.endswith("/example.txt") and "Signature" in url.query
        finally:
            await session.close()
        close.assert_called_once()


async def identity() -> None:
    from pkg.identity_provider import ExternalIdentityProfile, IdentityProviderRegistry

    assert ExternalIdentityProfile(open_id="sample").open_id == "sample"
    assert "wechat" in IdentityProviderRegistry.get_available_provider_types()
    assert "pkg.identity_provider.providers.wechat" not in sys.modules
    missing("pkg.http_client", lambda: IdentityProviderRegistry.create("wechat"))


async def missing_http() -> None:
    from pkg.identity_provider import IdentityProviderRegistry

    missing("httpx2", lambda: IdentityProviderRegistry.create("wechat"))


async def wechat() -> None:
    import httpx2

    from pkg.identity_provider import IdentityProviderRegistry, WeChatConfig
    from pkg.logger import init_logger

    def handle(request: httpx2.Request) -> httpx2.Response:
        params = request.url.params
        if request.url.path.endswith("/access_token"):
            assert params["secret"] == "marker-secret"
            if params["code"] == "marker-denied":
                return httpx2.Response(400, text="marker-secret")
            assert params["code"] == "marker-code"
            return httpx2.Response(200, json={"access_token": "marker-token"})
        assert params["access_token"] == "marker-token"
        if params["openid"] == "denied":
            return httpx2.Response(200, json={"errcode": 1, "errmsg": "marker-token"})
        assert params["openid"] == "sample"
        return httpx2.Response(200, json={"openid": "sample", "nickname": "user"})

    output = io.StringIO()
    with redirect_stderr(output):
        log = init_logger(enqueue=False)
    transport = httpx2.AsyncClient(transport=httpx2.MockTransport(handle))
    with patch("pkg.http_client.client.httpx2.AsyncClient", return_value=transport):
        provider = IdentityProviderRegistry.create(
            "wechat",
            config=WeChatConfig("test", "marker-secret"),
        )
    try:
        token = await provider.get_access_token("marker-code")
        profile = await provider.get_user_info(token["access_token"], "sample")
        assert profile.open_id == "sample" and profile.nickname == "user"
        for action in (
            lambda: provider.get_access_token("marker-denied"),
            lambda: provider.get_user_info("marker-token", "denied"),
        ):
            try:
                await action()
            except ValueError as exc:
                assert "marker-" not in str(exc)
            else:
                raise AssertionError("未传播微信调用失败")
    finally:
        await provider.close()
        log.remove()
    assert transport.is_closed
    assert "marker-" not in output.getvalue()


async def database() -> None:
    from sqlalchemy import text

    from pkg.database import new_async_engine, new_async_session_maker

    engine = new_async_engine(database_uri="sqlite+aiosqlite:///:memory:", echo=False)
    sessions = new_async_session_maker(engine)
    try:
        async with sessions.begin() as session:
            await session.execute(text("CREATE TABLE sample (n INTEGER)"))
            await session.execute(text("INSERT INTO sample VALUES (1)"))
        async with sessions() as session:
            await session.execute(text("INSERT INTO sample VALUES (2)"))
            assert await session.scalar(text("SELECT count(*) FROM sample")) == 2
            await session.rollback()
        async with sessions() as session:
            assert (await session.scalars(text("SELECT n FROM sample"))).all() == [1]
    finally:
        await engine.dispose()


async def logger() -> None:
    from pkg.logger import LogFormat, init_logger

    output = io.StringIO()
    with redirect_stderr(output):
        log = init_logger(log_format=LogFormat.JSON, enqueue=False)
        try:
            log.info("sample")
            await log.complete()
        finally:
            log.remove()
        log.info("after removal")
    messages = [
        json.loads(line)["record"]["message"] for line in output.getvalue().splitlines()
    ]
    assert messages.count("sample") == 1 and "after removal" not in messages


async def json_roundtrip() -> None:
    from pkg.toolkit.json import orjson_dumps, orjson_loads

    value = {"a": ["中文", 1, None]}
    assert orjson_loads(orjson_dumps(value)) == value


async def ids() -> None:
    from pkg.ids import uuid7_unique_id

    assert uuid7_unique_id().version == 7


async def proxy() -> None:
    from pkg.lazy_proxy import lazy_proxy

    assert lazy_proxy(lambda: "abc").upper() == "ABC"


async def context() -> None:
    from pkg.request_context import get_val, scoped_values

    with scoped_values(user_id=1):
        assert get_val("user_id") == 1
    assert get_val("user_id") is None


async def concurrency() -> None:
    from pkg.concurrency import anyio_run_in_thread

    assert await anyio_run_in_thread(str.upper, "abc") == "ABC"


async def files() -> None:
    from pkg.files import AnyioFile

    file = AnyioFile("sample.txt")
    await file.write("hello")
    assert await file.read() == "hello"


async def crypto() -> None:
    from pkg.crypter import AESCipher

    cipher = AESCipher(AESCipher.generate_key())
    assert cipher.decrypt(cipher.encrypt("sample")) == "sample"


async def types() -> None:
    from pydantic import BaseModel

    from pkg.smart_types import SmartInt

    class Model(BaseModel):
        number: SmartInt

    assert Model.model_validate({"number": "123"}).number == 123


async def response() -> None:
    from pkg.api_response import success_response

    assert success_response({"ok": True}).data == {"ok": True}


async def chars() -> None:
    from pkg.chars_matcher import default_chars_matcher, preload

    await preload()
    assert default_chars_matcher.resolve_text_to_pinyin("中") == "zhong"


async def tracing() -> None:
    from pkg.request_context import scoped_values
    from pkg.tracing import RequestContextIdGenerator

    with scoped_values(trace_id="a" * 32):
        assert RequestContextIdGenerator().generate_trace_id() == int("a" * 32, 16)


async def security() -> None:
    from pkg.security import Hasher

    hasher = Hasher(rounds=4)
    assert await hasher.verify("sample", await hasher.hash("sample"))


async def redis() -> None:
    from pkg.redis import RedisClient

    connection = AsyncMock()
    connection.get.return_value = b'{"n":1}'
    provider = Mock()
    provider.return_value.__aenter__ = AsyncMock(return_value=connection)
    provider.return_value.__aexit__ = AsyncMock(return_value=False)
    assert await RedisClient(provider).get_dict("sample") == {"n": 1}
    provider.return_value.__aexit__.assert_awaited_once()


async def scheduler() -> None:
    from pkg.logger import init_logger
    from pkg.scheduler import ApsSchedulerManager

    log = init_logger(enqueue=False, write_to_console=False)
    manager = ApsSchedulerManager()
    manager.start()
    try:
        assert manager.scheduler.running
    finally:
        await manager.shutdown()
        log.remove()
    await asyncio.sleep(0)
    assert not manager.scheduler.running


async def celery() -> None:
    from pkg.celery_queue.client import CeleryClient

    client = CeleryClient("sample", "memory://", task_default_queue="isolated")
    try:
        assert client.app.conf.task_default_queue == "isolated"
    finally:
        client.app.close()


async def grpc_channel() -> None:
    from pkg.logger import init_logger
    from pkg.toolkit.grpc import GrpcChannel

    log = init_logger(enqueue=False, write_to_console=False)
    owner = GrpcChannel("127.0.0.1", 1)
    try:
        first = owner.get_channel()
        assert owner.get_channel() is first
        await owner.close()
        assert owner.get_channel() is not first
    finally:
        await owner.close()
        log.remove()


async def http() -> None:
    from pkg.http_client import AsyncHttpClient

    async with AsyncHttpClient() as client:
        assert not client.client.is_closed
    assert client.client.is_closed


def observe(event: str, args: tuple[object, ...]) -> None:
    if event == "open" and isinstance(args[0], str):
        path = Path(args[0])
        if path.name in {".env", ".secrets"} or path.suffix == ".toml":
            if case == "config" and path in {
                Path.cwd() / "sample/configs/app.toml",
                Path.cwd() / "sample/.secrets",
            }:
                return
            violations.add(path.name)
            raise PermissionError("禁止读取应用配置")
    if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto"}:
        violations.add(event)
        raise PermissionError("禁止访问网络")


if __name__ == "__main__":
    case = sys.argv[1]
    isolated = sys.argv[2] == "1"
    violations: set[str] = set()
    sys.addaudithook(observe)
    optional = {"openai", "pymilvus", "oss2", "boto3", "httpx2"}
    selected = {
        "openai": {"openai", "httpx2"},
        "embedder": {"openai", "httpx2"},
        "milvus": {"pymilvus"},
        "aliyun": {"oss2"},
        "s3": {"boto3"},
        "wechat": {"httpx2"},
        "http": {"httpx2"},
    }
    forbidden = optional - selected.get(case, set())
    if isolated:
        for dependency in forbidden:
            assert find_spec(dependency) is None, dependency
    operation = {"s3": signed_url, "aliyun": signed_url, "json": json_roundtrip}.get(
        case
    )
    asyncio.run((operation or globals()[case])())
    assert not violations, violations
    assert not (forbidden | {"app", "examples", "tests"}).intersection(sys.modules)
