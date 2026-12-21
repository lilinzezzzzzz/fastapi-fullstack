FROM python:3.14.6-slim-trixie AS builder

# 基础环境变量
ENV TZ=Etc/UTC \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONIOENCODING=utf-8

WORKDIR /app

# 安装 uv
COPY --from=ghcr.io/astral-sh/uv:0.12.3 /uv /uvx /bin/

# uv 虚拟环境配置
# UV_INDEX_URL: 使用阿里云 PyPI 镜像源加速包下载
# UV_COMPILE_BYTECODE: 编译字节码加快启动速度
# UV_LINK_MODE: copy 模式更适合容器环境（避免硬链接问题）
ENV VIRTUAL_ENV=/app/.venv \
    PATH="/app/.venv/bin:$PATH" \
    UV_INDEX_URL=https://mirrors.aliyun.com/pypi/simple \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

COPY pyproject.toml uv.lock ./

# 安装依赖
# 此时 VIRTUAL_ENV 已经生效，uv 会自动把包安装到 /app/.venv 中
RUN uv sync --locked --no-cache --no-default-groups

FROM python:3.14.6-slim-trixie AS runtime
LABEL io.fastapi-fullstack.application="core"

# 基础环境变量
ENV TZ=Etc/UTC \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONIOENCODING=utf-8 \
    VIRTUAL_ENV=/app/.venv \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

RUN groupadd --system --gid 10001 app && useradd --system --uid 10001 --gid app --home-dir /app --shell /usr/sbin/nologin app

COPY --from=builder --chown=app:app /app/.venv /app/.venv
# 只打包运行时文件。configs 下的环境配置和凭据在启动时只读挂载。
COPY --chown=app:app app/ ./app/
COPY --chown=app:app libs/ ./libs/
COPY --chown=app:app entrypoints/ ./entrypoints/
COPY --chown=app:app migrations/ ./migrations/
COPY --chown=app:app alembic.ini ./
RUN mkdir -p /app/configs

USER 10001:10001

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD ["python", "-c", "import http.client; c = http.client.HTTPConnection('127.0.0.1', 8000, timeout=4); c.request('GET', '/health/ready'); raise SystemExit(c.getresponse().status != 200)"]

# 启动命令由 compose.yaml 的 api.command 提供，镜像本身不声明默认命令。
