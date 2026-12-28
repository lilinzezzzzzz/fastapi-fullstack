#!/bin/sh
# 每个容器一个 Uvicorn Worker，额外的容量由容器副本提供。
set -eu

cd "$(dirname "$0")/.."

unset WEB_CONCURRENCY UVICORN_WORKERS UVICORN_RELOAD UVICORN_LIFESPAN UVICORN_ENV_FILE
for arg in "$@"; do
  case "$arg" in
    --workers|--workers=*|--reload|--reload=*|--lifespan|--lifespan=*|--env-file|--env-file=*|--log-config|--log-config=*)
      echo "Worker count, lifespan, logging and configuration sources are fixed by the API container entrypoint." >&2
      exit 2
      ;;
  esac
done

exec python -m uvicorn entrypoints.api:app \
  --workers 1 --lifespan on \
  --timeout-graceful-shutdown 30 \
  --host 0.0.0.0 \
  --port 8000 \
  --loop uvloop \
  --http httptools \
  --log-config entrypoints/uvicorn_logging.json \
  --no-access-log \
  "$@"
