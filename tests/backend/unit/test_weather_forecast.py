from datetime import date, datetime, timezone, timedelta

import pytest

from backend.domain.weather import SuitabilityCategory
from backend.services.errors import ValidationError
from backend.services.weather_breaker import (
    BreakerSnapshot,
    BreakerState,
    CircuitOpen,
    WeatherCircuitBreaker,
    WeatherProviderError,
)
from backend.services.weather_forecast import FishingForecastService
from backend.services.weather_provider import DailyWeather, WeatherDay, WeatherForecast


class MemoryStore:
    def __init__(self):
        self.snapshot = BreakerSnapshot()

    def read(self):
        return self.snapshot

    def write(self, snapshot):
        self.snapshot = snapshot


class Provider:
    def __init__(self):
        self.calls = []
        self.failing = False

    def get_forecast(self, latitude, longitude):
        self.calls.append((latitude, longitude))
        if self.failing:
            raise WeatherProviderError("provider failed")
        start = date(2026, 6, 1)
        weather = DailyWeather(20, 15, 25, 15, 180, 1000, 4)
        days = tuple(
            WeatherDay(start + timedelta(days=i), 24, 24, weather)
            if i != 2
            else WeatherDay(start + timedelta(days=i), 0, 24, None)
            for i in range(5)
        )
        return WeatherForecast(datetime(2026, 6, 1, tzinfo=timezone.utc), "UTC", days)


def test_scoring_only_available_days():
    provider = Provider()
    store = MemoryStore()
    result = FishingForecastService(provider, WeatherCircuitBreaker(store)).calculate(
        44.8, 20.4
    )
    assert provider.calls == [(44.8, 20.4)]
    assert len(result.days) == 5
    assert result.days[0].suitability.score == pytest.approx(77.5)
    assert result.days[0].suitability.category == SuitabilityCategory.FAVORABLE
    assert result.days[2].suitability is None
    assert result.days[2].day.weather is None
    assert result.days[0].day.weather.wind_direction_deg == 180
    assert store.snapshot.state == BreakerState.CLOSED


def test_breaker_integration_blocks_calls_and_recovers():
    now = [100.0]
    provider = Provider()
    provider.failing = True
    store = MemoryStore()
    service = FishingForecastService(
        provider, WeatherCircuitBreaker(store, clock=lambda: now[0])
    )
    for _ in range(3):
        with pytest.raises(WeatherProviderError):
            service.calculate(0, 0)
    assert store.snapshot.state == BreakerState.OPEN
    with pytest.raises(CircuitOpen):
        service.calculate(0, 0)
    assert len(provider.calls) == 3
    now[0] = 160.0
    provider.failing = False
    assert len(service.calculate(0, 0).days) == 5
    assert store.snapshot == BreakerSnapshot()


def test_invalid_coordinates_do_not_count_as_provider_failure():
    store = MemoryStore()
    provider = Provider()
    service = FishingForecastService(provider, WeatherCircuitBreaker(store))
    with pytest.raises(ValidationError):
        service.calculate(100, 0)
    assert provider.calls == []
    assert store.snapshot == BreakerSnapshot()
