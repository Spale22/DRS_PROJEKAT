import multiprocessing
import os
import time
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from rq import Worker
from rq.exceptions import NoSuchJobError
from rq.job import Job
from rq.results import Result
from rq.serializers import JSONSerializer
from rq.worker import DequeueStrategy

from backend.bootstrap.config import JobSettings, RedisSettings, WeatherSettings
from backend.bootstrap.jobs import JOB_HANDLERS, JobHandler
from backend.bootstrap.redis import build_redis
from backend.bootstrap.weather_jobs import build_weather_cache
from backend.infra.persistence.models import Location
from backend.infra.redis.cache import RedisCache
from backend.infra.redis.jobs import RqJobQueue, rq_queue
from backend.infra.redis.keys import redis_key
from backend.infra.redis.weather_breaker import RedisBreakerStore
from backend.services.cache import CacheUnavailable
from backend.services.job_queue import JobState, QueueName
from backend.services.weather_breaker import BreakerState, WeatherProviderError
from backend.services.weather_cache import WeatherCacheState, weather_key
from backend.services.weather_job import WeatherJobError
from backend.services.weather_provider import DailyWeather, WeatherDay, WeatherForecast
from backend.services.weather_serialization import deserialize_forecast
from backend.worker.__main__ import build_dispatcher


REVISION = 2
# Includes spawn/import startup as well as the controlled provider call.
WEATHER_CHILD_TIMEOUT = 10


class ControlledWeatherProvider:
    def __init__(self, cache, location_id):
        self._cache = cache
        self._location_id = location_id

    def get_forecast(self, latitude, longitude):
        assert (latitude, longitude) == (44.8, 20.4)
        self._cache.set(
            f"test:weather:{self._location_id}:provider_pid",
            str(os.getpid()).encode(),
            ttl_seconds=60,
        )
        scenario = self._cache.get(f"test:weather:{self._location_id}:scenario")
        if scenario == b"failure":
            raise WeatherProviderError("Controlled provider failure.")
        if scenario == b"timeout":
            time.sleep(30)
        assert scenario in (b"success", b"pointer-after", b"pointer-replaced")
        now = datetime.now(timezone.utc)
        weather = DailyWeather(20, 15, 25, 15, 180, 1000, 4)
        days = tuple(
            WeatherDay(now.date() + timedelta(days=i), 24, 24, weather)
            for i in range(5)
        )
        return WeatherForecast(now, "UTC", days)


def _run_with_controlled_provider(resources, location_id, revision, reserved_id):
    # This runs in the spawned child, which imports the production registration.
    handler = JOB_HANDLERS[QueueName.WEATHER]
    provider = ControlledWeatherProvider(resources.cache, location_id)
    scenario = resources.cache.get(f"test:weather:{location_id}:scenario")
    original_get = RedisCache.get
    pointer_checks = 0

    def get_with_pointer_error(cache, key):
        nonlocal pointer_checks
        if key == weather_key(location_id, revision, "job"):
            pointer_checks += 1
            fail_at = {
                b"pointer-before": 1,
                b"pointer-after": 2,
                b"pointer-replaced": 2,
            }.get(scenario)
            if pointer_checks == fail_at:
                assert RedisBreakerStore(resources.redis).read().failures == 0
                if scenario == b"pointer-replaced":
                    resources.cache.set(key, b"new-reservation", ttl_seconds=120)
                raise CacheUnavailable()
        return original_get(cache, key)

    with (
        patch(
            "backend.bootstrap.weather_jobs.OpenMeteoWeatherProvider",
            return_value=provider,
        ) as factory,
        patch.object(RedisCache, "get", get_with_pointer_error),
    ):
        try:
            handler.run(resources, location_id, revision, reserved_id)
        except WeatherJobError:
            resources.cache.set(
                f"test:weather:{location_id}:ownership_error", b"1", ttl_seconds=120
            )
            raise
        factory.assert_called_once_with(connect_timeout=1.5, read_timeout=4.0)


def _dispatch_weather_probe():
    production_handler = JOB_HANDLERS[QueueName.WEATHER]
    JOB_HANDLERS[QueueName.WEATHER] = JobHandler(
        _run_with_controlled_provider, production_handler.on_failure
    )
    os.environ["RQ_WEATHER_CHILD_TIMEOUT"] = str(WEATHER_CHILD_TIMEOUT)
    with build_redis(RedisSettings.from_env()) as redis:
        build_dispatcher(redis).work(
            burst=True, dequeue_strategy=DequeueStrategy.ROUND_ROBIN
        )


@pytest.fixture
def rq_redis(user_database, monkeypatch):
    redis_url = os.environ.get("TEST_REDIS_URL")
    if not redis_url:
        pytest.skip("Set TEST_REDIS_URL to disposable Redis.")
    for name, value in {
        "REDIS_URL": redis_url,
        "DATABASE_URL": user_database.engine.url.render_as_string(hide_password=False),
        "WEATHER_CONNECT_TIMEOUT": "1.5",
        "WEATHER_READ_TIMEOUT": "4",
        "WEATHER_FRESH_TTL": "120",
        "WEATHER_STALE_TTL": "360",
        "BREAKER_FAILURE_THRESHOLD": "3",
        "BREAKER_OPEN_SECONDS": "60",
    }.items():
        monkeypatch.setenv(name, value)
    with build_redis(RedisSettings.from_env()) as redis:
        assert not Worker.all(connection=redis), "Use Redis without a live RQ worker."
        assert all(rq_queue(name, redis).count == 0 for name in QueueName)
        assert not list(redis.scan_iter(match=redis_key("weather:*"))), (
            "Use empty disposable weather Redis state."
        )
        yield redis


def test_weather_cache_and_job_service_through_dispatcher(user_database, rq_redis):
    breaker_key = redis_key("weather:breaker")
    cache = build_weather_cache(
        rq_redis, WeatherSettings.from_env(), JobSettings.from_env()
    )
    queue = rq_queue(QueueName.WEATHER, rq_redis)
    cases = (
        ("success", b"success", JobState.FINISHED),
        ("outdated revision", b"failure", JobState.FINISHED),
        ("pointer before", b"pointer-before", JobState.FAILED),
        ("pointer after", b"pointer-after", JobState.FAILED),
        ("pointer replaced", b"pointer-replaced", JobState.FAILED),
        ("child timeout", b"timeout", JobState.FAILED),
        ("provider failure", b"failure", JobState.FAILED),
        ("provider failure", b"failure", JobState.FAILED),
        ("provider failure", b"failure", JobState.FAILED),
        ("open breaker", b"success", JobState.FAILED),
    )
    with user_database.sessions.begin() as session:
        locations = [
            Location(
                name=case,
                latitude=44.8,
                longitude=20.4,
                weather_revision=REVISION,
                water_type="river",
                recommended_season="spring",
                recommended_time_of_day="morning",
                duration_minutes=60,
                difficulty="beginner",
                recommended_fisher_count=1,
                equipment_bait="Bait",
                technique_steps="Cast",
            )
            for case, *_ in cases
        ]
        session.add_all(locations)
        session.flush()
        location_ids = [location.id for location in locations]

    dispatcher = multiprocessing.get_context("spawn").Process(
        target=_dispatch_weather_probe
    )
    jobs = []
    stale_deadlines = {}
    redis_keys = [breaker_key]
    try:
        for location_id, (case, scenario, status) in zip(location_ids, cases):
            scenario_key = redis_key(f"test:weather:{location_id}:scenario")
            pid_key = redis_key(f"test:weather:{location_id}:provider_pid")
            fresh, last_good, pointer, retry, lock = (
                redis_key(weather_key(location_id, REVISION, suffix))
                for suffix in ("fresh", "last_good", "job", "retry_after", "lock")
            )
            redis_keys.extend(
                (
                    scenario_key,
                    pid_key,
                    fresh,
                    last_good,
                    pointer,
                    retry,
                    lock,
                    redis_key(f"test:weather:{location_id}:ownership_error"),
                )
            )
            rq_redis.set(scenario_key, scenario, ex=180)
            if status == JobState.FAILED:
                rq_redis.set(last_good, b"previous forecast", ex=180)
                stale_deadlines[last_good] = rq_redis.pexpiretime(last_good)
            pending = cache.reserve_refresh(location_id, REVISION)
            assert pending.job_id is not None
            jobs.append(
                (
                    pending.job_id,
                    case,
                    location_id,
                    status,
                    pid_key,
                    fresh,
                    last_good,
                    retry,
                )
            )
            assert cache.reserve_refresh(location_id, REVISION) == pending
            if case == "outdated revision":
                with user_database.sessions.begin() as session:
                    location = session.get(Location, location_id)
                    location.latitude = 45
                    location.weather_revision += 1
        assert queue.count == len(cases)

        dispatcher.start()
        # Check short-lived retry state as each job completes, rather than after
        # every subsequent child has also spawned and finished.
        deadline = time.monotonic() + len(cases) * WEATHER_CHILD_TIMEOUT + 10
        adapter = RqJobQueue(rq_redis, settings=JobSettings())
        for job_id, case, location_id, status, pid_key, fresh, last_good, retry in jobs:
            while adapter.status(job_id) not in (JobState.FINISHED, JobState.FAILED):
                assert dispatcher.exitcode in (None, 0), (
                    f"Dispatcher failed before {case} completed."
                )
                assert time.monotonic() < deadline, (
                    f"Dispatcher did not finish {case} in time."
                )
                time.sleep(0.05)
            assert adapter.status(job_id) == status, case
            if case.startswith("pointer "):
                assert (
                    rq_redis.get(
                        redis_key(f"test:weather:{location_id}:ownership_error")
                    )
                    == b"1"
                )
            forecast = cache.snapshot(location_id, REVISION)
            assert not forecast.refresh_pending
            provider_pid = rq_redis.get(pid_key)
            if case == "success":
                job = Job.fetch(job_id, connection=rq_redis, serializer=JSONSerializer)
                child_pid = job.return_value()["child_pid"]
                assert len({os.getpid(), dispatcher.pid, child_pid}) == 3
                assert provider_pid == str(child_pid).encode()
                assert forecast.state == WeatherCacheState.FRESH
                assert len(deserialize_forecast(forecast.payload).days) == 5
                assert rq_redis.get(last_good) == forecast.payload
                assert 0 < rq_redis.ttl(fresh) <= 120
                assert 120 < rq_redis.ttl(last_good) <= 360
            elif case == "outdated revision":
                assert provider_pid is None
                assert forecast.state == WeatherCacheState.UNAVAILABLE
                assert not rq_redis.exists(retry)
            else:
                assert forecast.state == WeatherCacheState.STALE
                assert forecast.payload == b"previous forecast"
                assert 0 < rq_redis.ttl(last_good) <= 180
                assert rq_redis.pexpiretime(last_good) == stale_deadlines[last_good]
                if case == "pointer replaced":
                    assert not rq_redis.exists(retry)
                    assert (
                        rq_redis.get(
                            redis_key(weather_key(location_id, REVISION, "job"))
                        )
                        == b"new-reservation"
                    )
                    assert provider_pid is not None
                else:
                    assert 0 < rq_redis.ttl(retry) <= 30
                if case == "pointer before":
                    assert provider_pid is None
                elif case == "child timeout":
                    assert provider_pid is not None
                    with pytest.raises(ProcessLookupError):
                        os.kill(int(provider_pid), 0)
                elif case == "open breaker":
                    assert provider_pid is None
                else:
                    assert provider_pid is not None
        dispatcher.join(max(0, deadline - time.monotonic()))
        assert dispatcher.exitcode == 0
        breaker = RedisBreakerStore(rq_redis).read()
        assert (breaker.state, breaker.failures) == (BreakerState.OPEN, 3)
    finally:
        if dispatcher.pid is not None and dispatcher.is_alive():
            dispatcher.join(8)
            if dispatcher.is_alive():
                dispatcher.kill()
                dispatcher.join(2)
        dispatcher.close()
        for job_id, *_ in jobs:
            queue.remove(job_id)
            try:
                job = Job.fetch(job_id, connection=rq_redis, serializer=JSONSerializer)
            except NoSuchJobError:
                continue
            job.delete()
            rq_redis.delete(Result.get_key(job_id))
        rq_redis.delete(*redis_keys)
