"""Defines data models and the provider interface for weather forecasts."""

from dataclasses import dataclass
from datetime import date, datetime
from math import isfinite
from typing import Optional, Protocol, Tuple

from backend.services.errors import ValidationError

FORECAST_DAYS = 5


def validate_coordinates(latitude: float, longitude: float) -> None:
    for name, value, limit in (
        ("latitude", latitude, 90),
        ("longitude", longitude, 180),
    ):
        if (
            type(value) not in (int, float)
            or not -limit <= value <= limit
            or not isfinite(value)
        ):
            raise ValidationError(
                f"Invalid {name}.", {name: f"Must be between {-limit} and {limit}."}
            )


@dataclass(frozen=True)
class DailyWeather:
    temperature_mean_c: float
    temperature_min_c: float
    temperature_max_c: float
    wind_max_kmh: float
    wind_direction_deg: float
    pressure_mean_hpa: float
    pressure_range_hpa: float


@dataclass(frozen=True)
class WeatherDay:
    date: date
    valid_hours: int
    expected_hours: int
    weather: Optional[DailyWeather]


@dataclass(frozen=True)
class WeatherForecast:
    fetched_at: datetime
    timezone: str
    days: Tuple[WeatherDay, ...]


class WeatherProvider(Protocol):
    def get_forecast(self, latitude: float, longitude: float) -> WeatherForecast: ...
