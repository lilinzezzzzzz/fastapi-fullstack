# 独立 API 演示

在 [app.py](app.py) 注册分组，在 [routes.py](routes.py) 定义业务接口。核心入口不会挂载这些路由。

## 启动

在后端工程根目录准备依赖、配置与服务：

- 执行 `uv sync --locked`。
- 按[后端说明](../../README.md)在 `examples/api/` 从模板创建 `configs/app.toml` 和 `.secrets`。
- 使用独立 PostgreSQL 空库和 Redis，按下方命令初始化核心结构；启用 tracing 时还需准备配置中的 OTLP Receiver。
  demo app 的 lifespan 与常规 app 相同，不提供绕过资源初始化的模式。

使用独立的本机端口启动：

```bash
uv run --locked alembic -c examples/api/alembic.ini upgrade head
uv run --locked uvicorn examples.api.app:create_demo_app --factory --lifespan on --host 127.0.0.1 --port 8001 \
  --log-config entrypoints/uvicorn_logging.json --no-access-log
```

示例沿用[核心日志策略](../../../docs/logging/log_rotation.md#uvicorn-日志接入)，默认关闭 Uvicorn 访问日志。
默认仅绑定 loopback；文档入口沿用 `[app]` 的开关与路径配置，与 `debug` 独立。
默认启用 `app.docs_enabled` 时可访问 `/docs`。示例请求：

```bash
curl -X POST http://127.0.0.1:8001/v1/public/test/test_validation_error \
  -H 'Content-Type: application/json' \
  -d '{"name":"demo","age":20,"email":"demo@example.com"}'
```

有效参数返回原有成功信封；非法参数、应用错误和意外错误仍由共享异常处理链转换。启动成功及本地请求
不代表 tracing 已持久化，也不代表外部服务集成已验收。

## 受保护接口

先通过本应用的 `POST /v1/auth/register` 或 `POST /v1/auth/login` 建立会话，使用
`Authorization: Bearer <token>` 请求 `GET /v1/user/hello-world`。有效会话返回业务码 20000，
沿用原接口的空数据成功信封。缺失、过期或已登出的令牌返回 40001。
`/v1/public/user/hello-world` 不存在，访问匿名演示不会建立登录状态。

## 其他请求

- 匿名校验请求的 age 为 17 时返回业务码 40006，字段越界时返回 40000。
- `GET /v1/internal/demo/ping` 由内部签名分组保护。仅 Token、缺签和错误签名均返回 40002。
  合成签名与验证方法见[真实 HTTP 测试](tests/test_live_http.py)。
- `curl -N http://127.0.0.1:8001/v1/public/test/events` 可观察 started、八次心跳和唯一的 done。客户端提前关闭时释放生成器。
