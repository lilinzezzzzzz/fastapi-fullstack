import json
from unittest.mock import MagicMock

import pytest

from libs.celery_queue import lifecycle
from libs.logger import LogFormat, init_logger


def test_worker_hook_logs_omit_exception_contents(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # 使用隔离信号，避免将测试回调注册到实际 Worker。
    signals = MagicMock()
    monkeypatch.setattr(lifecycle, "signals", signals)
    init_logger(log_format=LogFormat.JSON, enqueue=False)
    error = RuntimeError("private-marker")

    def fail() -> None:
        raise error

    lifecycle.register_worker_hooks(fail, fail)
    startup = signals.worker_process_init.connect.return_value.call_args.args[0]
    shutdown = signals.worker_process_shutdown.connect.return_value.call_args.args[0]
    with pytest.raises(RuntimeError) as caught:
        startup()
    assert caught.value is error
    shutdown()
    logs = capsys.readouterr().err
    assert "private-marker" not in logs
    entries = [json.loads(line)["record"]["extra"] for line in logs.splitlines()]
    assert [e["event"] for e in entries if e.get("error_type") == "RuntimeError"] == [
        "worker.startup.failed",
        "worker.shutdown.failed",
    ]
