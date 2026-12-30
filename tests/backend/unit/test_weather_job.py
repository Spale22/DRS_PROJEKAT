from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend.domain.weather import calculate_suitability
from backend.services.cache import CacheUnavailable
from backend.services.weather_breaker import CircuitOpen, WeatherProviderError
from backend.bootstrap.config import DEFAULT_WEATHER_CACHE
from backend.services.weather_cache import (
    WeatherCacheService,
    WeatherForecastWriter,
    weather_key,
)
from backend.services.weather_forecast import (
    FishingDay,
    FishingForecast,
    FishingForecastService,
)
from backend.services.weather_job import (
    WeatherJobError,
    WeatherJobOutcome,
    WeatherJobService,
    WeatherLocation,
    WeatherLocationReader,
    record_weather_failure,
)
from backend.services.weather_provider import DailyWeather, WeatherDay
from backend.services.weather_serialization import (
    InvalidForecastPayload,
    deserialize_forecast,
)

LOCATION_ID = 1
REVISION = 2
JOB_ID = "job-1"
LOCATION = WeatherLocation(REVISION, 44.8, 20.4)
NOW = datetime(2026, 6, 1, 12, tzinfo=timezone.utc)


def key(suffix):
    return weather_key(LOCATION_ID, REVISION, suffix)


def example_forecast():
    weather = DailyWeather(20, 15, 25, 15, 180, 1000, 4)
    score = calculate_suitability(20, 15, 4)
    days = tuple(
        FishingDay(
            WeatherDay(date(2026, 6, 1) + timedelta(days=i), 24, 24, weather), score
        )
        for i in range(5)
    )
    return FishingForecast(NOW, "Europe/Belgrade", days)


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


@pytest.fixture
def job():
    locations = Mock(spec=WeatherLocationReader)
    locations.read.return_value = LOCATION
    forecast = Mock(spec=FishingForecastService)
    forecast.calculate.return_value = example_forecast()
    cache = MemoryCache()
    cache.set(key("job"), JOB_ID.encode("ascii"), ttl_seconds=600)
    cache.set(key("last_good"), b"previous", ttl_seconds=900)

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
    service_cache = WeatherCacheService(
        cache, Mock(), Mock(), writer, DEFAULT_WEATHER_CACHE
    )
    service = WeatherJobService(locations, forecast, service_cache, clock=lambda: NOW)
    return SimpleNamespace(
        locations=locations,
        forecast=forecast,
        cache=cache,
        writer=writer,
        service_cache=service_cache,
        service=service,
    )


def test_current_job_reads_location_twice_and_caches_serialized_forecast(job):
    result = job.service.run(LOCATION_ID, REVISION, JOB_ID)

    assert result == WeatherJobOutcome.STORED
    assert job.locations.read.call_count == 2
    assert all(
        call.args == (LOCATION_ID,) for call in job.locations.read.call_args_list
    )
    job.forecast.calculate.assert_called_once_with(44.8, 20.4)
    assert deserialize_forecast(job.cache.get(key("fresh"))) == example_forecast()
    assert job.cache.get(key("last_good")) == job.cache.get(key("fresh"))
    assert job.cache.ttls[key("fresh")] == 1800
    assert job.cache.ttls[key("last_good")] == 172800
    assert job.cache.get(key("job")) == JOB_ID.encode("ascii")
    assert job.cache.get(key("retry_after")) is None


@pytest.mark.parametrize("location", [None, WeatherLocation(3, 44.8, 20.4)])
def test_deleted_or_outdated_location_is_skipped_before_provider_call(job, location):
    job.locations.read.return_value = location

    assert job.service.run(LOCATION_ID, REVISION, JOB_ID) == WeatherJobOutcome.SKIPPED
    job.forecast.calculate.assert_not_called()
    assert job.cache.get(key("fresh")) is None
    assert job.cache.get(key("last_good")) == b"previous"


@pytest.mark.parametrize("pointer", [None, b"new-job"])
def test_missing_or_replaced_pointer_skips_provider_call(job, pointer):
    if pointer is None:
        job.cache.delete(key("job"))
    else:
        job.cache.set(key("job"), pointer, ttl_seconds=600)

    assert job.service.run(LOCATION_ID, REVISION, JOB_ID) == WeatherJobOutcome.SKIPPED
    job.forecast.calculate.assert_not_called()
    assert job.cache.get(key("fresh")) is None
    assert job.cache.get(key("job")) == pointer


@pytest.mark.parametrize(
    "new_location",
    [
        None,
        WeatherLocation(3, 45, 21),
        WeatherLocation(REVISION, 45, 21),
    ],
)
def test_location_deleted_or_changed_during_provider_call_is_not_cached(
    job, new_location
):
    job.locations.read.side_effect = [LOCATION, new_location]

    assert job.service.run(LOCATION_ID, REVISION, JOB_ID) == WeatherJobOutcome.SKIPPED
    job.forecast.calculate.assert_called_once()
    assert job.cache.get(key("fresh")) is None
    assert job.cache.get(key("last_good")) == b"previous"
    assert job.cache.ttls[key("last_good")] == 900
    assert job.cache.get(weather_key(LOCATION_ID, REVISION + 1, "fresh")) is None


@pytest.mark.parametrize("pointer", [None, b"new-job"])
def test_pointer_changed_during_provider_call_is_not_cached(job, pointer):
    def calculate(_latitude, _longitude):
        if pointer is None:
            job.cache.delete(key("job"))
        else:
            job.cache.set(key("job"), pointer, ttl_seconds=600)
        return example_forecast()

    job.forecast.calculate.side_effect = calculate

    assert job.service.run(LOCATION_ID, REVISION, JOB_ID) == WeatherJobOutcome.SKIPPED
    assert job.cache.get(key("fresh")) is None
    assert job.cache.get(key("last_good")) == b"previous"
    assert job.cache.get(key("job")) == pointer


@pytest.mark.parametrize("check", [1, 2])
@pytest.mark.parametrize("replaced", [False, True])
def test_unavailable_pointer_lookup_fails_job_and_guards_recovered_cooldown(
    job, monkeypatch, check, replaced
):
    original_get = job.cache.get
    calls = 0

    def fail_once(cache_key):
        nonlocal calls
        if cache_key == key("job"):
            calls += 1
            if calls == check:
                raise CacheUnavailable()
        return original_get(cache_key)

    monkeypatch.setattr(job.cache, "get", fail_once)
    with pytest.raises(WeatherJobError, match="ownership"):
        job.service.run(LOCATION_ID, REVISION, JOB_ID)
    assert job.forecast.calculate.call_count == check - 1
    job.writer.store.assert_not_called()
    if replaced:
        job.cache.set(key("job"), b"new-job", ttl_seconds=600)
    assert (
        record_weather_failure(job.service_cache, LOCATION_ID, REVISION, JOB_ID)
        is not replaced
    )
    assert job.cache.get(key("retry_after")) == (None if replaced else b"1")
    assert job.cache.get(key("last_good")) == b"previous"
    assert job.cache.ttls[key("last_good")] == 900
    assert job.cache.get(key("fresh")) is None


def test_failure_hook_does_not_write_when_ownership_still_unavailable(job):
    job.writer.mark_failure_if_current.side_effect = CacheUnavailable()
    assert not record_weather_failure(job.service_cache, LOCATION_ID, REVISION, JOB_ID)
    assert job.cache.get(key("retry_after")) is None
    assert job.cache.ttls[key("last_good")] == 900


@pytest.mark.parametrize(
    "failure", [WeatherProviderError("provider failed"), CircuitOpen()]
)
def test_provider_failure_propagates_and_failure_hook_preserves_last_good(job, failure):
    job.forecast.calculate.side_effect = failure

    with pytest.raises(type(failure)):
        job.service.run(LOCATION_ID, REVISION, JOB_ID)

    assert record_weather_failure(job.service_cache, LOCATION_ID, REVISION, JOB_ID)
    assert job.cache.get(key("fresh")) is None
    assert job.cache.get(key("last_good")) == b"previous"
    assert job.cache.ttls[key("last_good")] == 900
    assert job.cache.ttls[key("retry_after")] == 30
    assert job.cache.get(key("job")) == JOB_ID.encode("ascii")


def test_timeout_failure_hook_does_not_require_a_child_result(job):
    assert record_weather_failure(job.service_cache, LOCATION_ID, REVISION, JOB_ID)
    assert job.cache.get(key("retry_after")) == b"1"
    assert job.cache.ttls[key("retry_after")] == 30
    assert job.cache.get(key("last_good")) == b"previous"
    assert job.cache.ttls[key("last_good")] == 900
    job.forecast.calculate.assert_not_called()


@pytest.mark.parametrize("pointer", [None, b"new-job"])
def test_failure_hook_ignores_replaced_or_expired_pointer(job, pointer):
    if pointer is None:
        job.cache.delete(key("job"))
    else:
        job.cache.set(key("job"), pointer, ttl_seconds=600)

    assert not record_weather_failure(job.service_cache, LOCATION_ID, REVISION, JOB_ID)
    assert job.cache.get(key("retry_after")) is None
    assert job.cache.get(key("job")) == pointer


def test_failure_hook_does_not_extend_or_replace_another_revision(job):
    new_pointer = weather_key(LOCATION_ID, REVISION + 1, "job")
    new_retry = weather_key(LOCATION_ID, REVISION + 1, "retry_after")
    job.cache.set(new_pointer, b"new-job", ttl_seconds=600)

    assert record_weather_failure(job.service_cache, LOCATION_ID, REVISION, JOB_ID)
    assert job.cache.get(new_retry) is None
    assert job.cache.get(new_pointer) == b"new-job"


def test_cache_write_failure_is_not_treated_as_a_successful_job(job):
    job.writer.store.side_effect = CacheUnavailable()

    with pytest.raises(WeatherJobError, match="could not be cached"):
        job.service.run(LOCATION_ID, REVISION, JOB_ID)

    job.writer.store.assert_called_once()
    assert record_weather_failure(job.service_cache, LOCATION_ID, REVISION, JOB_ID)
    assert job.cache.get(key("fresh")) is None
    assert job.cache.get(key("last_good")) == b"previous"
    assert job.cache.ttls[key("last_good")] == 900
    assert job.cache.ttls[key("retry_after")] == 30


def test_forecast_with_no_remaining_valid_day_is_not_cached(job):
    service = WeatherJobService(
        job.locations,
        job.forecast,
        job.service_cache,
        clock=lambda: datetime(2026, 6, 6, tzinfo=timezone.utc),
    )
    with pytest.raises(WeatherJobError, match="no usable"):
        service.run(LOCATION_ID, REVISION, JOB_ID)
    assert job.cache.get(key("fresh")) is None
    assert job.cache.get(key("last_good")) == b"previous"


def test_invalid_forecast_is_not_cached(job):
    job.forecast.calculate.return_value = FishingForecast(NOW, "UTC", ())
    with pytest.raises(InvalidForecastPayload):
        job.service.run(LOCATION_ID, REVISION, JOB_ID)
    assert job.cache.get(key("fresh")) is None
    assert job.cache.get(key("last_good")) == b"previous"


@pytest.mark.parametrize(
    "location_id, revision, job_id",
    [
        (0, 2, "job-1"),
        (True, 2, "job-1"),
        (1, 0, "job-1"),
        (1, 2, ""),
        (1, 2, "ž"),
        (1, 2, 1),
    ],
)
def test_invalid_job_arguments_are_rejected_before_io(
    job, location_id, revision, job_id
):
    with pytest.raises(ValueError):
        job.service.run(location_id, revision, job_id)
    job.locations.read.assert_not_called()
    job.forecast.calculate.assert_not_called()


@pytest.mark.parametrize("pointer", [None, b"superseding-job"])
def test_reservation_lost_at_atomic_write_is_skipped(job, pointer):
    original_store = job.writer.store.side_effect

    def replace_before_store(*args, **kwargs):
        if pointer is None:
            job.cache.delete(key("job"))
        else:
            job.cache.set(key("job"), pointer, ttl_seconds=120)
        return original_store(*args, **kwargs)

    job.writer.store.side_effect = replace_before_store
    assert job.service.run(LOCATION_ID, REVISION, JOB_ID) == WeatherJobOutcome.SKIPPED
    assert job.cache.get(key("fresh")) is None
    assert job.cache.get(key("last_good")) == b"previous"
    assert job.cache.ttls[key("last_good")] == 900
    assert job.cache.get(key("job")) == pointer
