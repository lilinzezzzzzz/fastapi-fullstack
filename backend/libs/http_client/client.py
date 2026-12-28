import time
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from types import TracebackType
from typing import Any

import anyio
import httpx2

from libs.logger import logger


def _successful_status(status: int | None) -> bool:
    return status is not None and 200 <= status < 300


class _RequestLog:
    """同一次出站请求共享目标和方法。计时覆盖流式响应的消费过程。"""

    def __init__(self, method: str, host: str, *, stream: bool) -> None:
        # 在请求异常转换边界外解析日志代理，避免把未初始化误报成网络故障。
        self._log = logger.bind(method=method, host=host, stream=stream)
        self._target = f"{method} host={host}"
        self.status_code: int | None = None

    def __enter__(self) -> "_RequestLog":
        self._started = time.perf_counter()
        self._log.info(
            "HTTP request started: {}", self._target, event="http.client.started"
        )
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        status = self.status_code
        if isinstance(exc, httpx2.HTTPStatusError) and status is None:
            status = exc.response.status_code
        if isinstance(exc, (anyio.get_cancelled_exc_class(), GeneratorExit)):
            event = "http.client.cancelled"
        elif exc is not None or not _successful_status(status):
            event = "http.client.failed"
        else:
            event = "http.client.completed"
        self._log.log(
            "WARNING" if event == "http.client.failed" else "INFO",
            "{event}: {} status={status_code} elapsed={elapsed_ms:.2f}ms",
            self._target,
            event=event,
            status_code=status,
            error_type=exc_type.__name__ if exc_type else None,
            elapsed_ms=round((time.perf_counter() - self._started) * 1000, 2),
        )


@dataclass
class RequestResult:
    status_code: int | None = None
    response: httpx2.Response | None = None
    error: str | None = None
    _json: Any = field(init=False, default=None)

    @property
    def success(self) -> bool:
        return self.error is None and _successful_status(self.status_code)

    def json(self) -> Any:
        if self._json is not None:
            return self._json

        if not self.response:
            return {}

        try:
            self._json = self.response.json()
            return self._json
        except Exception as e:
            raise RuntimeError(f"Failed to parse JSON: {e}") from e


class AsyncHttpClient:
    """
    基于 httpx2 封装的单例/长连接客户端。
    """

    def __init__(
        self,
        base_url: str = "",
        timeout: int = 60,
        headers: dict[str, str] | None = None,
        verify: bool = True,
    ):
        self.timeout = timeout
        self.default_headers = headers or {"Content-Type": "application/json"}
        self.client = httpx2.AsyncClient(
            base_url=base_url,
            timeout=timeout,
            headers=self.default_headers,
            verify=verify,
        )

    def _log_host(self, url: str) -> str:
        """按 HTTPX2 的相对地址规则选取主机，解析失败时仍由请求本身报告错误。"""
        try:
            target = httpx2.URL(url)
            if target.is_relative_url:
                target = self.client.base_url
            return target.host or "<relative>"
        except httpx2.InvalidURL, ValueError:
            return "<invalid>"

    @staticmethod
    def _get_error_message(response: httpx2.Response) -> str:
        """统一获取错误响应的消息"""
        try:
            return response.text
        except Exception as e:
            return f"Failed to get response.text, status_code={response.status_code}, error={e}"

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.close()

    async def close(self):
        await self.client.aclose()

    @asynccontextmanager
    async def _stream_context(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        timeout: int | None = None,
    ) -> AsyncGenerator[httpx2.Response]:
        req_timeout = timeout or self.timeout
        method = method.upper()

        request_log = _RequestLog(method, self._log_host(url), stream=True)
        try:
            with request_log:
                async with self.client.stream(
                    method,
                    url,
                    params=params,
                    headers=headers,
                    timeout=req_timeout,
                ) as response:
                    request_log.status_code = response.status_code
                    response.raise_for_status()
                    yield response

        except httpx2.HTTPStatusError as exc:
            raise RuntimeError(
                f"Stream HTTPStatusError, status_code={exc.response.status_code}, error={exc}"
            ) from exc
        except Exception as exc:
            raise RuntimeError(f"Stream Unexpected Error, error={exc}") from exc

    async def _request(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        data: dict[str, Any] | str | None = None,
        json: dict[str, Any] | None = None,
        files: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        timeout: int | None = None,
    ) -> RequestResult:
        url = url.strip()
        req_headers = headers or {}
        request_method = method.upper()
        request_log = _RequestLog(request_method, self._log_host(url), stream=False)
        try:
            with request_log:
                response = await self.client.request(
                    method=request_method,
                    url=url,
                    params=params,
                    content=data if isinstance(data, str) else None,
                    data=None if isinstance(data, str) else data,
                    json=json,
                    files=files,
                    headers=req_headers,
                    timeout=timeout or self.timeout,
                )
                request_log.status_code = response.status_code
                err_msg = (
                    self._get_error_message(response) if response.is_error else None
                )

            return RequestResult(
                status_code=response.status_code, response=response, error=err_msg
            )

        except httpx2.HTTPStatusError as exc:
            return RequestResult(
                status_code=exc.response.status_code,
                response=exc.response,
                error=f"HTTPStatusError: error={exc}",
            )
        except httpx2.RequestError as exc:
            return RequestResult(status_code=0, error=f"RequestError, error={exc}")
        except Exception as exc:
            return RequestResult(
                status_code=500, error=f"Unexpected Error, error={exc}"
            )

    async def get(self, url: str, **kwargs) -> RequestResult:
        return await self._request("GET", url, **kwargs)

    async def post(self, url: str, **kwargs) -> RequestResult:
        return await self._request("POST", url, **kwargs)

    async def put(self, url: str, **kwargs) -> RequestResult:
        return await self._request("PUT", url, **kwargs)

    async def delete(self, url: str, **kwargs) -> RequestResult:
        return await self._request("DELETE", url, **kwargs)

    async def download_file(
        self,
        url: str,
        *,
        save_path: str,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        timeout: int | None = None,
        chunk_size: int = 1024 * 64,
        on_progress: Callable[[int, int | None], None] | None = None,
    ) -> tuple[bool, str]:
        """
        使用封装后的流式上下文下载文件。
        """
        start_time = time.perf_counter()

        try:
            async with self._stream_context(
                method="GET", url=url, params=params, headers=headers, timeout=timeout
            ) as response:
                total_size = response.headers.get("Content-Length")
                total_size = int(total_size) if total_size else None

                # 使用 anyio.Path 创建父目录
                save_path_obj = anyio.Path(save_path)
                parent_dir = save_path_obj.parent
                if parent_dir:
                    await parent_dir.mkdir(parents=True, exist_ok=True)

                downloaded = 0
                async with await save_path_obj.open("wb") as f:
                    async for chunk in response.aiter_bytes(chunk_size):
                        await f.write(chunk)
                        downloaded += len(chunk)
                        if on_progress:
                            on_progress(downloaded, total_size)

            logger.info(
                "Download complete: size={size_bytes} bytes | cost={elapsed_ms:.2f}ms",
                event="http.download.completed",
                host=self._log_host(url),
                size_bytes=downloaded,
                elapsed_ms=round((time.perf_counter() - start_time) * 1000, 2),
            )
            return True, ""

        except Exception as exc:
            return False, f"Download File, error={exc}"

    async def stream_request(
        self,
        method: str,
        url: str,
        chunk_size: int = 1024,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        timeout: int | None = None,
    ) -> AsyncGenerator[bytes]:
        """
        通用流式请求
        """
        async with self._stream_context(
            method=method, url=url, params=params, headers=headers, timeout=timeout
        ) as response:
            async for chunk in response.aiter_bytes(chunk_size):
                yield chunk
