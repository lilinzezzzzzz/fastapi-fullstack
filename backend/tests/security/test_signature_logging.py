import json
import time

import pytest

from libs.logger import LogFormat, init_logger
from libs.security import SignatureAuthHandler


@pytest.mark.parametrize("log_format", [LogFormat.JSON, LogFormat.TEXT])
def test_failed_verification_omits_signature_inputs(
    capsys: pytest.CaptureFixture[str], log_format: LogFormat
) -> None:
    init_logger(log_format=log_format, enqueue=False)
    handler = SignatureAuthHandler(secret_key="synthetic")
    assert not handler.verify(
        "private-signature", str(int(time.time())), "private-nonce"
    )
    assert not handler.verify(None, "private-time", None)
    logs = capsys.readouterr().err
    assert "Signature check failed" in logs and "Timestamp check failed" in logs
    assert "private-" not in logs
    if log_format == LogFormat.JSON:
        events = [
            json.loads(line)["record"]["extra"].get("event")
            for line in logs.splitlines()
        ]
        assert "auth.signature.rejected" in events
        assert "auth.timestamp.rejected" in events
