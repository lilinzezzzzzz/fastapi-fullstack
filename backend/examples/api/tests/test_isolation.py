import pytest


def test_example_fixture_overrides_untrusted_service_targets() -> None:
    import tomllib

    from examples.api.tests.support import isolated_config

    data = """
[db]
host="external.invalid"
[redis]
port=6379
host="external.invalid"
db=10
[otel]
tracing_enabled = false
[log]
write_to_file = false
"""
    isolated = tomllib.loads(isolated_config(data, 31234, 32345))
    assert isolated["db"]["host"] == "127.0.0.1"
    assert isolated["db"]["port"] == 31234
    assert isolated["redis"] == {
        "host": "127.0.0.1",
        "port": 32345,
        "db": 0,
        "connect_timeout_seconds": 2,
        "socket_timeout_seconds": 3,
    }

    replica = data.replace(
        "[redis]", '[db.read_replica]\nhost="external.invalid"\n[redis]'
    )
    with pytest.raises(ValueError, match="Unsafe"):
        isolated_config(replica, 31234, 32345)
