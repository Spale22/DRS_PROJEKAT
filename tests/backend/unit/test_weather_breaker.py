from unittest.mock import Mock

import pytest

from backend.services.cache import CacheUnavailable
from backend.services.weather_breaker import (
    BreakerSnapshot,
    BreakerState,
    CircuitOpen,
    WeatherCircuitBreaker,
    WeatherProviderError,
)


class MemoryStore:
    snapshot = BreakerSnapshot()

    def read(self):
        return self.snapshot

    def write(self, snapshot):
        self.snapshot = snapshot


def failing_provider():
    raise WeatherProviderError("Provider failure")


def test_three_failures_open_then_half_open_and_reset():
    store = MemoryStore()
    clock = Mock(return_value=100.0)
    breaker = WeatherCircuitBreaker(store, clock)
    for _ in range(3):
        with pytest.raises(WeatherProviderError):
            breaker.call(failing_provider)
    assert store.snapshot == BreakerSnapshot(BreakerState.OPEN, 3, 160)
    provider = Mock(return_value="forecast")
    clock.return_value = 159.9
    with pytest.raises(CircuitOpen):
        breaker.call(provider)
    provider.assert_not_called()
    clock.return_value = 160

    def probe():
        assert store.snapshot.state == BreakerState.HALF_OPEN
        return "forecast"

    assert breaker.call(probe) == "forecast"
    assert store.snapshot == BreakerSnapshot()


def test_failed_probe_reopens_for_full_interval():
    store = MemoryStore()
    store.snapshot = BreakerSnapshot(BreakerState.OPEN, 3, 160)
    with pytest.raises(WeatherProviderError):
        WeatherCircuitBreaker(store, lambda: 161).call(failing_provider)
    assert store.snapshot == BreakerSnapshot(BreakerState.OPEN, 4, 221)


def test_interrupted_half_open_can_be_retried_serially():
    store = MemoryStore()
    store.snapshot = BreakerSnapshot(BreakerState.HALF_OPEN, 3, 160)
    assert WeatherCircuitBreaker(store).call(lambda: 123) == 123
    assert store.snapshot == BreakerSnapshot()


def test_non_provider_error_does_not_increment_counter():
    store = MemoryStore()
    breaker = WeatherCircuitBreaker(store)
    with pytest.raises(ValueError):
        breaker.call(Mock(side_effect=ValueError("bad input")))
    assert store.snapshot == BreakerSnapshot()


def test_redis_failure_does_not_bypass_breaker():
    store = Mock()
    store.read.side_effect = CacheUnavailable()
    provider = Mock()
    with pytest.raises(CacheUnavailable):
        WeatherCircuitBreaker(store).call(provider)
    provider.assert_not_called()


def test_success_resets_consecutive_failure_count():
    store = MemoryStore()
    breaker = WeatherCircuitBreaker(store)
    with pytest.raises(WeatherProviderError):
        breaker.call(failing_provider)
    assert store.snapshot.failures == 1
    breaker.call(lambda: "ok")
    assert store.snapshot == BreakerSnapshot()
