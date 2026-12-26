import json
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

import pytest

from backend.domain.weather import FORMULA_VERSION, calculate_suitability
from backend.services.weather_forecast import FishingDay, FishingForecast
from backend.services.weather_provider import DailyWeather, WeatherDay
from backend.services.weather_serialization import (
    InvalidForecastPayload,
    MAX_CACHED_FORECAST_BYTES,
    deserialize_forecast,
    forecast_for_now,
    serialize_forecast,
)


def example_forecast():
    start = date(2026, 10, 24)
    weather = DailyWeather(20.25, 15, 25, 15, 180, 1000, 4)
    score = calculate_suitability(20.25, 15, 4)
    days = tuple(
        FishingDay(
            WeatherDay(
                start + timedelta(days=i),
                25 if i == 1 else 24,
                25 if i == 1 else 24,
                weather,
            ),
            score,
        )
        if i != 2
        else FishingDay(WeatherDay(start + timedelta(days=i), 3, 24, None), None)
        for i in range(5)
    )
    return FishingForecast(
        datetime(2026, 10, 24, 12, tzinfo=timezone.utc), "Europe/Belgrade", days
    )


def test_forecast_round_trip_preserves_complete_data():
    forecast = example_forecast()
    payload = serialize_forecast(forecast)

    assert type(payload) is bytes
    result = deserialize_forecast(payload)
    assert result == forecast
    assert result.days[1].day.expected_hours == 25
    assert result.days[0].suitability.score == forecast.days[0].suitability.score

    data = json.loads(payload)
    assert data["timezone"] == "Europe/Belgrade"
    assert data["fetched_at"] == "2026-10-24T12:00:00+00:00"
    assert data["days"][0]["date"] == "2026-10-24"
    assert data["days"][0]["weather"]["wind_direction_deg"] == 180
    assert data["days"][0]["suitability"]["formula_version"] == FORMULA_VERSION
    assert data["days"][2]["weather"] is None
    assert data["days"][2]["suitability"] is None


def test_serialization_normalizes_aware_timestamp_to_utc():
    forecast = example_forecast()
    aware = forecast.fetched_at.astimezone(timezone(timedelta(hours=2)))

    result = deserialize_forecast(
        serialize_forecast(replace(forecast, fetched_at=aware))
    )

    assert result.fetched_at == forecast.fetched_at
    assert result.fetched_at.utcoffset() == timedelta(0)
    assert json.loads(serialize_forecast(result))["fetched_at"].endswith("+00:00")


def test_filter_forecast_uses_location_date_not_utc_midnight():
    forecast = deserialize_forecast(serialize_forecast(example_forecast()))
    now = datetime(2026, 10, 24, 22, 30, tzinfo=timezone.utc)

    remaining = forecast_for_now(forecast, now)

    assert remaining is not None
    assert remaining.fetched_at == forecast.fetched_at
    assert remaining.timezone == forecast.timezone
    assert [item.day.date for item in remaining.days] == [
        date(2026, 10, 25),
        date(2026, 10, 26),
        date(2026, 10, 27),
        date(2026, 10, 28),
    ]
    assert remaining.days[1].day.weather is None
    assert remaining.days[1].suitability is None
    assert len(forecast.days) == 5


def test_no_valid_current_or_future_days_returns_none():
    forecast = example_forecast()
    unavailable = tuple(
        FishingDay(replace(item.day, weather=None), None) for item in forecast.days[1:]
    )
    only_first_day_usable = replace(forecast, days=(forecast.days[0], *unavailable))
    after_first_day = datetime(2026, 10, 25, 12, tzinfo=timezone.utc)
    after_all_days = datetime(2026, 10, 29, tzinfo=timezone.utc)

    assert forecast_for_now(only_first_day_usable, after_first_day) is None
    assert forecast_for_now(forecast, after_all_days) is None


def test_provider_request_crossing_local_midnight_is_representable():
    forecast = example_forecast()
    fetched_after_midnight = datetime(2026, 10, 24, 22, 0, 1, tzinfo=timezone.utc)
    crossing = replace(forecast, fetched_at=fetched_after_midnight)
    assert deserialize_forecast(serialize_forecast(crossing)) == crossing


def test_current_day_is_retained():
    forecast = example_forecast()
    now = datetime(2026, 10, 24, 12, tzinfo=timezone.utc)
    assert forecast_for_now(forecast, now) == forecast


@pytest.mark.parametrize(
    "payload",
    [
        b"",
        b"\xff",
        b"not json",
        b"[]",
        b"{}",
        b'{"timezone":"UTC","timezone":"Europe/Belgrade"}',
        b'{"score":NaN}',
        pytest.param(b"x" * (MAX_CACHED_FORECAST_BYTES + 1), id="oversized-payload"),
        "not bytes",
    ],
)
def test_invalid_cached_payload_is_rejected(payload):
    with pytest.raises(InvalidForecastPayload):
        deserialize_forecast(payload)


@pytest.mark.parametrize(
    "field, value",
    [
        ("fetched_at", "2026-10-24T12:00:00"),
        ("fetched_at", "2026-10-24T12:00:00+02:00"),
        ("timezone", "Not/A_Timezone"),
        ("days", []),
        ("days", None),
    ],
)
def test_invalid_forecast_top_level_fields(field, value):
    data = json.loads(serialize_forecast(example_forecast()))
    data[field] = value

    with pytest.raises(InvalidForecastPayload):
        deserialize_forecast(json.dumps(data).encode())


@pytest.mark.parametrize(
    "change",
    [
        lambda day: day.update(date="2026-09-01"),
        lambda day: day.update(valid_hours=26),
        lambda day: day.update(valid_hours=True),
        lambda day: day.update(valid_hours=1),
        lambda day: day.update(expected_hours=26),
        lambda day: day.update(weather=None),
        lambda day: day.update(suitability=None),
        lambda day: day["weather"].update(temperature_mean_c=1000),
        lambda day: day["weather"].update(wind_max_kmh=-1),
        lambda day: day["weather"].update(wind_direction_deg=360),
        lambda day: day["weather"].update(pressure_mean_hpa=0),
        lambda day: day["weather"].update(pressure_range_hpa=-1),
        lambda day: day["weather"].update(temperature_mean_c=float("inf")),
        lambda day: day["weather"].update(wind_max_kmh=True),
        lambda day: day["suitability"].update(score=101),
        lambda day: day["suitability"].update(category="unknown"),
        lambda day: day["suitability"].update(category="unfavorable"),
        lambda day: day["suitability"].update(temperature_score=-1),
        lambda day: day["suitability"].update(recommendation=""),
        lambda day: day["suitability"].update(formula_version=0),
    ],
)
def test_invalid_cached_day_is_rejected(change):
    data = json.loads(serialize_forecast(example_forecast()))
    change(data["days"][0])

    with pytest.raises(InvalidForecastPayload):
        deserialize_forecast(json.dumps(data).encode())


def test_consecutive_dates_far_from_fetch_timestamp_are_rejected():
    data = json.loads(serialize_forecast(example_forecast()))
    for index, item in enumerate(data["days"]):
        item["date"] = (date(2027, 1, 1) + timedelta(days=index)).isoformat()
    with pytest.raises(InvalidForecastPayload):
        deserialize_forecast(json.dumps(data).encode())


def test_invalid_unavailable_day_cannot_contain_a_score():
    data = json.loads(serialize_forecast(example_forecast()))
    data["days"][2]["suitability"] = data["days"][0]["suitability"]

    with pytest.raises(InvalidForecastPayload):
        deserialize_forecast(json.dumps(data).encode())


def test_all_unavailable_days_are_not_a_successful_forecast():
    forecast = example_forecast()
    days = tuple(
        FishingDay(replace(item.day, weather=None), None) for item in forecast.days
    )

    with pytest.raises(InvalidForecastPayload):
        serialize_forecast(replace(forecast, days=days))


def test_naive_timestamp_is_rejected_before_cache_write():
    forecast = example_forecast()
    naive = forecast.fetched_at.replace(tzinfo=None)
    with pytest.raises(InvalidForecastPayload):
        serialize_forecast(replace(forecast, fetched_at=naive))
    with pytest.raises(InvalidForecastPayload):
        forecast_for_now(forecast, naive)


def test_filtered_forecast_cannot_replace_the_complete_cache_payload():
    forecast = example_forecast()
    remaining = forecast_for_now(forecast, datetime(2026, 10, 26, tzinfo=timezone.utc))
    assert remaining is not None
    with pytest.raises(InvalidForecastPayload):
        serialize_forecast(remaining)


def test_cached_forecast_with_unsupported_formula_version_is_rejected():
    data = json.loads(serialize_forecast(example_forecast()))
    data["days"][0]["suitability"]["formula_version"] = FORMULA_VERSION + 1
    with pytest.raises(
        InvalidForecastPayload, match="Unsupported suitability formula version"
    ):
        deserialize_forecast(json.dumps(data).encode())


@pytest.mark.parametrize(
    "field, value",
    [
        ("temperature_score", 99.0),
        ("wind_score", 51.0),
        ("pressure_score", 79.0),
        ("score", 78.0),
    ],
)
def test_in_range_but_inconsistent_scores_are_rejected(field, value):
    data = json.loads(serialize_forecast(example_forecast()))
    data["days"][0]["suitability"][field] = value
    with pytest.raises(
        InvalidForecastPayload, match="Cached suitability does not match weather data"
    ):
        deserialize_forecast(json.dumps(data).encode())


@pytest.mark.parametrize(
    "changes",
    [
        {"temperature_min_c": 10.0, "temperature_mean_c": 14.0},
        {"wind_max_kmh": 16.0},
        {"pressure_range_hpa": 5.0},
    ],
    ids=["temperature", "wind", "pressure"],
)
def test_changed_weather_requires_matching_suitability(changes):
    data = json.loads(serialize_forecast(example_forecast()))
    data["days"][0]["weather"].update(changes)
    with pytest.raises(
        InvalidForecastPayload, match="Cached suitability does not match weather data"
    ):
        deserialize_forecast(json.dumps(data).encode())


def test_wind_direction_is_informational_and_does_not_change_suitability():
    forecast = example_forecast()
    data = json.loads(serialize_forecast(forecast))
    data["days"][0]["weather"]["wind_direction_deg"] = 270

    result = deserialize_forecast(json.dumps(data).encode())

    assert result.days[0].day.weather.wind_direction_deg == 270
    assert result.days[0].suitability == forecast.days[0].suitability


def test_inconsistent_suitability_is_rejected_before_serialization():
    forecast = example_forecast()
    first = forecast.days[0]
    changed = replace(first, suitability=replace(first.suitability, score=78.0))
    with pytest.raises(
        InvalidForecastPayload, match="Cached suitability does not match weather data"
    ):
        serialize_forecast(replace(forecast, days=(changed, *forecast.days[1:])))


def test_unsupported_formula_version_is_rejected_before_serialization():
    forecast = example_forecast()
    first = forecast.days[0]
    changed = replace(
        first,
        suitability=replace(first.suitability, formula_version=FORMULA_VERSION + 1),
    )
    with pytest.raises(
        InvalidForecastPayload, match="Unsupported suitability formula version"
    ):
        serialize_forecast(replace(forecast, days=(changed, *forecast.days[1:])))


def test_cached_forecast_with_inconsistent_recommendation_is_rejected():
    data = json.loads(serialize_forecast(example_forecast()))
    data["days"][0]["suitability"]["recommendation"] = "Consider another day."
    with pytest.raises(
        InvalidForecastPayload, match="Cached suitability recommendation does not match"
    ):
        deserialize_forecast(json.dumps(data).encode())


def test_inconsistent_recommendation_is_rejected_before_serialization():
    forecast = example_forecast()
    first = forecast.days[0]
    changed = replace(
        first,
        suitability=replace(first.suitability, recommendation="Consider another day."),
    )
    with pytest.raises(
        InvalidForecastPayload, match="Cached suitability recommendation does not match"
    ):
        serialize_forecast(replace(forecast, days=(changed, *forecast.days[1:])))
