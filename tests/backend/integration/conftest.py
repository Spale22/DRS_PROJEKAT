import os

import pytest
from rq import Worker

from backend.bootstrap.config import RedisSettings
from backend.bootstrap.redis import build_redis
from backend.infra.redis.jobs import rq_queue
from backend.services.job_queue import QueueName


@pytest.fixture
def rq_redis(monkeypatch):
    url = os.environ.get("TEST_REDIS_URL")
    if not url:
        pytest.skip("Set TEST_REDIS_URL to a disposable Redis instance.")
    monkeypatch.setenv("REDIS_URL", url)
    monkeypatch.setenv(
        "DATABASE_URL",
        os.environ.get(
            "TEST_DATABASE_URL", "mysql+mysqlconnector://test@localhost/fishing_test"
        ),
    )
    with build_redis(RedisSettings.from_env()) as redis:
        assert not Worker.all(connection=redis), "Use Redis without a live RQ worker."
        assert all(rq_queue(name, redis).count == 0 for name in QueueName)
        yield redis
