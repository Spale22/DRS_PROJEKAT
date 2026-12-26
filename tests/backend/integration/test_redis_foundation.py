import os
import time
from uuid import uuid4

import pytest

from backend.bootstrap.config import JobSettings, RedisSettings
from backend.bootstrap.redis import build_redis
from backend.infra.redis.cache import RedisCache
from backend.infra.redis.keys import redis_key
from backend.services.report_pdf import PDF_MAX_BYTES, ReportPdfStore


@pytest.fixture
def redis_client():
    url = os.environ.get("TEST_REDIS_URL")
    if not url:
        pytest.skip("Set TEST_REDIS_URL to a disposable Redis instance.")
    with build_redis(RedisSettings(url)) as client:
        yield client


@pytest.fixture
def cache_key(redis_client):
    key = f"test:cache:{uuid4().hex}"
    try:
        yield key
    finally:
        redis_client.delete(redis_key(key))


def test_binary_cache_uses_namespaced_keys_and_expires(redis_client, cache_key):
    cache = RedisCache(redis_client)
    assert cache.get(cache_key) is None

    cache.set(cache_key, b"\x00\xff", ttl_seconds=30)
    assert cache.get(cache_key) == b"\x00\xff"
    assert redis_client.get(f"fishing:v1:{cache_key}") == b"\x00\xff"
    assert redis_client.get(cache_key) is None
    assert 0 < redis_client.pttl(redis_key(cache_key)) <= 30_000

    cache.set(cache_key, b"", ttl_seconds=1)
    assert cache.get(cache_key) == b""
    deadline = time.monotonic() + 3
    while cache.get(cache_key) is not None and time.monotonic() < deadline:
        time.sleep(0.05)
    assert cache.get(cache_key) is None


def test_delete_reports_whether_key_existed(redis_client, cache_key):
    cache = RedisCache(redis_client)
    cache.set(cache_key, b"value", ttl_seconds=30)
    assert cache.delete(cache_key) is True
    assert cache.delete(cache_key) is False
    assert cache.get(cache_key) is None


def test_redis_uses_noeviction(redis_client):
    assert redis_client.config_get("maxmemory-policy") == {
        "maxmemory-policy": "noeviction"
    }


def test_report_pdf_storage_enforces_size_and_expires(redis_client):
    job_id = uuid4().hex
    key = redis_key(f"pdf:{job_id}")
    store = ReportPdfStore(RedisCache(redis_client), JobSettings().status_ttl)
    pdf = b"\x00\xff" * (PDF_MAX_BYTES // 2)
    try:
        assert store.get(job_id) is None
        store.save(job_id, pdf)
        assert store.get(job_id) == pdf
        assert redis_client.get(key) == pdf
        assert 590_000 < redis_client.pttl(key) <= 600_000

        for invalid_pdf in (b"", pdf + b"x"):
            with pytest.raises(ValueError):
                store.save(job_id, invalid_pdf)
        assert store.get(job_id) == pdf

        assert redis_client.pexpire(key, 0)
        assert store.get(job_id) is None
    finally:
        redis_client.delete(key)
