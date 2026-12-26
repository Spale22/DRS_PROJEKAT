"""JSON serialization and local-date filtering for cached fishing forecasts."""

import json
from dataclasses import asdict, replace
from datetime import date, datetime, timedelta, timezone
from math import isclose, isfinite
from typing import Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from backend.domain.weather import (
    FORMULA_VERSION,
    Suitability,
    SuitabilityCategory,
    calculate_suitability,
    classify_suitability,
)
from backend.services.weather_forecast import FishingDay, FishingForecast
from backend.services.weather_provider import DailyWeather, FORECAST_DAYS, WeatherDay

MAX_CACHED_FORECAST_BYTES = 32 * 1024
_SCORE_ABSOLUTE_TOLERANCE = 1e-9

_WEATHER_FIELDS = (
    "temperature_mean_c",
    "temperature_min_c",
    "temperature_max_c",
    "wind_max_kmh",
    "wind_direction_deg",
    "pressure_mean_hpa",
    "pressure_range_hpa",
)
_SUITABILITY_FIELDS = (
    "score",
    "category",
    "recommendation",
    "temperature_score",
    "wind_score",
    "pressure_score",
    "formula_version",
)


class InvalidForecastPayload(ValueError):
    """The forecast is not safe to store or use as cached data."""


def _object(value: object, fields: tuple) -> dict:
    if not isinstance(value, dict) or value.keys() != set(fields):
        raise InvalidForecastPayload("Invalid forecast fields.")
    return value


def _text(value: object, max_length: int) -> str:
    if type(value) is not str or not value.strip() or len(value) > max_length:
        raise InvalidForecastPayload("Invalid forecast text.")
    return value


def _number(value: object) -> float:
    if type(value) not in (int, float):
        raise InvalidForecastPayload("Invalid forecast number.")
    try:
        number = float(value)
    except (ValueError, OverflowError):
        raise InvalidForecastPayload("Invalid forecast number.") from None
    if not isfinite(number):
        raise InvalidForecastPayload("Invalid forecast number.")
    return number


def _integer(value: object, minimum: int, maximum: Optional[int] = None) -> int:
    if (
        type(value) is not int
        or value < minimum
        or (maximum is not None and value > maximum)
    ):
        raise InvalidForecastPayload("Invalid forecast integer.")
    return value


def _zone(value: object) -> ZoneInfo:
    try:
        return ZoneInfo(_text(value, 255))
    except (ZoneInfoNotFoundError, ValueError):
        raise InvalidForecastPayload("Invalid forecast timezone.") from None


def _aware_utc(value: datetime) -> datetime:
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise InvalidForecastPayload("Forecast timestamp must be timezone-aware.")
    return value.astimezone(timezone.utc)


def _timestamp(value: object) -> datetime:
    raw = _text(value, 64)
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        raise InvalidForecastPayload("Invalid forecast timestamp.") from None
    if parsed.utcoffset() != timedelta(0):
        raise InvalidForecastPayload("Cached forecast timestamp must be UTC.")
    return parsed.astimezone(timezone.utc)


def _date(value: object) -> date:
    raw = _text(value, 10)
    try:
        parsed = date.fromisoformat(raw)
    except ValueError:
        raise InvalidForecastPayload("Invalid forecast date.") from None
    if parsed.isoformat() != raw:
        raise InvalidForecastPayload("Invalid forecast date.")
    return parsed


def _decode_weather(value: object) -> DailyWeather:
    obj = _object(value, _WEATHER_FIELDS)
    values = {name: _number(obj[name]) for name in _WEATHER_FIELDS}
    if (
        not -273.15
        <= values["temperature_min_c"]
        <= values["temperature_mean_c"]
        <= values["temperature_max_c"]
        or values["wind_max_kmh"] < 0
        or not 0 <= values["wind_direction_deg"] < 360
        or values["pressure_mean_hpa"] <= 0
        or values["pressure_range_hpa"] < 0
    ):
        raise InvalidForecastPayload("Weather values are outside valid ranges.")
    return DailyWeather(**values)


def _score(value: object) -> float:
    number = _number(value)
    if not 0 <= number <= 100:
        raise InvalidForecastPayload("Invalid suitability score.")
    return number


def _decode_suitability(value: object, weather: DailyWeather) -> Suitability:
    obj = _object(value, _SUITABILITY_FIELDS)
    version = _integer(obj["formula_version"], 1)
    if version != FORMULA_VERSION:
        raise InvalidForecastPayload("Unsupported suitability formula version.")

    score = _score(obj["score"])
    try:
        category = SuitabilityCategory(_text(obj["category"], 32))
    except ValueError:
        raise InvalidForecastPayload("Invalid suitability category.") from None
    if category != classify_suitability(score):
        raise InvalidForecastPayload("Suitability score and category do not match.")

    suitability = Suitability(
        score=score,
        category=category,
        recommendation=_text(obj["recommendation"], 512),
        temperature_score=_score(obj["temperature_score"]),
        wind_score=_score(obj["wind_score"]),
        pressure_score=_score(obj["pressure_score"]),
        formula_version=version,
    )

    expected = calculate_suitability(
        t=weather.temperature_mean_c,
        v=weather.wind_max_kmh,
        p=weather.pressure_range_hpa,
    )
    score_pairs = (
        (suitability.temperature_score, expected.temperature_score),
        (suitability.wind_score, expected.wind_score),
        (suitability.pressure_score, expected.pressure_score),
        (suitability.score, expected.score),
    )
    if suitability.category != expected.category or any(
        not isclose(actual, calculated, rel_tol=0.0, abs_tol=_SCORE_ABSOLUTE_TOLERANCE)
        for actual, calculated in score_pairs
    ):
        raise InvalidForecastPayload("Cached suitability does not match weather data.")
    if suitability.recommendation != expected.recommendation:
        raise InvalidForecastPayload(
            "Cached suitability recommendation does not match weather data."
        )
    return suitability


def _decode_day(value: object) -> FishingDay:
    obj = _object(
        value, ("date", "valid_hours", "expected_hours", "weather", "suitability")
    )
    day = _date(obj["date"])
    expected = _integer(obj["expected_hours"], 0, 25)
    valid = _integer(obj["valid_hours"], 0, expected)
    raw_weather = obj["weather"]
    raw_suitability = obj["suitability"]
    if raw_weather is None and raw_suitability is None:
        return FishingDay(WeatherDay(day, valid, expected, None), None)
    if raw_weather is None or raw_suitability is None:
        raise InvalidForecastPayload(
            "Weather data and suitability must both be available."
        )
    if expected == 0 or 4 * valid < 3 * expected:
        raise InvalidForecastPayload(
            "Insufficient observations for an available weather day."
        )
    weather = _decode_weather(raw_weather)
    return FishingDay(
        WeatherDay(day, valid, expected, weather),
        _decode_suitability(raw_suitability, weather),
    )


def _decode_forecast(value: object) -> FishingForecast:
    obj = _object(value, ("fetched_at", "timezone", "days"))
    fetched_at = _timestamp(obj["fetched_at"])
    zone_name = _text(obj["timezone"], 255)
    zone = _zone(zone_name)
    raw_days = obj["days"]
    if not isinstance(raw_days, list) or len(raw_days) != FORECAST_DAYS:
        raise InvalidForecastPayload("Invalid number of forecast days.")
    days = tuple(_decode_day(item) for item in raw_days)
    if any(
        (right.day.date - left.day.date).days != 1
        for left, right in zip(days, days[1:])
    ):
        raise InvalidForecastPayload("Forecast dates must be consecutive and ordered.")
    local_fetch_date = fetched_at.astimezone(zone).date()
    if (local_fetch_date - days[0].day.date).days not in (0, 1):
        raise InvalidForecastPayload("Forecast dates do not match its timestamp.")
    if not any(item.day.weather is not None for item in days):
        raise InvalidForecastPayload("Forecast has no usable weather data.")
    return FishingForecast(fetched_at, zone_name, days)


def serialize_forecast(forecast: FishingForecast) -> bytes:
    """Encode the complete forecast as validated UTF-8 JSON for the binary cache."""
    try:
        days = []
        for item in forecast.days:
            day = item.day
            suitability = None
            if item.suitability is not None:
                suitability = asdict(item.suitability)
                suitability["category"] = item.suitability.category.value
            days.append(
                {
                    "date": day.date.isoformat(),
                    "valid_hours": day.valid_hours,
                    "expected_hours": day.expected_hours,
                    "weather": None if day.weather is None else asdict(day.weather),
                    "suitability": suitability,
                }
            )
        data = {
            "fetched_at": _aware_utc(forecast.fetched_at).isoformat(),
            "timezone": forecast.timezone,
            "days": days,
        }
        _decode_forecast(data)
        payload = json.dumps(
            data, ensure_ascii=False, allow_nan=False, separators=(",", ":")
        ).encode("utf-8")
    except InvalidForecastPayload:
        raise
    except (AttributeError, TypeError, ValueError, OverflowError, RecursionError):
        raise InvalidForecastPayload("Invalid fishing forecast.") from None
    if len(payload) > MAX_CACHED_FORECAST_BYTES:
        raise InvalidForecastPayload("Cached forecast is too large.")
    return payload


def _unique_object(pairs: list) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise InvalidForecastPayload("Duplicate forecast field.")
        result[key] = value
    return result


def _reject_constant(_value: str) -> None:
    raise InvalidForecastPayload("Non-finite forecast number.")


def deserialize_forecast(payload: bytes) -> FishingForecast:
    """Read cached JSON without trusting its type, size or contents."""
    if type(payload) is not bytes or not 0 < len(payload) <= MAX_CACHED_FORECAST_BYTES:
        raise InvalidForecastPayload("Invalid cached forecast size or type.")
    try:
        data = json.loads(
            payload.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
        )
        return _decode_forecast(data)
    except InvalidForecastPayload:
        raise
    except (ValueError, TypeError, OverflowError, RecursionError):
        raise InvalidForecastPayload("Invalid cached forecast JSON.") from None


def forecast_for_now(
    forecast: FishingForecast, now: datetime
) -> Optional[FishingForecast]:
    """Retain today and future local dates, without changing the cached timestamp."""
    local_today = _aware_utc(now).astimezone(_zone(forecast.timezone)).date()
    remaining = tuple(item for item in forecast.days if item.day.date >= local_today)
    if not any(item.day.weather is not None for item in remaining):
        return None
    return replace(forecast, days=remaining)
