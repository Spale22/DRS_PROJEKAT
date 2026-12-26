import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
import requests

from backend.infra.weather.open_meteo import (
    FORECAST_URL,
    MAX_RESPONSE_BYTES,
    OpenMeteoWeatherProvider,
)
from backend.services.errors import ValidationError
from backend.services.weather_breaker import WeatherProviderError

ZONE = ZoneInfo("Europe/Belgrade")
NOW = datetime(2026, 6, 1, 9, tzinfo=timezone.utc)


def payload_for(now=NOW, fixed_offset=False):
    first = now.astimezone(ZONE).date()
    start = datetime(first.year, first.month, first.day, tzinfo=ZONE).astimezone(
        timezone.utc
    )
    last = first + timedelta(days=5)
    end = datetime(last.year, last.month, last.day, tzinfo=ZONE).astimezone(
        timezone.utc
    )
    count = 120 if fixed_offset else int((end - start).total_seconds() / 3600)
    return {
        "timezone": "Europe/Belgrade",
        "hourly_units": {
            "time": "unixtime",
            "temperature_2m": "°C",
            "wind_speed_10m": "km/h",
            "wind_direction_10m": "°",
            "surface_pressure": "hPa",
        },
        "hourly": {
            "time": [
                int((start + timedelta(hours=i)).timestamp()) for i in range(count)
            ],
            "temperature_2m": [20.0] * count,
            "wind_speed_10m": [10.0] * count,
            "wind_direction_10m": [90.0] * count,
            "surface_pressure": [1000.0] * count,
        },
    }


class FakeResponse:
    def __init__(self, body, status=200):
        self.body = body
        self.status_code = status
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.closed = True

    def iter_content(self, chunk_size):
        for offset in range(0, len(self.body), chunk_size):
            yield self.body[offset : offset + chunk_size]


def make_provider(payload=None, *, now=NOW, status=200, body=None):
    if body is None:
        body = json.dumps(payload if payload is not None else payload_for(now)).encode()
    response = FakeResponse(body, status)
    calls = []

    def http_get(url, **kwargs):
        calls.append((url, kwargs))
        return response

    return (
        OpenMeteoWeatherProvider(http_get=http_get, clock=lambda: now),
        response,
        calls,
    )


def test_request_contract_and_daily_aggregation():
    data = payload_for()
    hourly = data["hourly"]
    hourly["temperature_2m"][0] = 8
    hourly["temperature_2m"][1] = 32
    hourly["wind_speed_10m"][2:4] = [15, 15]
    hourly["wind_direction_10m"][2:4] = [180, 270]
    hourly["surface_pressure"][0:2] = [998, 1002]
    provider, response, calls = make_provider(data)
    result = provider.get_forecast(44.8, 20.4)
    url, kwargs = calls[0]
    assert url == FORECAST_URL
    assert kwargs["timeout"] == (2.0, 5.0)
    assert kwargs["allow_redirects"] is False
    assert kwargs["stream"] is True
    assert kwargs["params"] == {
        "latitude": 44.8,
        "longitude": 20.4,
        "hourly": "temperature_2m,wind_speed_10m,wind_direction_10m,surface_pressure",
        "forecast_days": 5,
        "timezone": "auto",
        "timeformat": "unixtime",
        "temperature_unit": "celsius",
        "wind_speed_unit": "kmh",
    }
    assert response.closed
    assert result.fetched_at == NOW
    assert result.timezone == "Europe/Belgrade"
    assert len(result.days) == 5
    assert result.days[0].date == NOW.astimezone(ZONE).date()
    day = result.days[0]
    assert day.expected_hours == day.valid_hours == 24
    weather = day.weather
    assert weather.temperature_mean_c == 20
    assert weather.temperature_min_c == 8
    assert weather.temperature_max_c == 32
    assert weather.wind_max_kmh == 15
    assert weather.wind_direction_deg == 180
    assert weather.pressure_mean_hpa == 1000
    assert weather.pressure_range_hpa == 4


@pytest.mark.parametrize("missing,available", [(6, True), (7, False)])
def test_threshold_for_partial_day(missing, available):
    data = payload_for()
    data["hourly"]["temperature_2m"][:missing] = [None] * missing
    result = make_provider(data)[0].get_forecast(0, 0)
    day = result.days[0]
    assert day.valid_hours == 24 - missing
    assert (day.weather is not None) == available
    assert result.days[1].weather is not None


@pytest.mark.parametrize("value", [None, True, "10", float("nan"), float("inf"), -1])
def test_invalid_wind_sample_is_not_fabricated(value):
    data = payload_for()
    data["hourly"]["wind_speed_10m"][0] = value
    day = make_provider(data)[0].get_forecast(0, 0).days[0]
    assert day.valid_hours == 23
    assert day.weather.wind_max_kmh == 10


def test_entire_day_missing_is_marked_unavailable():
    data = payload_for()
    for array in data["hourly"].values():
        del array[24:48]
    result = make_provider(data)[0].get_forecast(0, 0)
    assert len(result.days) == 5
    assert result.days[1].valid_hours == 0
    assert result.days[1].weather is None


def test_no_usable_days_is_provider_failure():
    data = payload_for()
    data["hourly"]["surface_pressure"] = [None] * 120
    with pytest.raises(WeatherProviderError, match="Insufficient"):
        make_provider(data)[0].get_forecast(0, 0)


@pytest.mark.parametrize(
    "change",
    ["unit", "length", "timezone", "duplicate", "timestamp", "date", "missing"],
)
def test_schema_failures(change):
    data = payload_for()
    if change == "unit":
        data["hourly_units"]["wind_speed_10m"] = "m/s"
    elif change == "length":
        data["hourly"]["temperature_2m"].pop()
    elif change == "timezone":
        data["timezone"] = "Invalid/Timezone"
    elif change == "duplicate":
        data["hourly"]["time"][1] = data["hourly"]["time"][0]
    elif change == "timestamp":
        data["hourly"]["time"][0] = "not-a-timestamp"
    elif change == "date":
        data["hourly"]["time"] = [
            value - 86400 * 10 for value in data["hourly"]["time"]
        ]
    else:
        del data["hourly"]["surface_pressure"]
    with pytest.raises(WeatherProviderError):
        make_provider(data)[0].get_forecast(0, 0)


@pytest.mark.parametrize("status", [301, 400, 429, 500, 503])
def test_http_failure_without_redirect_or_retry(status):
    provider, response, calls = make_provider(status=status)
    with pytest.raises(WeatherProviderError, match=f"HTTP {status}"):
        provider.get_forecast(0, 0)
    assert len(calls) == 1 and response.closed


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(b"invalid json", id="invalid-json"),
        pytest.param(
            b"x" * (MAX_RESPONSE_BYTES + 1),
            id="oversized-body",
        ),
    ],
)
def test_invalid_or_oversized_body(body):
    provider, response, _ = make_provider(body=body)
    with pytest.raises(WeatherProviderError):
        provider.get_forecast(0, 0)
    assert response.closed


@pytest.mark.parametrize("error", [requests.Timeout, requests.ConnectionError])
def test_transport_failure(error):
    def fail(*args, **kwargs):
        raise error("network failure")

    provider = OpenMeteoWeatherProvider(http_get=fail)
    with pytest.raises(WeatherProviderError, match="connection failed"):
        provider.get_forecast(0, 0)


@pytest.mark.parametrize(
    "latitude,longitude", [(91, 0), (0, -181), (float("nan"), 0), (True, 0)]
)
def test_invalid_coordinates_do_not_call_http(latitude, longitude):
    provider, _, calls = make_provider()
    with pytest.raises(ValidationError):
        provider.get_forecast(latitude, longitude)
    assert not calls


def test_url_must_match_allowlist():
    with pytest.raises(ValueError, match="fixed"):
        OpenMeteoWeatherProvider(url="https://example.org/forecast")


@pytest.mark.parametrize(
    "now,expected",
    [
        (datetime(2026, 3, 28, 9, tzinfo=timezone.utc), 23),
        (datetime(2026, 10, 24, 9, tzinfo=timezone.utc), 25),
    ],
)
def test_dst_local_days_use_actual_expected_hours(now, expected):
    data = payload_for(now, fixed_offset=True)
    days = make_provider(data, now=now)[0].get_forecast(0, 0).days
    assert len(days) == 5
    assert days[1].expected_hours == days[1].valid_hours == expected
    assert all(day.weather is not None for day in days)
    assert days[-1].valid_hours == (23 if expected == 25 else 24)
