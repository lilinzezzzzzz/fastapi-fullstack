import asyncio
import json
import os
import threading
import time
from collections.abc import AsyncGenerator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from functools import partial
from typing import Any

import anyio
import pytest

from libs.concurrency import AnyioTaskHandler
from libs.logger import LogFormat, init_logger, shutdown_logger


async def async_job(duration: float, result: Any) -> Any:
    await anyio.sleep(duration)
    return result


async def async_job_error() -> None:
    await anyio.sleep(0.1)
    raise ValueError("Test Error")


def sync_job(duration: float, result: str) -> str:
    time.sleep(duration)
    return result


def sync_cpu_job(x: int, y: int) -> int:
    return x + y


def get_thread_id() -> int:
    return threading.get_ident()


def get_process_id() -> int:
    return os.getpid()


@asynccontextmanager
async def _manager_scope() -> AsyncGenerator[AnyioTaskHandler]:
    mgr = AnyioTaskHandler()
    mgr.max_queue = 100
    await mgr.start()
    try:
        yield mgr
    finally:
        await mgr.shutdown()


@pytest.fixture
def manager_scope() -> AbstractAsyncContextManager[AnyioTaskHandler]:
    return _manager_scope()


@pytest.mark.asyncio
async def test_shutdown_rejects_submission_waiting_for_lock(
    manager_scope: AbstractAsyncContextManager[AnyioTaskHandler],
) -> None:
    async with manager_scope as manager:
        started = asyncio.Event()

        async def job() -> None:
            pass

        async def submit() -> bool:
            started.set()
            return await manager.add_task("queued", coro_func=job)

        await manager._lock.acquire()
        pending = asyncio.create_task(submit())
        try:
            await started.wait()
            await manager.shutdown()
        finally:
            manager._lock.release()

        with pytest.raises(RuntimeError, match="shutting down"):
            await pending
        assert not manager.tasks


@pytest.mark.asyncio
class TestAnyioTaskManager:
    async def test_add_task_success(
        self,
        manager_scope: AbstractAsyncContextManager[AnyioTaskHandler],
    ) -> None:
        async with manager_scope as manager:
            result_box: dict[str, Any] = {"value": None}

            async def side_effect_job() -> None:
                await anyio.sleep(0.1)
                result_box["value"] = "done"

            await manager.add_task("task_1", coro_func=side_effect_job)

            status = await manager.get_task_status()
            assert "task_1" in status
            assert status["task_1"] is True

            for _ in range(20):
                status = await manager.get_task_status()
                if "task_1" not in status:
                    break
                await anyio.sleep(0.05)

            assert result_box["value"] == "done"
            assert "task_1" not in status

    async def test_add_task_duplicate(
        self,
        manager_scope: AbstractAsyncContextManager[AnyioTaskHandler],
    ) -> None:
        async with manager_scope as manager:

            async def long_job() -> None:
                await anyio.sleep(1)

            success1 = await manager.add_task("dup_task", coro_func=long_job)
            success2 = await manager.add_task("dup_task", coro_func=long_job)

            assert success1 is True
            assert success2 is False

    async def test_add_task_timeout(
        self,
        manager_scope: AbstractAsyncContextManager[AnyioTaskHandler],
    ) -> None:
        async with manager_scope as manager:
            await manager.add_task(
                "timeout_task",
                coro_func=async_job,
                args_tuple=(1.0, "res"),
                timeout=0.1,
            )

            info = manager.tasks["timeout_task"]
            for _ in range(20):
                if info.status != "running":
                    break
                await anyio.sleep(0.05)

            assert info.status == "timeout"
            assert isinstance(info.exception, TimeoutError)

    async def test_cancel_task(
        self,
        manager_scope: AbstractAsyncContextManager[AnyioTaskHandler],
    ) -> None:
        async with manager_scope as manager:

            async def forever_job() -> None:
                await anyio.sleep(10)

            await manager.add_task("cancel_me", coro_func=forever_job)
            await anyio.sleep(0.01)

            cancel_success = await manager.cancel_task("cancel_me")
            assert cancel_success is True

            task_removed = False
            for _ in range(20):
                status = await manager.get_task_status()
                if "cancel_me" not in status:
                    task_removed = True
                    break
                await anyio.sleep(0.05)

            assert task_removed is True, (
                "Task 'cancel_me' should be removed from tasks list"
            )

    async def test_gather_concurrency_success(
        self,
        manager_scope: AbstractAsyncContextManager[AnyioTaskHandler],
    ) -> None:
        async with manager_scope as manager:
            args = [(0.1, "1"), (0.1, "2"), (0.1, "3")]
            results = await manager.run_gather_with_concurrency(
                async_job, args, jitter=0
            )
            assert results == ["1", "2", "3"]

    async def test_gather_concurrency_partial_timeout(
        self,
        manager_scope: AbstractAsyncContextManager[AnyioTaskHandler],
    ) -> None:
        async with manager_scope as manager:
            args = [(0.1, "fast"), (1.0, "slow")]
            results = await manager.run_gather_with_concurrency(
                async_job, args, task_timeout=0.2, jitter=0
            )
            assert results[0] == "fast"
            assert results[1] is None

    async def test_gather_concurrency_global_timeout(
        self,
        manager_scope: AbstractAsyncContextManager[AnyioTaskHandler],
    ) -> None:
        async with manager_scope as manager:
            args = [(0.5, "A"), (0.5, "B")]
            results = await manager.run_gather_with_concurrency(
                async_job, args, global_timeout=0.2, jitter=0
            )
            assert results == [None, None]

    async def test_run_in_thread(
        self,
        manager_scope: AbstractAsyncContextManager[AnyioTaskHandler],
    ) -> None:
        async with manager_scope as manager:
            start_time = time.time()
            res = await manager.run_in_thread(sync_job, args_tuple=(0.2, "thread_res"))
            end_time = time.time()

            assert res == "thread_res"
            assert end_time - start_time >= 0.2

            main_thread = threading.get_ident()
            worker_thread = await manager.run_in_thread(get_thread_id)
            assert main_thread != worker_thread

    async def test_run_in_process(
        self,
        manager_scope: AbstractAsyncContextManager[AnyioTaskHandler],
    ) -> None:
        async with manager_scope as manager:
            res = await manager.run_in_process(sync_cpu_job, args_tuple=(5, 10))
            assert res == 15

            main_pid = os.getpid()
            worker_pid = await manager.run_in_process(get_process_id)
            assert main_pid != worker_pid

    async def test_run_in_threads_batch(
        self,
        manager_scope: AbstractAsyncContextManager[AnyioTaskHandler],
    ) -> None:
        async with manager_scope as manager:
            args_list = [(0.1, "t1"), (0.1, "t2")]
            results = await manager.run_in_threads(sync_job, args_tuple_list=args_list)
            assert results == ["t1", "t2"]

    async def test_run_in_processes_batch(
        self,
        manager_scope: AbstractAsyncContextManager[AnyioTaskHandler],
    ) -> None:
        async with manager_scope as manager:
            args_list = [(1, 1), (2, 2)]
            results = await manager.run_in_processes(
                sync_cpu_job, args_tuple_list=args_list
            )
            assert results == [2, 4]

    async def test_task_internal_exception(
        self,
        manager_scope: AbstractAsyncContextManager[AnyioTaskHandler],
    ) -> None:
        async with manager_scope as manager:
            await manager.add_task("error_task", coro_func=async_job_error)

            info = manager.tasks["error_task"]
            for _ in range(20):
                if info.status != "running":
                    break
                await anyio.sleep(0.05)

            assert info.status == "failed"
            assert isinstance(info.exception, ValueError)

    async def test_shutdown_with_running_tasks(
        self,
        manager_scope: AbstractAsyncContextManager[AnyioTaskHandler],
    ) -> None:
        async with manager_scope as manager:

            async def slow_task() -> None:
                try:
                    await anyio.sleep(2)
                except anyio.get_cancelled_exc_class():
                    pass

            await manager.add_task("closing_task", coro_func=slow_task)

            start_shutdown = time.time()
            await manager.shutdown()
            end_shutdown = time.time()

            assert end_shutdown - start_shutdown < 2.0


@pytest.mark.asyncio
async def test_failure_logging_preserves_original_task_error(
    manager_scope: AbstractAsyncContextManager[AnyioTaskHandler],
    capsys: pytest.CaptureFixture[str],
) -> None:
    init_logger(log_format=LogFormat.JSON, enqueue=False)
    error = ValueError("private-marker {detail}")
    started = asyncio.Event()

    async def fail() -> None:
        started.set()
        raise error

    async with manager_scope as manager:
        await manager.add_task("failed-task", coro_func=fail)
        info = manager.tasks["failed-task"]
        await asyncio.wait_for(started.wait(), timeout=2)
    assert info.status == "failed" and info.exception is error
    logs = capsys.readouterr().err
    assert "failed-task" in logs and "ValueError" in logs
    assert "private-marker" not in logs and "exc_info" not in logs
    entries = [json.loads(line)["record"]["extra"] for line in logs.splitlines()]
    failed = [e for e in entries if e.get("event") == "task.failed"]
    assert len(failed) == 1 and failed[0]["error_type"] == "ValueError"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("mode", "terminal"),
    [
        ("complete", "task.completed"),
        ("deadline", "task.timed_out"),
        ("inner_timeout", "task.failed"),
        ("cancel", "task.cancelled"),
    ],
)
async def test_task_events_distinguish_deadlines_and_cancellation(
    manager_scope: AbstractAsyncContextManager[AnyioTaskHandler],
    capsys: pytest.CaptureFixture[str],
    mode: str,
    terminal: str,
) -> None:
    init_logger(log_format=LogFormat.JSON, enqueue=True)
    entered = asyncio.Event()
    task_id = "task-{literal}"

    async def execute() -> str:
        entered.set()
        if mode == "inner_timeout":
            raise TimeoutError("private-marker")
        if mode != "complete":
            await anyio.sleep_forever()
        return "private-result"

    async with manager_scope as manager:
        with anyio.fail_after(3):
            timeout = 0.05 if mode == "deadline" else 1.0
            await manager.add_task(task_id, coro_func=execute, timeout=timeout)
            await entered.wait()
            if mode == "cancel":
                assert await manager.cancel_task(task_id)
            while task_id in manager.tasks:
                await anyio.sleep(0)
    await shutdown_logger()
    logs = capsys.readouterr().err
    assert "private-" not in logs
    records = [json.loads(line)["record"] for line in logs.splitlines()]
    tasks = [r for r in records if r["extra"].get("task_name") == "execute"]
    assert [r["extra"]["event"] for r in tasks] == ["task.started", terminal]
    assert all(
        r["extra"]["task_id"] == task_id and task_id in r["message"] for r in tasks
    )
    assert tasks[0]["extra"]["queue_wait_ms"] >= 0
    end = tasks[1]["extra"]
    assert isinstance(end["elapsed_ms"], float) and end["elapsed_ms"] >= 0
    if mode == "deadline":
        assert end["timeout_seconds"] == timeout
    if mode == "inner_timeout":
        assert end["error_type"] == "TimeoutError"
        assert "timeout_seconds" not in end


@pytest.mark.asyncio
async def test_batch_events_do_not_mix_task_fields(
    capsys: pytest.CaptureFixture[str],
) -> None:
    init_logger(level="DEBUG", log_format=LogFormat.JSON, enqueue=False)
    manager = AnyioTaskHandler()
    ready = asyncio.Event()

    async def compute(index: int) -> str:
        if index == 0:
            await ready.wait()
            raise TimeoutError("private-marker")
        ready.set()
        return "ok"

    results = await manager.run_gather_with_concurrency(
        compute, [(0,), (1,)], task_timeout=2, jitter=0
    )
    assert results == [None, "ok"]
    logs = capsys.readouterr().err
    assert "private-marker" not in logs
    records = [json.loads(line)["record"]["extra"] for line in logs.splitlines()]
    for index, expected in enumerate(
        ("task.batch_item.failed", "task.batch_item.completed")
    ):
        items = [r for r in records if r.get("task_index") == index]
        assert [r["event"] for r in items] == ["task.batch_item.started", expected]
        assert all(
            r["task_name"] == "compute" and r["backend"] == "async" for r in items
        )


@pytest.mark.asyncio
async def test_task_text_keeps_task_identity_and_hides_extra(
    manager_scope: AbstractAsyncContextManager[AnyioTaskHandler],
    capsys: pytest.CaptureFixture[str],
) -> None:
    init_logger(enqueue=False)
    done = asyncio.Event()

    async def notify() -> None:
        done.set()

    async with manager_scope as manager:
        await manager.add_task("item-{id}", coro_func=notify)
        await asyncio.wait_for(done.wait(), timeout=2)
    logs = capsys.readouterr().err
    assert "Task notify [item-{id}] started." in logs
    assert "Task notify [item-{id}] completed in " in logs
    assert "task.completed" not in logs and "queue_wait_ms" not in logs


@pytest.mark.asyncio
@pytest.mark.parametrize("log_format", [LogFormat.TEXT, LogFormat.JSON])
async def test_callable_name_never_formats_business_object(
    log_format: LogFormat, capsys: pytest.CaptureFixture[str]
) -> None:
    class ReportTask:
        def __repr__(self) -> str:
            raise AssertionError("must not render task contents")

        def __call__(self) -> None:
            raise ValueError("private-marker")

    job = ReportTask()
    manager = AnyioTaskHandler()
    assert manager.get_coro_func_name(job) == "ReportTask"
    assert manager.get_coro_func_name(partial(job)) == "ReportTask"
    assert manager.get_coro_func_name(job.__call__) == "ReportTask.__call__"
    assert manager.get_coro_func_name(partial(sync_job, 0)) == "sync_job"
    init_logger(level="WARNING", log_format=log_format, enqueue=False)
    with pytest.raises(ValueError, match="private-marker"):
        await manager.run_in_thread(job)
    logs = capsys.readouterr().err
    assert "ReportTask" in logs and "private-marker" not in logs
    if log_format == LogFormat.JSON:
        assert json.loads(logs)["record"]["extra"]["task_name"] == "ReportTask"


@pytest.mark.asyncio
@pytest.mark.parametrize("backend", ["thread", "process"])
async def test_batch_requires_initialized_logger(backend: str) -> None:
    manager = AnyioTaskHandler()
    run = manager.run_in_threads if backend == "thread" else manager.run_in_processes
    init_logger(console_enabled=False)
    await shutdown_logger()
    with pytest.raises(ExceptionGroup) as caught:
        await run(str.upper, args_tuple_list=[("one",), ("two",)])
    assert all(
        isinstance(e, RuntimeError) and "not initialized" in str(e)
        for e in caught.value.exceptions
    )
    init_logger(console_enabled=False)
    assert await run(str.upper, args_tuple_list=[("one",), (1,)]) == ["ONE", None]
