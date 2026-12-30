from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from redis import Redis
from redis.exceptions import (
    ConnectionError as RedisConnectionError,
    LockNotOwnedError,
    ResponseError,
)
from redis.lock import Lock

from backend.bootstrap.config import DEFAULT_WEATHER_CACHE
from backend.infra.redis.keys import redis_key
from backend.infra.redis.weather_cache import (
    RedisWeatherForecastWriter,
    RedisWeatherLockStore,
)
from backend.services import weather_cache as weather_cache_module
from backend.services.cache import CacheUnavailable
from backend.services.job_queue import (
    JobQueue,
    JobState,
    QueueFull,
    QueueName,
    QueueUnavailable,
)
from backend.services.weather_cache import (
    WeatherCacheService,
    WeatherCacheState,
    WeatherForecastWriter,
    weather_key,
)


def key(suffix, location_id=1, revision=2):
    return weather_key(location_id, revision, suffix)


class MemoryCache:
    def __init__(self):
        self.data = {}
        self.ttls = {}

    def get(self, key):
        return self.data.get(key)

    def set(self, key, value, *, ttl_seconds):
        self.data[key] = value
        self.ttls[key] = ttl_seconds

    def delete(self, key):
        self.ttls.pop(key, None)
        return self.data.pop(key, None) is not None


class MemoryLease:
    def __init__(self, store, lock_key, token):
        self.store = store
        self.lock_key = lock_key
        self.token = token

    def owns(self):
        return self.store.tokens.get(self.lock_key) == self.token

    def reserve_job(
        self,
        pointer_key,
        fresh_key,
        retry_key,
        expected_pointer,
        job_id,
        *,
        ttl_seconds,
        min_remaining_ms,
    ):
        self.store.before_reserve()
        cache = self.store.cache
        if (
            not self.owns()
            or self.store.remaining_ms < min_remaining_ms
            or cache.get(fresh_key) is not None
            or cache.get(retry_key) is not None
            or cache.get(pointer_key) != expected_pointer
        ):
            return False
        cache.set(pointer_key, job_id.encode("ascii"), ttl_seconds=ttl_seconds)
        self.store.after_reserve()
        return True

    def can_enqueue(
        self, pointer_key, fresh_key, retry_key, job_id, *, min_remaining_ms
    ):
        cache = self.store.cache
        return (
            self.owns()
            and self.store.remaining_ms >= min_remaining_ms
            and cache.get(pointer_key) == job_id.encode("ascii")
            and cache.get(fresh_key) is None
            and cache.get(retry_key) is None
        )

    def discard_job(self, pointer_key, job_id):
        if self.owns() and self.store.cache.get(pointer_key) == job_id.encode("ascii"):
            return self.store.cache.delete(pointer_key)
        return False

    def release(self):
        if not self.owns():
            return False
        del self.store.tokens[self.lock_key]
        return True


class MemoryLocks:
    def __init__(self, cache):
        self.cache = cache
        self.tokens = {}
        self.remaining_ms = 10000
        self.acquisitions = 0
        self.before_reserve = Mock()
        self.after_reserve = Mock()

    def acquire(self, lock_key, token, ttl_seconds):
        assert ttl_seconds == 10
        self.acquisitions += 1
        if lock_key in self.tokens:
            return None
        self.tokens[lock_key] = token
        return MemoryLease(self, lock_key, token)


@pytest.fixture
def weather():
    cache = MemoryCache()
    locks = MemoryLocks(cache)
    jobs = Mock(spec=JobQueue)
    states = {}

    def enqueue(queue, *args, job_id):
        assert queue == QueueName.WEATHER
        assert args == (1, 2, job_id)
        states[job_id] = JobState.QUEUED
        return job_id

    jobs.enqueue.side_effect = enqueue
    jobs.status.side_effect = states.get

    def store_forecast(
        fresh_key, last_good_key, payload, pointer_key, job_id, *, fresh_ttl_seconds, last_good_ttl_seconds
    ):
        if cache.get(pointer_key) != job_id.encode("ascii"):
            return False
        cache.data.update({fresh_key: payload, last_good_key: payload})
        cache.ttls.update(
            {fresh_key: fresh_ttl_seconds, last_good_key: last_good_ttl_seconds}
        )
        return True

    writer = Mock(spec=WeatherForecastWriter)
    writer.store.side_effect = store_forecast

    def mark_failure(pointer_key, retry_key, job_id, *, ttl_seconds):
        if cache.get(pointer_key) != job_id.encode("ascii"):
            return False
        cache.set(retry_key, b"1", ttl_seconds=ttl_seconds)
        return True

    writer.mark_failure_if_current.side_effect = mark_failure
    return SimpleNamespace(
        cache=cache,
        locks=locks,
        jobs=jobs,
        states=states,
        writer=writer,
        service=WeatherCacheService(cache, locks, jobs, writer, DEFAULT_WEATHER_CACHE),
    )


def test_fresh_cache_takes_priority_and_does_not_enqueue(weather):
    weather.cache.data.update({key("fresh"): b"fresh", key("last_good"): b"old"})
    assert weather.service.snapshot(1, 2).payload == b"fresh"

    result = weather.service.reserve_refresh(1, 2)

    assert result.state == WeatherCacheState.FRESH
    assert result.payload == b"fresh"
    assert not result.refresh_pending
    assert weather.locks.acquisitions == 0
    weather.jobs.status.assert_not_called()
    weather.jobs.enqueue.assert_not_called()


@pytest.mark.parametrize("state", [JobState.QUEUED, JobState.STARTED])
@pytest.mark.parametrize("stale", [None, b"stale"])
def test_active_job_returns_stale_if_available_otherwise_pending(weather, state, stale):
    weather.cache.data[key("job")] = b"job-1"
    if stale is not None:
        weather.cache.data[key("last_good")] = stale
    weather.states["job-1"] = state

    for result in (
        weather.service.snapshot(1, 2),
        weather.service.reserve_refresh(1, 2),
    ):
        assert result.state == (
            WeatherCacheState.STALE if stale is not None else WeatherCacheState.PENDING
        )
        assert result.payload == stale
        assert result.job_id == "job-1"
        assert result.refresh_pending
    weather.jobs.enqueue.assert_not_called()


def test_stale_without_an_active_job_does_not_request_polling(weather):
    weather.cache.data.update({key("last_good"): b"stale", key("job"): b"done"})
    weather.states["done"] = JobState.FINISHED

    result = weather.service.snapshot(1, 2)

    assert result.state == WeatherCacheState.STALE
    assert result.payload == b"stale"
    assert not result.refresh_pending
    assert result.job_id is None


def test_store_success_sets_fresh_and_last_good_ttls(weather, monkeypatch):
    weather.cache.set(key("job"), b"job-1", ttl_seconds=600)
    separate_write = Mock(
        side_effect=AssertionError("Forecast entries require an atomic write.")
    )
    monkeypatch.setattr(weather.cache, "set", separate_write)
    assert weather.service.store_success(1, 2, b"payload", "job-1")
    assert weather.cache.get(key("fresh")) == b"payload"
    assert weather.cache.get(key("last_good")) == b"payload"
    assert weather.cache.ttls[key("fresh")] == 1800
    assert weather.cache.ttls[key("last_good")] == 172800
    weather.writer.store.assert_called_once_with(
        key("fresh"),
        key("last_good"),
        b"payload",
        key("job"),
        "job-1",
        fresh_ttl_seconds=1800,
        last_good_ttl_seconds=172800,
    )
    separate_write.assert_not_called()
    weather.cache.delete(key("fresh"))
    assert weather.service.snapshot(1, 2).state == WeatherCacheState.STALE
    assert weather.cache.ttls[key("last_good")] == 172800


@pytest.mark.parametrize("existing_fresh", [None, b"old-fresh"])
def test_failed_forecast_publication_preserves_existing_payloads_and_ttls(
    weather,
    monkeypatch,
    existing_fresh,
):
    weather.cache.set(key("last_good"), b"previous", ttl_seconds=1234)
    if existing_fresh is not None:
        weather.cache.set(key("fresh"), existing_fresh, ttl_seconds=30)
    previous_data = weather.cache.data.copy()
    previous_ttls = weather.cache.ttls.copy()
    weather.writer.store.side_effect = CacheUnavailable()
    separate_write = Mock(
        side_effect=AssertionError("Forecast entries require an atomic write.")
    )
    monkeypatch.setattr(weather.cache, "set", separate_write)

    with pytest.raises(CacheUnavailable):
        weather.service.store_success(1, 2, b"new-payload", "job-1")

    weather.writer.store.assert_called_once_with(
        key("fresh"),
        key("last_good"),
        b"new-payload",
        key("job"),
        "job-1",
        fresh_ttl_seconds=1800,
        last_good_ttl_seconds=172800,
    )
    separate_write.assert_not_called()
    assert weather.cache.data == previous_data
    assert weather.cache.ttls == previous_ttls
    assert weather.service.snapshot(1, 2).payload == (existing_fresh or b"previous")


def test_failed_first_publication_does_not_create_cache_entries(weather):
    weather.writer.store.side_effect = CacheUnavailable()

    with pytest.raises(CacheUnavailable):
        weather.service.store_success(1, 2, b"new-payload", "job-1")
    assert weather.cache.get(key("fresh")) is None
    assert weather.cache.get(key("last_good")) is None
    assert weather.cache.ttls == {}
    assert weather.service.snapshot(1, 2).state == WeatherCacheState.UNAVAILABLE


def test_failure_preserves_last_good_expiry_and_prevents_retry(weather):
    weather.cache.set(key("last_good"), b"stale", ttl_seconds=1234)

    weather.cache.set(key("job"), b"job-1", ttl_seconds=600)
    assert weather.service.mark_failure(1, 2, "job-1")
    result = weather.service.reserve_refresh(1, 2)

    assert result.state == WeatherCacheState.STALE
    assert not result.refresh_pending
    assert weather.cache.get(key("last_good")) == b"stale"
    assert weather.cache.ttls[key("last_good")] == 1234
    assert weather.cache.ttls[key("retry_after")] == 30
    weather.jobs.enqueue.assert_not_called()
    weather.cache.delete(key("retry_after"))
    assert weather.service.reserve_refresh(1, 2).refresh_pending


def test_cooldown_without_stale_returns_unavailable(weather):
    weather.cache.set(key("job"), b"job-1", ttl_seconds=600)
    assert weather.service.mark_failure(1, 2, "job-1")
    assert weather.service.reserve_refresh(1, 2).state == WeatherCacheState.UNAVAILABLE
    weather.jobs.enqueue.assert_not_called()


def test_fresh_written_before_lock_acquisition_prevents_enqueue(weather, monkeypatch):
    acquire = weather.locks.acquire

    def acquire_after_write(*args):
        weather.cache.set(key("fresh"), b"new", ttl_seconds=1800)
        return acquire(*args)

    monkeypatch.setattr(weather.locks, "acquire", acquire_after_write)
    result = weather.service.reserve_refresh(1, 2)
    assert result.state == WeatherCacheState.FRESH
    assert result.payload == b"new"
    assert key("lock") not in weather.locks.tokens
    weather.jobs.enqueue.assert_not_called()


def test_fresh_written_just_before_reservation_prevents_enqueue(weather):
    weather.locks.before_reserve.side_effect = lambda: weather.cache.set(
        key("fresh"), b"new", ttl_seconds=1800
    )

    result = weather.service.reserve_refresh(1, 2)

    assert result.state == WeatherCacheState.FRESH
    assert weather.cache.get(key("job")) is None
    weather.jobs.enqueue.assert_not_called()


@pytest.mark.parametrize("stale", [None, b"stale"])
def test_refresh_reserves_matching_pointer_and_deduplicates(weather, stale):
    if stale is not None:
        weather.cache.data[key("last_good")] = stale

    first = weather.service.reserve_refresh(1, 2)
    second = weather.service.reserve_refresh(1, 2)

    assert first == second
    assert first.state == (
        WeatherCacheState.STALE if stale is not None else WeatherCacheState.PENDING
    )
    assert first.payload == stale
    assert first.refresh_pending
    assert first.job_id
    assert weather.cache.get(key("job")) == first.job_id.encode("ascii")
    assert weather.cache.ttls[key("job")] == 600
    assert key("lock") not in weather.locks.tokens
    weather.jobs.enqueue.assert_called_once_with(
        QueueName.WEATHER, 1, 2, first.job_id, job_id=first.job_id
    )


@pytest.mark.parametrize(
    "state",
    [None, JobState.FINISHED, JobState.FAILED, JobState.CANCELED, JobState.STOPPED],
)
def test_missing_or_terminal_job_pointer_is_replaced(weather, state):
    weather.cache.data[key("job")] = b"previous-job"
    weather.states["previous-job"] = state

    result = weather.service.reserve_refresh(1, 2)

    assert result.state == WeatherCacheState.PENDING
    assert result.job_id != "previous-job"
    assert weather.cache.get(key("job")) == result.job_id.encode("ascii")


def test_corrupt_pointer_is_replaced_without_a_status_lookup(weather):
    weather.cache.data[key("job")] = b"\xff"
    weather.cache.data[key("last_good")] = b"stale"
    assert weather.service.snapshot(1, 2).payload == b"stale"

    result = weather.service.reserve_refresh(1, 2)

    assert result.state == WeatherCacheState.STALE
    assert result.refresh_pending
    assert weather.cache.get(key("job")) == result.job_id.encode("ascii")
    weather.jobs.status.assert_not_called()


@pytest.mark.parametrize("error", [QueueUnavailable, QueueFull])
@pytest.mark.parametrize("stale", [None, b"stale"])
def test_enqueue_failure_clears_matching_pointer_and_returns_fallback(
    weather, error, stale
):
    if stale is not None:
        weather.cache.data[key("last_good")] = stale
    weather.jobs.enqueue.side_effect = error()

    result = weather.service.reserve_refresh(1, 2)

    assert result.state == (
        WeatherCacheState.STALE if stale is not None else WeatherCacheState.UNAVAILABLE
    )
    assert result.payload == stale
    assert not result.refresh_pending
    assert weather.cache.get(key("job")) is None
    assert key("lock") not in weather.locks.tokens


def test_unexpected_enqueue_id_is_not_reported_as_pending(weather):
    weather.jobs.enqueue.side_effect = None
    weather.jobs.enqueue.return_value = "different-id"

    result = weather.service.reserve_refresh(1, 2)

    assert result.state == WeatherCacheState.UNAVAILABLE
    assert weather.cache.get(key("job")) is None


def test_enqueue_connection_error_preserves_a_confirmed_active_job(weather):
    def enqueue_then_fail(_queue, *args, job_id):
        weather.states[job_id] = JobState.QUEUED
        raise QueueUnavailable()

    weather.jobs.enqueue.side_effect = enqueue_then_fail

    result = weather.service.reserve_refresh(1, 2)

    assert result.state == WeatherCacheState.PENDING
    assert result.refresh_pending
    assert weather.cache.get(key("job")) == result.job_id.encode("ascii")
    assert weather.service.reserve_refresh(1, 2) == result
    assert weather.jobs.enqueue.call_count == 1


def test_unknown_enqueue_outcome_preserves_pointer_without_claiming_pending(weather):
    weather.cache.data[key("last_good")] = b"stale"
    weather.jobs.enqueue.side_effect = QueueUnavailable()
    weather.jobs.status.side_effect = QueueUnavailable()

    result = weather.service.reserve_refresh(1, 2)

    assert result.state == WeatherCacheState.STALE
    assert result.payload == b"stale"
    assert not result.refresh_pending
    assert weather.cache.get(key("job")) is not None


def test_status_failure_does_not_discard_stale_or_enqueue_another_job(weather):
    weather.cache.data.update({key("last_good"): b"stale", key("job"): b"job-1"})
    weather.jobs.status.side_effect = QueueUnavailable()

    for result in (
        weather.service.snapshot(1, 2),
        weather.service.reserve_refresh(1, 2),
    ):
        assert result.state == WeatherCacheState.STALE
        assert result.payload == b"stale"
        assert not result.refresh_pending
    assert weather.cache.get(key("job")) == b"job-1"
    weather.jobs.enqueue.assert_not_called()


def test_pointer_read_failure_preserves_already_read_stale(weather, monkeypatch):
    weather.cache.data[key("last_good")] = b"stale"
    read = weather.cache.get

    def fail_pointer(cache_key):
        if cache_key == key("job"):
            raise CacheUnavailable()
        return read(cache_key)

    monkeypatch.setattr(weather.cache, "get", fail_pointer)
    result = weather.service.snapshot(1, 2)
    assert result.state == WeatherCacheState.STALE
    assert result.payload == b"stale"


def test_lock_contention_does_not_enqueue_or_release_another_owner(weather):
    weather.cache.data[key("last_good")] = b"stale"
    weather.locks.tokens[key("lock")] = "other-token"

    result = weather.service.reserve_refresh(1, 2)

    assert result.state == WeatherCacheState.STALE
    assert not result.refresh_pending
    assert weather.locks.tokens[key("lock")] == "other-token"
    weather.jobs.enqueue.assert_not_called()


def test_insufficient_redis_lease_time_prevents_reservation(weather):
    weather.locks.remaining_ms = 4999

    result = weather.service.reserve_refresh(1, 2)

    assert result.state == WeatherCacheState.UNAVAILABLE
    assert weather.cache.get(key("job")) is None
    weather.jobs.enqueue.assert_not_called()


def test_lost_lock_before_pointer_reservation_cannot_replace_new_pointer(weather):
    def replace_lock():
        weather.locks.tokens[key("lock")] = "other-token"
        weather.cache.data[key("job")] = b"other-job"
        weather.states["other-job"] = JobState.STARTED

    weather.locks.before_reserve.side_effect = replace_lock
    result = weather.service.reserve_refresh(1, 2)

    assert result.job_id == "other-job"
    assert weather.cache.get(key("job")) == b"other-job"
    assert weather.locks.tokens[key("lock")] == "other-token"
    weather.jobs.enqueue.assert_not_called()


def test_lost_lock_after_reservation_is_rechecked_before_enqueue(weather):
    def lose_lock_and_replace_pointer():
        weather.locks.tokens[key("lock")] = "other-token"
        weather.cache.data[key("job")] = b"other-job"
        weather.states["other-job"] = JobState.QUEUED

    weather.locks.after_reserve.side_effect = lose_lock_and_replace_pointer

    result = weather.service.reserve_refresh(1, 2)

    assert result.job_id == "other-job"
    assert weather.cache.get(key("job")) == b"other-job"
    assert weather.locks.tokens[key("lock")] == "other-token"
    weather.jobs.enqueue.assert_not_called()


@pytest.mark.parametrize("lost", [False, True])
def test_exhausted_local_budget_never_enqueues_or_deletes_newer_pointer(
    weather, monkeypatch, lost
):
    clock = [0.0]
    monkeypatch.setattr(weather_cache_module, "monotonic", lambda: clock[0])

    def slow_reservation():
        clock[0] = 6.0
        if lost:
            weather.locks.tokens[key("lock")] = "other-token"
            weather.cache.data[key("job")] = b"other-job"
            weather.states["other-job"] = JobState.QUEUED

    weather.locks.after_reserve.side_effect = slow_reservation
    result = weather.service.reserve_refresh(1, 2)

    weather.jobs.enqueue.assert_not_called()
    if lost:
        assert result.job_id == "other-job"
        assert weather.cache.get(key("job")) == b"other-job"
        assert weather.locks.tokens[key("lock")] == "other-token"
    else:
        assert result.state == WeatherCacheState.UNAVAILABLE
        assert weather.cache.get(key("job")) is None
        assert key("lock") not in weather.locks.tokens


def test_enqueue_error_after_lock_loss_does_not_remove_newer_pointer(weather):
    def fail_after_lock_loss(_queue, *args, job_id):
        weather.locks.tokens[key("lock")] = "other-token"
        weather.cache.data[key("job")] = b"other-job"
        weather.states["other-job"] = JobState.QUEUED
        raise QueueUnavailable()

    weather.jobs.enqueue.side_effect = fail_after_lock_loss
    result = weather.service.reserve_refresh(1, 2)

    assert result.job_id == "other-job"
    assert weather.cache.get(key("job")) == b"other-job"
    assert weather.locks.tokens[key("lock")] == "other-token"


def test_revision_and_location_keys_are_independent(weather):
    weather.cache.set(key("job"), b"job-1", ttl_seconds=600)
    assert weather.service.store_success(1, 2, b"fresh", "job-1")
    assert weather.service.snapshot(1, 2).state == WeatherCacheState.FRESH
    assert weather.service.snapshot(1, 3).state == WeatherCacheState.UNAVAILABLE
    assert weather.service.snapshot(2, 2).state == WeatherCacheState.UNAVAILABLE
    weather.cache.data[key("job")] = b"job-1"
    assert weather.service.is_current_job(1, 2, "job-1")
    assert not weather.service.is_current_job(1, 3, "job-1")
    assert not weather.service.is_current_job(2, 2, "job-1")
    assert not weather.service.is_current_job(1, 2, "job-2")


@pytest.mark.parametrize(
    "location_id, revision", [(0, 1), (1, 0), (True, 1), (1, -1), (2**64, 1)]
)
def test_rejects_invalid_location_or_revision(location_id, revision):
    with pytest.raises(ValueError):
        weather_key(location_id, revision, "fresh")


def test_cache_unavailability_is_not_a_silent_hit():
    cache = Mock()
    cache.get.side_effect = CacheUnavailable()
    cache.set.side_effect = CacheUnavailable()
    writer = Mock(spec=WeatherForecastWriter)
    writer.store.side_effect = CacheUnavailable()
    service = WeatherCacheService(cache, Mock(), Mock(), writer, DEFAULT_WEATHER_CACHE)

    assert service.snapshot(1, 2).state == WeatherCacheState.UNAVAILABLE
    with pytest.raises(CacheUnavailable):
        service.store_success(1, 2, b"payload", "job-1")
    writer.mark_failure_if_current.side_effect = CacheUnavailable()
    assert not service.mark_failure(1, 2, "job-1")
    with pytest.raises(CacheUnavailable):
        service.is_current_job(1, 2, "job-1")


def test_redis_lock_adapter_uses_shared_namespace_and_atomic_operations():
    client = Mock(spec=Redis)
    lock = Mock(spec=Lock)
    client.lock.return_value = lock
    lock.acquire.return_value = True
    client.eval.return_value = 1

    lease = RedisWeatherLockStore(client).acquire(key("lock"), "token", 10)

    client.lock.assert_called_once_with(
        redis_key(key("lock")), timeout=10, blocking=False
    )
    lock.acquire.assert_called_once_with(blocking=False, token="token")
    assert lease is not None
    assert lease.reserve_job(
        key("job"),
        key("fresh"),
        key("retry_after"),
        b"old",
        "new",
        ttl_seconds=600,
        min_remaining_ms=5000,
    )
    assert client.eval.call_args.args[1:] == (
        4,
        redis_key(key("lock")),
        redis_key(key("job")),
        redis_key(key("fresh")),
        redis_key(key("retry_after")),
        "token",
        5000,
        "1",
        b"old",
        "new",
        600,
    )
    assert lease.can_enqueue(
        key("job"),
        key("fresh"),
        key("retry_after"),
        "new",
        min_remaining_ms=5000,
    )
    assert client.eval.call_args.args[1:] == (
        4,
        redis_key(key("lock")),
        redis_key(key("job")),
        redis_key(key("fresh")),
        redis_key(key("retry_after")),
        "token",
        5000,
        "new",
    )
    assert lease.discard_job(key("job"), "new")
    assert client.eval.call_args.args[1:] == (
        2,
        redis_key(key("lock")),
        redis_key(key("job")),
        "token",
        "new",
    )
    assert lease.release()
    lock.release.assert_called_once_with()


def test_redis_lock_adapter_reports_contention_and_expired_ownership():
    client = Mock(spec=Redis)
    lock = Mock(spec=Lock)
    client.lock.return_value = lock
    store = RedisWeatherLockStore(client)
    lock.acquire.return_value = False
    assert store.acquire(key("lock"), "token", 10) is None
    lock.release.assert_not_called()

    lock.acquire.return_value = True
    lease = store.acquire(key("lock"), "new-token", 10)
    lock.release.side_effect = LockNotOwnedError("Lock expired.")
    assert lease is not None
    assert not lease.release()


def test_redis_lock_adapter_translates_redis_errors():
    client = Mock(spec=Redis)
    client.lock.side_effect = RedisConnectionError("private details")
    store = RedisWeatherLockStore(client)

    with pytest.raises(CacheUnavailable):
        store.acquire(key("lock"), "token", 10)


def test_redis_forecast_writer_publishes_both_keys_using_one_script():
    client = Mock(spec=Redis)
    client.eval.return_value = 1
    writer = RedisWeatherForecastWriter(client)

    writer.store(
        key("fresh"),
        key("last_good"),
        b"forecast",
        key("job"),
        "job-1",
        fresh_ttl_seconds=1800,
        last_good_ttl_seconds=172800,
    )

    client.eval.assert_called_once()
    assert client.eval.call_args.args[1:] == (
        3,
        redis_key(key("fresh")),
        redis_key(key("last_good")),
        redis_key(key("job")),
        b"forecast",
        1800,
        172800,
        "job-1",
    )
    client.set.assert_not_called()
    client.expire.assert_not_called()
    client.delete.assert_not_called()


@pytest.mark.parametrize(
    "error",
    [
        RedisConnectionError("Connection closed before receipt"),
        ResponseError("ERR Weather cache expiry is not permitted"),
    ],
)
def test_redis_forecast_writer_reports_uncertain_result_without_retrying_single_key_writes(
    error,
):
    client = Mock(spec=Redis)
    client.eval.side_effect = error
    writer = RedisWeatherForecastWriter(client)

    with pytest.raises(CacheUnavailable):
        writer.store(
            key("fresh"),
            key("last_good"),
            b"forecast",
            key("job"),
            "job-1",
            fresh_ttl_seconds=1800,
            last_good_ttl_seconds=172800,
        )

    client.eval.assert_called_once()
    client.set.assert_not_called()
    client.expire.assert_not_called()
    client.delete.assert_not_called()


def test_redis_forecast_writer_rejects_unexpected_script_result():
    client = Mock(spec=Redis)
    client.eval.return_value = 2
    with pytest.raises(CacheUnavailable):
        RedisWeatherForecastWriter(client).store(
            key("fresh"),
            key("last_good"),
            b"forecast",
            key("job"),
            "job-1",
            fresh_ttl_seconds=1800,
            last_good_ttl_seconds=172800,
        )
    client.set.assert_not_called()


@pytest.mark.parametrize(
    "fresh_ttl, last_good_ttl",
    [
        (0, 172800),
        (1800, -1),
        (1800, 1800),
        (1800, 60),
        (True, 172800),
        (1800, 2**31),
        (1.5, 172800),
    ],
)
def test_redis_forecast_writer_rejects_invalid_expiry_before_writing(
    fresh_ttl, last_good_ttl
):
    client = Mock(spec=Redis)
    with pytest.raises(ValueError, match="Invalid forecast cache expiry"):
        RedisWeatherForecastWriter(client).store(
            key("fresh"),
            key("last_good"),
            b"forecast",
            key("job"),
            "job-1",
            fresh_ttl_seconds=fresh_ttl,
            last_good_ttl_seconds=last_good_ttl,
        )
    client.eval.assert_not_called()


def test_redis_forecast_writer_rejects_duplicate_keys_before_writing():
    client = Mock(spec=Redis)
    with pytest.raises(ValueError, match="distinct keys"):
        RedisWeatherForecastWriter(client).store(
            key("fresh"),
            key("fresh"),
            b"forecast",
            key("job"),
            "job-1",
            fresh_ttl_seconds=1800,
            last_good_ttl_seconds=172800,
        )
    client.eval.assert_not_called()


@pytest.mark.parametrize("payload", [b"", None, "forecast"])
def test_redis_forecast_writer_rejects_invalid_payload_before_writing(payload):
    client = Mock(spec=Redis)
    with pytest.raises(ValueError, match="nonempty bytes"):
        RedisWeatherForecastWriter(client).store(
            key("fresh"),
            key("last_good"),
            payload,
            key("job"),
            "job-1",
            fresh_ttl_seconds=1800,
            last_good_ttl_seconds=172800,
        )
    client.eval.assert_not_called()


@pytest.mark.parametrize("result", [0, 1])
def test_redis_cooldown_adapter_checks_reservation_in_one_script(result):
    client = Mock(spec=Redis)
    client.eval.return_value = result
    writer = RedisWeatherForecastWriter(client)
    assert writer.mark_failure_if_current(
        key("job"), key("retry_after"), "job-1", ttl_seconds=30
    ) is bool(result)
    args = client.eval.call_args.args
    assert args[1:] == (
        2,
        redis_key(key("job")),
        redis_key(key("retry_after")),
        "job-1",
        30,
    )
    client.eval.assert_called_once()
    client.set.assert_not_called()


@pytest.mark.parametrize("pointer", [None, b"replacement"])
def test_atomic_publication_rejects_lost_reservation(weather, pointer):
    weather.cache.set(key("fresh"), b"old-fresh", ttl_seconds=30)
    weather.cache.set(key("last_good"), b"old-good", ttl_seconds=90)
    if pointer is not None:
        weather.cache.set(key("job"), pointer, ttl_seconds=600)
    before = weather.cache.data.copy(), weather.cache.ttls.copy()
    assert not weather.service.store_success(1, 2, b"late", "job-1")
    assert (weather.cache.data, weather.cache.ttls) == before


def test_redis_forecast_writer_distinguishes_superseded_result():
    client = Mock(spec=Redis)
    client.eval.return_value = 0
    assert not RedisWeatherForecastWriter(client).store(
        key("fresh"), key("last_good"), b"late", key("job"), "job-1",
        fresh_ttl_seconds=1800, last_good_ttl_seconds=172800,
    )
    client.eval.assert_called_once()


def test_weather_pointer_must_cover_wait_execution_and_cleanup():
    from dataclasses import replace
    from backend.bootstrap.config import (
        JobSettings, RedisSettings, Settings, WeatherSettings, database_url,
        RQ_DEQUEUE_TIMEOUT,
    )

    jobs = JobSettings()
    minimum = (DEFAULT_WEATHER_CACHE.lock_ttl_seconds + jobs.weather.waiting_ttl
               + jobs.weather.execution_timeout + RQ_DEQUEUE_TIMEOUT
               + jobs.failure_callback_timeout)
    for ttl in (1, minimum - 1, minimum):
        weather = WeatherSettings(cache=replace(DEFAULT_WEATHER_CACHE, job_pointer_ttl_seconds=ttl))
        with pytest.raises(ValueError, match="WEATHER_JOB_POINTER_TTL"):
            Settings(database_url("mysql+mysqlconnector://user:password@db/test"),
                     RedisSettings("redis://redis:6379/0"), weather=weather, jobs=jobs)
    WeatherSettings(cache=replace(DEFAULT_WEATHER_CACHE, job_pointer_ttl_seconds=minimum + 1)).validate_reservation(jobs)
    longer = replace(jobs, weather=replace(jobs.weather, waiting_ttl=600))
    with pytest.raises(ValueError, match="WEATHER_JOB_POINTER_TTL"):
        WeatherSettings().validate_reservation(longer)
