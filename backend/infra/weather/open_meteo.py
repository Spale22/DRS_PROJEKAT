"""Open-Meteo hourly forecast adapter with bounded HTTP and daily aggregation."""

import json
import logging
from datetime import datetime, time, timedelta, timezone
from math import ceil, isfinite
from statistics import mean
from time import monotonic
from typing import Callable, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import requests

from backend.services.weather_breaker import WeatherProviderError
from backend.services.weather_provider import (
    FORECAST_DAYS,
    DailyWeather,
    WeatherDay,
    WeatherForecast,
    validate_coordinates,
)

LOGGER = logging.getLogger(__name__)
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
CONNECT_TIMEOUT = 2.0
READ_TIMEOUT = 5.0
MAX_RESPONSE_BYTES = 256 * 1024
RESPONSE_BUDGET_SECONDS = 20.0
MIN_VALID_FRACTION = 0.75
HOURLY_UNITS = {
    "time": "unixtime",
    "temperature_2m": "°C",
    "wind_speed_10m": "km/h",
    "wind_direction_10m": "°",
    "surface_pressure": "hPa",
}
VARIABLES = tuple(key for key in HOURLY_UNITS if key != "time")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _number(value: object) -> Optional[float]:
    if type(value) not in (int, float):
        return None
    try:
        number = float(value)
    except (ValueError, OverflowError):
        return None
    return number if isfinite(number) else None


def _sample(values: tuple) -> Optional[tuple]:
    t, v, direction, p = (_number(value) for value in values)
    if (
        t is None
        or v is None
        or direction is None
        or p is None
        or t < -273.15
        or v < 0
        or not 0 <= direction <= 360
        or p <= 0
    ):
        return None
    return t, v, direction % 360, p


def _expected_hours(day, zone: ZoneInfo) -> int:
    start = datetime.combine(day, time.min, zone).astimezone(timezone.utc)
    end = datetime.combine(day + timedelta(days=1), time.min, zone).astimezone(
        timezone.utc
    )
    return ceil((end - start).total_seconds() / 3600)


def _parse(
    payload: object, requested_at: datetime, fetched_at: datetime
) -> WeatherForecast:
    if not isinstance(payload, dict) or payload.get("error"):
        raise WeatherProviderError("Invalid weather response.")
    name = payload.get("timezone")
    if not isinstance(name, str) or not name:
        raise WeatherProviderError("Missing weather timezone.")
    try:
        zone = ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        raise WeatherProviderError("Invalid weather timezone.") from None
    units = payload.get("hourly_units")
    hourly = payload.get("hourly")
    if (
        not isinstance(units, dict)
        or not isinstance(hourly, dict)
        or any(units.get(key) != unit for key, unit in HOURLY_UNITS.items())
    ):
        raise WeatherProviderError("Invalid weather fields or units.")
    times = hourly.get("time")
    if not isinstance(times, list) or not 1 <= len(times) <= FORECAST_DAYS * 25:
        raise WeatherProviderError("Invalid hourly forecast length.")
    arrays = [hourly.get(key) for key in VARIABLES]
    if any(
        not isinstance(values, list) or len(values) != len(times) for values in arrays
    ):
        raise WeatherProviderError("Inconsistent hourly forecast arrays.")

    first_date = requested_at.astimezone(zone).date()
    days = {first_date + timedelta(days=i): [] for i in range(FORECAST_DAYS)}
    previous = None
    for index, timestamp in enumerate(times):
        if type(timestamp) is not int:
            raise WeatherProviderError("Invalid hourly timestamp.")
        if previous is not None and (
            timestamp <= previous or (timestamp - previous) % 3600
        ):
            raise WeatherProviderError("Invalid hourly timestamp order or interval.")
        previous = timestamp
        try:
            local_date = datetime.fromtimestamp(timestamp, zone).date()
        except (ValueError, OverflowError, OSError):
            raise WeatherProviderError("Invalid hourly timestamp.") from None
        if local_date == first_date + timedelta(days=FORECAST_DAYS):
            continue
        if local_date not in days:
            raise WeatherProviderError("Forecast outside requested local dates.")
        sample = _sample(tuple(values[index] for values in arrays))
        if sample is not None:
            days[local_date].append(sample)

    result = []
    for day, samples in days.items():
        expected = _expected_hours(day, zone)
        if len(samples) > expected:
            raise WeatherProviderError("Too many hourly samples for local date.")
        weather = None
        if expected > 0 and len(samples) >= ceil(expected * MIN_VALID_FRACTION):
            temperatures, winds, directions, pressures = zip(*samples)
            peak = max(range(len(winds)), key=winds.__getitem__)
            weather = DailyWeather(
                mean(temperatures),
                min(temperatures),
                max(temperatures),
                winds[peak],
                directions[peak],
                mean(pressures),
                max(pressures) - min(pressures),
            )
        result.append(WeatherDay(day, len(samples), expected, weather))
    if not any(day.weather is not None for day in result):
        raise WeatherProviderError("Insufficient valid weather samples.")
    return WeatherForecast(fetched_at, name, tuple(result))


class OpenMeteoWeatherProvider:
    def __init__(
        self,
        url: str = FORECAST_URL,
        connect_timeout: float = CONNECT_TIMEOUT,
        read_timeout: float = READ_TIMEOUT,
        http_get: Callable = requests.get,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        if url != FORECAST_URL:
            raise ValueError("Only the fixed Open-Meteo forecast URL is allowed.")
        if any(
            type(value) not in (int, float) or not 0 < value <= RESPONSE_BUDGET_SECONDS
            for value in (connect_timeout, read_timeout)
        ):
            raise ValueError("Weather timeouts must be positive and bounded.")
        self._url = url
        self._timeout = (connect_timeout, read_timeout)
        self._http_get = http_get
        self._clock = clock

    def get_forecast(self, latitude: float, longitude: float) -> WeatherForecast:
        validate_coordinates(latitude, longitude)
        requested_at = self._clock().astimezone(timezone.utc)
        started = monotonic()
        status = None
        try:
            with self._http_get(
                self._url,
                params={
                    "latitude": latitude,
                    "longitude": longitude,
                    "hourly": ",".join(VARIABLES),
                    "forecast_days": FORECAST_DAYS,
                    "timezone": "auto",
                    "timeformat": "unixtime",
                    "temperature_unit": "celsius",
                    "wind_speed_unit": "kmh",
                },
                timeout=self._timeout,
                allow_redirects=False,
                stream=True,
            ) as response:
                status = response.status_code
                if status != 200:
                    raise WeatherProviderError(f"Weather provider HTTP {status}.")
                body = bytearray()
                for chunk in response.iter_content(chunk_size=8192):
                    if monotonic() - started > RESPONSE_BUDGET_SECONDS:
                        raise WeatherProviderError(
                            "Weather response time budget exceeded."
                        )
                    if len(body) + len(chunk) > MAX_RESPONSE_BYTES:
                        raise WeatherProviderError("Weather response too large.")
                    body.extend(chunk)
                if monotonic() - started > RESPONSE_BUDGET_SECONDS:
                    raise WeatherProviderError("Weather response time budget exceeded.")
            try:
                payload = json.loads(body)
            except (ValueError, UnicodeError, RecursionError):
                raise WeatherProviderError("Invalid weather JSON.") from None
            forecast = _parse(
                payload, requested_at, self._clock().astimezone(timezone.utc)
            )
        except requests.RequestException as exc:
            LOGGER.warning(
                "Weather transport failure: %s (%.3fs)",
                type(exc).__name__,
                monotonic() - started,
            )
            raise WeatherProviderError("Weather provider connection failed.") from None
        except WeatherProviderError as exc:
            LOGGER.warning(
                "Weather response failure: status=%s reason=%s (%.3fs)",
                status,
                exc,
                monotonic() - started,
            )
            raise
        LOGGER.info(
            "Weather response: status=%s elapsed=%.3fs", status, monotonic() - started
        )
        return forecast
