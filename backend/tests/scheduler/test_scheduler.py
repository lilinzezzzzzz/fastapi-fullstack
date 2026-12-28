import json

import pytest
from apscheduler.triggers.cron import CronTrigger

from libs.logger import LogFormat, init_logger
from libs.scheduler import ApsSchedulerManager


def test_register_cron_accepts_cron_fields_before_start() -> None:
    init_logger(file_enabled=False, console_enabled=False)
    manager = ApsSchedulerManager()

    def job() -> None:
        return None

    job_id = manager.register_cron(job, minute="*/15", second=0)

    assert job_id == "job"
    assert len(manager._pending_jobs) == 1
    _, _, kwargs = manager._pending_jobs[0]
    assert isinstance(kwargs["trigger"], CronTrigger)


def test_job_changes_are_not_logged(capsys: pytest.CaptureFixture[str]) -> None:
    init_logger(log_format=LogFormat.JSON, enqueue=False)
    manager = ApsSchedulerManager()

    def job(value: str) -> None:
        pass

    manager._scheduler.add_job(job, id="sample", args=["initial"])
    manager.modify_job("sample", args=["private-marker"])
    assert manager._scheduler.get_job("sample").args == ["private-marker"]
    logs = capsys.readouterr().err
    assert "Modified job: id=sample" in logs and "private-marker" not in logs
    extra = json.loads(logs.splitlines()[-1])["record"]["extra"]
    assert extra["event"] == "scheduler.job.modified"
    assert extra["job_id"] == "sample"
    assert extra["field_count"] == 1


@pytest.mark.asyncio
async def test_job_events_keep_identity_across_state_changes(
    capsys: pytest.CaptureFixture[str],
) -> None:
    init_logger(log_format=LogFormat.JSON, enqueue=False)
    manager = ApsSchedulerManager()
    job_id = "sample-{literal}"

    def job() -> None:
        pass

    manager.register_cron(job, job_id=job_id, hour=4, minute=3)
    manager.start()
    try:
        manager.pause_job(job_id)
        manager.resume_job(job_id)
        manager.remove_job(job_id)
    finally:
        await manager.shutdown()
    records = [
        json.loads(line)["record"] for line in capsys.readouterr().err.splitlines()
    ]
    jobs = [r for r in records if r["extra"].get("job_id") == job_id]
    assert [r["extra"]["event"] for r in jobs] == [
        "scheduler.job.pending",
        "scheduler.job.added",
        "scheduler.job.paused",
        "scheduler.job.resumed",
        "scheduler.job.removed",
    ]
    assert all(job_id in r["message"] for r in jobs)
