"""Coordinate weather data retrieval and fishing suitability calculation."""

from dataclasses import dataclass
from datetime import datetime
from typing import Optional, Tuple

from backend.domain.weather import Suitability, calculate_suitability
from backend.services.weather_breaker import WeatherCircuitBreaker
from backend.services.weather_provider import (
    WeatherDay,
    WeatherProvider,
    validate_coordinates,
)


@dataclass(frozen=True)
class FishingDay:
    day: WeatherDay
    suitability: Optional[Suitability]


@dataclass(frozen=True)
class FishingForecast:
    fetched_at: datetime
    timezone: str
    days: Tuple[FishingDay, ...]


class FishingForecastService:
    def __init__(
        self, provider: WeatherProvider, breaker: WeatherCircuitBreaker
    ) -> None:
        self._provider = provider
        self._breaker = breaker

    def calculate(self, latitude: float, longitude: float) -> FishingForecast:
        # Invalid location input is not a provider failure.
        validate_coordinates(latitude, longitude)
        forecast = self._breaker.call(
            lambda: self._provider.get_forecast(latitude, longitude)
        )
        days = []
        for day in forecast.days:
            weather = day.weather
            score = (
                None
                if weather is None
                else calculate_suitability(
                    t=weather.temperature_mean_c,
                    v=weather.wind_max_kmh,
                    p=weather.pressure_range_hpa,
                )
            )
            days.append(FishingDay(day, score))
        return FishingForecast(forecast.fetched_at, forecast.timezone, tuple(days))
