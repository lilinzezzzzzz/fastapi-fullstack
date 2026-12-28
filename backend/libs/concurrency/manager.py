import random
import time
from collections.abc import Awaitable, Callable, Sequence
from contextlib import suppress
from dataclasses import dataclass
from functools import partial
from math import inf
from threading import Lock
from typing import TYPE_CHECKING, Any, Literal

import anyio
from anyio import (
    CancelScope,
    CapacityLimiter,
    create_task_group,
    fail_after,
    get_cancelled_exc_class,
    move_on_after,
)
from anyio.abc import TaskGroup
from anyio.from_thread import run_sync as run_on_event_loop

from libs.concurrency._names import get_callable_name
from libs.concurrency.limits import (
    ANYIO_TASK_MANAGER_MAX_QUEUE,
    DEFAULT_TIMEOUT,
    GLOBAL_MAX_DEFAULT,
    PROCESS_MAX_DEFAULT,
    THREAD_MAX_DEFAULT,
)
from libs.concurrency.offload import anyio_run_in_process, anyio_run_in_thread
from libs.logger import logger

if TYPE_CHECKING:
    from loguru import Logger


def _elapsed_ms(started: float | None) -> float | None:
    """等待并发额度时就被取消的任务尚未开始执行。"""
    return None if started is None else round((time.perf_counter() - started) * 1000, 2)


def _log_task_failure(
    log: "Logger",
    label: str,
    exc: BaseException,
    *,
    event_prefix: Literal["task", "task.batch_item", "task.offload"],
    deadline: CancelScope | None,
    timeout: float | None,
    started: float | None,
) -> None:
    """只有本次期限触发并捕获取消时，才把 TimeoutError 计入管理器超时。"""
    elapsed_ms = _elapsed_ms(started)
    if (
        isinstance(exc, TimeoutError)
        and deadline is not None
        and deadline.cancelled_caught
    ):
        log.error(
            "{} timed out after {timeout_seconds}s.",
            label,
            event=f"{event_prefix}.timed_out",
            timeout_seconds=timeout,
            elapsed_ms=elapsed_ms,
            error_type=type(exc).__name__,
        )
    else:
        log.error(
            "{} failed, type={error_type}",
            label,
            event=f"{event_prefix}.failed",
            error_type=type(exc).__name__,
            elapsed_ms=elapsed_ms,
        )


@dataclass
class TaskInfo:
    """进程内 AnyIO 后台任务的运行态信息。"""

    task_id: str
    name: str
    scope: CancelScope
    status: str = "running"  # running | completed | failed | cancelled | timeout
    result: Any = None
    exception: BaseException | None = None


class AnyioTaskHandler:
    """管理进程内 AnyIO 后台任务、并发限制和同步函数 offload。"""

    def __init__(self) -> None:
        self._global_limiter = CapacityLimiter(GLOBAL_MAX_DEFAULT)
        self._thread_limiter = CapacityLimiter(THREAD_MAX_DEFAULT)
        # 实际线程额度由工作函数持有；等待者取消不能提前归还它。
        self._thread_wait_limiter = CapacityLimiter(inf)
        self._process_limiter = CapacityLimiter(PROCESS_MAX_DEFAULT)

        self._tg: TaskGroup | None = None
        self._tg_started = False
        self._accepting = False
        self._lock = anyio.Lock()
        self.tasks: dict[str, TaskInfo] = {}
        self.max_queue = ANYIO_TASK_MANAGER_MAX_QUEUE
        self.default_timeout = DEFAULT_TIMEOUT

    async def start(self) -> None:
        """启动持久运行的 AnyIO TaskGroup。"""
        if self._tg_started:
            return
        self._tg = await create_task_group().__aenter__()
        self._tg_started = True
        self._accepting = True
        logger.info("AsyncTaskManagerAnyIO started.")

    async def shutdown(self) -> None:
        """停止接收新任务并等待子任务退出；必须由调用 start() 的同一任务执行。"""
        logger.warning("Shutting down AsyncTaskManagerAnyIO...")
        self._accepting = False

        # 任务表只在同一事件循环中修改；同步快照不会交错，也不会在退出前被取消。
        for info in list(self.tasks.values()):
            info.scope.cancel()

        if self._tg_started and self._tg is not None:
            task_group = self._tg
            try:
                await task_group.__aexit__(None, None, None)
            finally:
                self._tg = None
                self._tg_started = False
        logger.info("AsyncTaskManagerAnyIO stopped.")

    @staticmethod
    def get_coro_func_name(func: Callable[..., Any]) -> str:
        """返回协程或同步函数的可读名称。"""
        return get_callable_name(func)

    async def _run_task_inner(
        self,
        info: TaskInfo,
        coro_func: Callable[..., Awaitable[Any]],
        args_tuple: tuple[Any, ...],
        kwargs_dict: dict[str, Any],
        timeout: float | None,
    ) -> None:
        task_id = info.task_id
        log = logger.bind(task_id=task_id, task_name=info.name)
        # 已绑定的字段不会自动进入 TEXT。把标签作为参数传入，避免任务 ID 中的花括号被解释。
        label = f"Task {info.name} [{task_id}]"
        queued = time.perf_counter()
        started: float | None = None
        deadline: CancelScope | None = None

        try:
            with info.scope:
                async with self._global_limiter:
                    started = time.perf_counter()
                    log.info(
                        "{} started.",
                        label,
                        event="task.started",
                        queue_wait_ms=round((started - queued) * 1000, 2),
                    )
                    if timeout and timeout > 0:
                        with fail_after(timeout) as deadline:
                            result = await coro_func(*args_tuple, **kwargs_dict)
                    else:
                        result = await coro_func(*args_tuple, **kwargs_dict)

                    info.status = "completed"
                    info.result = result
                    log.info(
                        "{} completed in {elapsed_ms}ms.",
                        label,
                        event="task.completed",
                        elapsed_ms=_elapsed_ms(started),
                    )
            # 自己的 CancelScope 会吞掉本作用域发起的取消。
            if info.scope.cancelled_caught:
                info.status = "cancelled"
        except get_cancelled_exc_class():
            info.status = "cancelled"
            raise
        except BaseException as exc:
            info.exception = exc
            # 保持 TaskInfo 原有状态约定，日志单独区分超时来源。
            info.status = "timeout" if isinstance(exc, TimeoutError) else "failed"
            _log_task_failure(
                log,
                label,
                exc,
                event_prefix="task",
                deadline=deadline,
                timeout=timeout,
                started=started,
            )
        finally:
            with anyio.CancelScope(shield=True):
                async with self._lock:
                    self.tasks.pop(task_id, None)
            if info.status == "cancelled":
                log.info(
                    "{} cancelled.",
                    label,
                    event="task.cancelled",
                    elapsed_ms=_elapsed_ms(started),
                )

    async def _execute_sync(
        self,
        sync_func: Callable[..., Any],
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        timeout: float | None,
        cancellable: bool,
        backend: Literal["thread", "process"],
        *,
        task_index: int | None = None,
    ) -> Any:
        task_name = self.get_coro_func_name(sync_func)
        prefix = "task.offload" if task_index is None else "task.batch_item"
        label = (
            f"Task {task_name} in {backend}"
            if task_index is None
            else f"{backend}-{task_index} ({task_name})"
        )
        log = logger.bind(task_name=task_name, backend=backend, task_index=task_index)
        log.info("{} started.", label, event=f"{prefix}.started")
        started = time.perf_counter()
        deadline: CancelScope | None = None
        try:
            bound = partial(sync_func, *args, **kwargs)
            wait_timeout = timeout if timeout is not None and timeout > 0 else None
            # 线程的外部取消保护不能屏蔽本次期限，进程的取消仍由进程卸载方法控制。
            with fail_after(
                wait_timeout, shield=backend == "thread" and not cancellable
            ) as deadline:
                if backend == "thread":
                    result = await self._run_thread_with_capacity(bound)
                else:
                    result = await anyio_run_in_process(
                        bound, cancellable=cancellable, limiter=self._process_limiter
                    )
        except get_cancelled_exc_class():
            log.debug("{} cancelled.", label, event=f"{prefix}.cancelled")
            raise
        except Exception as exc:
            _log_task_failure(
                log,
                label,
                exc,
                event_prefix=prefix,
                deadline=deadline,
                timeout=timeout,
                started=started,
            )
            if task_index is not None:
                # 仅已记录的单项执行失败转换为占位值。日志初始化等错误继续向外传播。
                return None
            raise

        log.info(
            "{} completed in {elapsed_ms}ms.",
            label,
            event=f"{prefix}.completed",
            elapsed_ms=_elapsed_ms(started),
        )
        return result

    async def _run_thread_with_capacity(self, func: Callable[[], Any]) -> Any:
        """即使等待者超时，仍将额度保留到实际工作结束。"""
        borrower = object()
        await self._thread_limiter.acquire_on_behalf_of(borrower)
        state_lock = Lock()
        started = False
        cancelled_before_start = False

        def run() -> Any:
            nonlocal started
            with state_lock:
                if cancelled_before_start:
                    return None
                started = True
            try:
                return func()
            finally:
                # 事件循环已退出时，绑定该循环的额度也不再被使用。
                with suppress(anyio.RunFinishedError):
                    run_on_event_loop(
                        self._thread_limiter.release_on_behalf_of,
                        borrower,
                    )

        try:
            return await anyio_run_in_thread(
                run,
                abandon_on_cancel=True,
                limiter=self._thread_wait_limiter,
            )
        except BaseException:
            with state_lock:
                release_capacity = not started
                if release_capacity:
                    # 已排入线程队列但尚未启动的工作也不能在超时后执行。
                    cancelled_before_start = True
            if release_capacity:
                self._thread_limiter.release_on_behalf_of(borrower)
            raise

    async def add_task(
        self,
        task_id: str | int,
        *,
        coro_func: Callable[..., Awaitable[Any]],
        args_tuple: tuple[Any, ...] = (),
        kwargs_dict: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> bool:
        """添加后台协程任务。"""
        if not self._accepting:
            raise RuntimeError(
                "AsyncTaskManagerAnyIO is shutting down, not accepting new tasks."
            )
        if not self._tg_started or self._tg is None:
            raise RuntimeError(
                "AsyncTaskManagerAnyIO is not started. Call await start() first."
            )

        task_id = str(task_id)
        kwargs_dict = kwargs_dict or {}
        coro_name = self.get_coro_func_name(coro_func)

        async with self._lock:
            task_group = self._tg
            if not self._accepting or task_group is None:
                raise RuntimeError(
                    "AsyncTaskManagerAnyIO is shutting down, not accepting new tasks."
                )
            if len(self.tasks) >= self.max_queue:
                logger.error(
                    "Queue overflow: {queue_size}/{queue_limit}",
                    event="task.queue.full",
                    queue_size=len(self.tasks),
                    queue_limit=self.max_queue,
                )
                raise RuntimeError(f"Queue overflow: {self.max_queue}")

            if task_id in self.tasks:
                logger.warning(
                    "Task {task_id} already exists.",
                    event="task.duplicate",
                    task_id=task_id,
                )
                return False

            scope = CancelScope()
            info = TaskInfo(task_id=task_id, name=coro_name, scope=scope)
            self.tasks[task_id] = info

            task_group.start_soon(
                self._run_task_inner, info, coro_func, args_tuple, kwargs_dict, timeout
            )
        return True

    async def cancel_task(self, task_id: str) -> bool:
        """取消指定后台任务。"""
        async with self._lock:
            info = self.tasks.get(task_id)
            if info:
                info.scope.cancel()
                logger.info(
                    "Triggered cancellation for Task {task_id}.",
                    event="task.cancel_requested",
                    task_id=task_id,
                )
                return True
            logger.warning(
                "Task {task_id} not found for cancellation.",
                event="task.cancel_not_found",
                task_id=task_id,
            )
            return False

    async def get_task_status(self) -> dict[str, bool]:
        """返回当前仍在任务表内的任务运行状态。"""
        async with self._lock:
            return {tid: (ti.status == "running") for tid, ti in self.tasks.items()}

    async def run_gather_with_concurrency(
        self,
        coro_func: Callable[..., Awaitable[Any]],
        args_tuple_list: list[tuple[Any, ...]],
        task_timeout: float | None = None,
        global_timeout: float | None = None,
        jitter: float | None = 3.0,
    ) -> list[Any]:
        """按全局并发限制批量执行协程函数。"""
        coro_name = self.get_coro_func_name(coro_func)
        results: list[Any] = [None] * len(args_tuple_list)

        async def _worker(index: int, args: tuple[Any, ...]) -> None:
            if jitter and jitter > 0:
                await anyio.sleep(random.uniform(0, jitter))

            async with self._global_limiter:
                log = logger.bind(
                    task_name=coro_name, task_index=index, backend="async"
                )
                label = f"Task-{index} ({coro_name})"
                deadline: CancelScope | None = None
                log.debug("{} started.", label, event="task.batch_item.started")
                started = time.perf_counter()
                try:
                    if task_timeout and task_timeout > 0:
                        with fail_after(task_timeout) as deadline:
                            res = await coro_func(*args)
                    else:
                        res = await coro_func(*args)
                    results[index] = res
                    log.debug(
                        "{} completed in {elapsed_ms}ms.",
                        label,
                        event="task.batch_item.completed",
                        elapsed_ms=_elapsed_ms(started),
                    )
                except get_cancelled_exc_class():
                    log.debug("{} cancelled.", label, event="task.batch_item.cancelled")
                    raise
                except Exception as exc:
                    _log_task_failure(
                        log,
                        label,
                        exc,
                        event_prefix="task.batch_item",
                        deadline=deadline,
                        timeout=task_timeout,
                        started=started,
                    )
                    results[index] = None

        try:
            with move_on_after(global_timeout) as scope:
                async with create_task_group() as tg:
                    for i, args_tuple in enumerate(args_tuple_list):
                        tg.start_soon(_worker, i, args_tuple)

            if scope.cancelled_caught:
                logger.warning(
                    "Batch task ({task_name}) hit global timeout {timeout_seconds}s.",
                    event="task.batch.timed_out",
                    task_name=coro_name,
                    timeout_seconds=global_timeout,
                )
        except Exception as e:
            logger.error(
                "Batch task ({task_name}) unexpected error, type={error_type}",
                event="task.batch.failed",
                task_name=coro_name,
                error_type=type(e).__name__,
            )

        return results

    async def run_in_thread(
        self,
        sync_func: Callable[..., Any],
        *,
        args_tuple: tuple[Any, ...] | None = None,
        kwargs_dict: dict[str, Any] | None = None,
        timeout: float | None = None,
        cancellable: bool = False,
    ) -> Any:
        """在线程中执行同步函数，正数 timeout 限制额度排队与执行的等待时间。

        None 或非正数表示不设本次期限。超时抛 TimeoutError，与 cancellable 无关。
        cancellable=False 屏蔽外部 AnyIO 取消；True 允许取消等待并向上传播。
        超时或取消都不能终止已开始的线程；线程继续占用额度直至完成，其结果被丢弃。
        """
        return await self._execute_sync(
            sync_func,
            args_tuple or (),
            kwargs_dict or {},
            timeout,
            cancellable,
            "thread",
        )

    async def run_in_process(
        self,
        sync_func: Callable[..., Any],
        *,
        args_tuple: tuple[Any, ...] | None = None,
        kwargs_dict: dict[str, Any] | None = None,
        timeout: float | None = None,
        cancellable: bool = False,
    ) -> Any:
        """在子进程中执行同步函数。"""
        return await self._execute_sync(
            sync_func,
            args_tuple or (),
            kwargs_dict or {},
            timeout,
            cancellable,
            "process",
        )

    async def run_in_threads(
        self,
        sync_func: Callable[..., Any],
        *,
        args_tuple_list: list[tuple[Any, ...]] | None = None,
        kwargs_dict_list: list[dict[str, Any]] | None = None,
        timeout: float | None = None,
        cancellable: bool = False,
    ) -> list[Any]:
        """按输入顺序返回线程任务结果，单项超时或普通异常对应 None。

        每项取得全局额度后，timeout 开始覆盖线程额度排队和执行等待。
        超时与取消语义同 run_in_thread；外部取消向上传播，不返回部分成功列表。
        """
        return await self._run_batch_sync(
            sync_func, args_tuple_list, kwargs_dict_list, timeout, cancellable, "thread"
        )

    async def run_in_processes(
        self,
        sync_func: Callable[..., Any],
        *,
        args_tuple_list: list[tuple[Any, ...]] | None = None,
        kwargs_dict_list: list[dict[str, Any]] | None = None,
        timeout: float | None = None,
        cancellable: bool = False,
    ) -> list[Any]:
        """在子进程中批量执行同步函数。"""
        return await self._run_batch_sync(
            sync_func,
            args_tuple_list,
            kwargs_dict_list,
            timeout,
            cancellable,
            "process",
        )

    async def _run_batch_sync(
        self,
        sync_func: Callable[..., Any],
        args_list: list[tuple[Any, ...]] | None,
        kwargs_list: list[dict[str, Any]] | None,
        timeout: float | None,
        cancellable: bool,
        backend: Literal["thread", "process"],
    ) -> list[Any]:
        resolved_args: list[tuple[Any, ...]] = (
            args_list if args_list is not None else []
        )
        resolved_kwargs: Sequence[dict[str, Any] | None]
        if kwargs_list is None:
            resolved_kwargs = [None] * len(resolved_args)
        else:
            resolved_kwargs = kwargs_list

        if len(resolved_kwargs) != len(resolved_args):
            raise ValueError("args and kwargs lists must be same length")

        results: list[Any] = [None] * len(resolved_args)

        async def _worker(
            idx: int, a: tuple[Any, ...], k: dict[str, Any] | None
        ) -> None:
            async with self._global_limiter:
                results[idx] = await self._execute_sync(
                    sync_func,
                    a or (),
                    k or {},
                    timeout,
                    cancellable,
                    backend,
                    task_index=idx,
                )

        async with create_task_group() as tg:
            for i, (args, kwargs) in enumerate(
                zip(resolved_args, resolved_kwargs, strict=False)
            ):
                tg.start_soon(_worker, i, args, kwargs)

        return results
