from unittest.mock import Mock

import pytest
from redis import Redis
from redis.exceptions import ConnectionError, OutOfMemoryError, TimeoutError

from backend.bootstrap.config import RedisSettings
from backend.bootstrap.redis import build_redis
from backend.infra.redis.cache import RedisCache
from backend.services.cache import CacheUnavailable


def test_redis_configuration_applies_timeouts_and_uses_binary_responses(monkeypatch):
    monkeypatch.setenv("REDIS_URL", "redis://:test%25password@example.test:6380/2")
    monkeypatch.setenv("REDIS_CONNECT_TIMEOUT", "0.5")
    monkeypatch.setenv("REDIS_SOCKET_TIMEOUT", "1.25")

    settings = RedisSettings.from_env()
    with build_redis(settings) as client:
        options = client.connection_pool.connection_kwargs
        assert options["password"] == "test%password"
        assert options["db"] == 2
        assert options["socket_connect_timeout"] == 0.5
        assert options["socket_timeout"] == 1.25
        assert options["decode_responses"] is False
        assert options["retry"].get_retries() == 0
    assert "test%25password" not in repr(settings)


@pytest.mark.parametrize("value", ["", "0", "-1", "nan", "inf", "invalid"])
def test_rejects_unbounded_or_invalid_socket_timeout(monkeypatch, value):
    monkeypatch.setenv("REDIS_URL", "redis://redis/0")
    monkeypatch.setenv("REDIS_SOCKET_TIMEOUT", value)
    with pytest.raises(ValueError, match="REDIS_SOCKET_TIMEOUT"):
        RedisSettings.from_env()


@pytest.mark.parametrize(
    "url",
    [
        "not-a-url",
        "redis://:secret@redis:bad/0",
        "redis://:secret@redis/0?socket_timeout=0",
    ],
)
def test_rejects_invalid_redis_url_without_exposing_it(url):
    with pytest.raises(ValueError, match="REDIS_URL") as error:
        RedisSettings(url)
    assert url not in str(error.value)
    assert "secret" not in str(error.value)


@pytest.mark.parametrize("ttl", [0, -1, 1.5, True])
def test_cache_rejects_invalid_ttl_without_writing(ttl):
    client = Mock(spec=Redis)
    with pytest.raises(ValueError, match="TTL"):
        RedisCache(client).set("key", b"value", ttl_seconds=ttl)
    client.set.assert_not_called()


def test_cache_set_attaches_expiry_in_the_same_command():
    client = Mock(spec=Redis)
    RedisCache(client).set("key", b"value", ttl_seconds=3)
    client.set.assert_called_once_with("fishing:v1:key", b"value", ex=3)


@pytest.mark.parametrize(
    ("command", "args", "kwargs", "error_type"),
    [
        ("get", ("key",), {}, TimeoutError),
        ("set", ("key", b"value"), {"ttl_seconds": 3}, OutOfMemoryError),
        ("delete", ("key",), {}, ConnectionError),
    ],
)
def test_cache_reports_backend_errors_instead_of_a_miss(
    command, args, kwargs, error_type
):
    client = Mock(spec=Redis)
    getattr(client, command).side_effect = error_type("private connection details")
    cache = RedisCache(client)

    with pytest.raises(CacheUnavailable) as error:
        getattr(cache, command)(*args, **kwargs)
    assert str(error.value) == "Cache temporarily unavailable."
    getattr(client, command).assert_called_once()
