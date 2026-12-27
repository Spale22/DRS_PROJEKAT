import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from flask import Flask

from backend.api.errors import register_error_handlers
from backend.api.forecast import forecast_blueprint
from backend.domain.weather import calculate_suitability
from backend.services.authentication import Unauthenticated
from backend.services.cache import CacheUnavailable
from backend.services.errors import Unavailable
from backend.services.fishing_config import FORECAST_RETRY_AFTER_SECONDS
from backend.services.forecast import ForecastService
from backend.services.job_queue import QueueUnavailable
from backend.services.weather_cache import WeatherCacheSnapshot, WeatherCacheState
from backend.services.weather_forecast import FishingDay, FishingForecast
from backend.services.weather_job import WeatherLocation
from backend.services.weather_provider import DailyWeather, FORECAST_DAYS, WeatherDay
from backend.services.weather_serialization import (
    deserialize_forecast,
    serialize_forecast,
)


NOW = datetime(2026, 12, 20, 12, tzinfo=timezone.utc)
LOCATION = WeatherLocation(3, 44.8, 20.4)
PATH = "/api/v1/locations/7/forecast"


def forecast_payload(now=NOW):
    weather = DailyWeather(20, 15, 25, 15, 180, 1000, 4)
    score = calculate_suitability(20, 15, 4)
    days = tuple(
        FishingDay(WeatherDay(now.date() + timedelta(days=i), 24, 24, weather), score)
        for i in range(FORECAST_DAYS)
    )
    return serialize_forecast(FishingForecast(now, "UTC", days))


@pytest.fixture
def api():
    locations = Mock()
    locations.read.return_value = LOCATION
    cache = Mock()
    service = ForecastService(locations, cache, clock=lambda: NOW)
    app = Flask(__name__)
    app.config["TESTING"] = True
    app.extensions["authentication"] = Mock()
    app.extensions["authentication"].current.return_value = SimpleNamespace(user=Mock())
    register_error_handlers(app)
    app.register_blueprint(forecast_blueprint(service), url_prefix="/api/v1")
    return app.test_client(), app, locations, cache


@pytest.mark.parametrize(
    "state,job",
    [
        (WeatherCacheState.FRESH, None),
        (WeatherCacheState.STALE, None),
        (WeatherCacheState.STALE, "job"),
    ],
)
def test_valid_forecast_response_is_200_and_preserves_scores(api, state, job):
    client, _, locations, cache = api
    cache.reserve_refresh.return_value = WeatherCacheSnapshot(
        state, forecast_payload(), job
    )
    response = client.get(PATH)
    assert response.status_code == 200
    assert response.json["status"] == state.value
    assert response.json["refresh_pending"] is bool(job)
    assert response.json["fetched_at"] == "2026-12-20T12:00:00Z"
    assert response.json["timezone"] == "UTC"
    assert len(response.json["days"]) == FORECAST_DAYS
    assert response.json["days"][0]["weather"]["wind_direction_deg"] == 180
    assert (
        response.json["days"][0]["suitability"]["score"]
        == calculate_suitability(20, 15, 4).score
    )
    assert response.headers["Cache-Control"] == "private, no-store"
    cache.reserve_refresh.assert_called_once_with(7, 3)
    assert locations.read.call_count == 2


def test_pending_response_has_retry_after_only_for_active_job(api):
    client, _, _, cache = api
    cache.reserve_refresh.return_value = WeatherCacheSnapshot(
        WeatherCacheState.PENDING, job_id="job"
    )
    response = client.get(PATH)
    assert response.status_code == 202
    assert response.json == {
        "status": "pending",
        "retry_after_seconds": FORECAST_RETRY_AFTER_SECONDS,
    }
    assert response.headers["Retry-After"] == str(FORECAST_RETRY_AFTER_SECONDS)


@pytest.mark.parametrize(
    "payload", [b"malformed", None, forecast_payload(NOW - timedelta(days=6))]
)
@pytest.mark.parametrize("job", [None, "job"])
def test_invalid_or_past_forecast_is_never_presented_as_valid(api, payload, job):
    client, _, _, cache = api
    cache.reserve_refresh.return_value = WeatherCacheSnapshot(
        WeatherCacheState.STALE, payload, job
    )
    response = client.get(PATH)
    if job:
        assert response.status_code == 202
        assert response.json["status"] == "pending"
    else:
        assert response.status_code == 200
        assert response.json["status"] == "unavailable"
        assert response.json["days"] == []
        assert response.json["fetched_at"] is None
        assert not response.json["refresh_pending"]


def test_past_days_are_removed_without_rewriting_fetched_at(api):
    client, _, _, cache = api
    cache.reserve_refresh.return_value = WeatherCacheSnapshot(
        WeatherCacheState.STALE, forecast_payload(NOW - timedelta(days=1))
    )
    response = client.get(PATH)
    assert response.status_code == 200
    assert len(response.json["days"]) == FORECAST_DAYS - 1
    assert response.json["days"][0]["date"] == NOW.date().isoformat()
    assert response.json["fetched_at"] == "2026-12-19T12:00:00Z"


@pytest.mark.parametrize("failure", [CacheUnavailable, QueueUnavailable])
def test_optional_cache_or_queue_failure_is_unavailable_not_503(api, failure):
    client, _, _, cache = api
    cache.reserve_refresh.side_effect = failure()
    response = client.get(PATH)
    assert response.status_code == 200
    assert response.json["status"] == "unavailable"
    assert not response.json["refresh_pending"]


def test_missing_location_authentication_and_sql_fail_before_scheduling(api):
    client, app, locations, cache = api
    locations.read.return_value = None
    assert client.get(PATH).status_code == 404
    locations.read.side_effect = Unavailable("SQL unavailable")
    assert client.get(PATH).status_code == 503
    app.extensions["authentication"].current.side_effect = Unauthenticated()
    assert client.get(PATH).status_code == 401
    cache.reserve_refresh.assert_not_called()


@pytest.mark.parametrize(
    "current,expected", [(None, 404), (WeatherLocation(4, 45, 20.4), 200)]
)
def test_concurrent_deletion_or_revision_change_discards_obsolete_forecast(
    api, current, expected
):
    client, _, locations, cache = api
    locations.read.side_effect = [LOCATION, current]
    cache.reserve_refresh.return_value = WeatherCacheSnapshot(
        WeatherCacheState.FRESH, forecast_payload()
    )
    response = client.get(PATH)
    assert response.status_code == expected
    if expected == 200:
        assert response.json["status"] == "unavailable"
        assert response.json["days"] == []


def test_rest_and_cached_days_share_exact_values_including_nulls_and_25_hours(api):
    client, _, _, cache = api
    weather = DailyWeather(20, 15, 25, 15, 180, 1000, 4)
    score = calculate_suitability(20, 15, 4)
    days = tuple(
        FishingDay(
            WeatherDay(
                NOW.date() + timedelta(days=i),
                25 if i == 0 else 24,
                25 if i == 0 else 24,
                weather,
            ),
            score,
        )
        if i != 1
        else FishingDay(WeatherDay(NOW.date() + timedelta(days=i), 3, 24, None), None)
        for i in range(FORECAST_DAYS)
    )
    forecast = FishingForecast(NOW, "UTC", days)
    payload = serialize_forecast(forecast)
    assert deserialize_forecast(payload) == forecast
    cache.reserve_refresh.return_value = WeatherCacheSnapshot(
        WeatherCacheState.FRESH, payload
    )
    response = client.get(PATH)
    assert response.status_code == 200
    cached = json.loads(payload)
    assert response.json["days"] == cached["days"]
    assert response.json["days"][0]["expected_hours"] == 25
    assert response.json["days"][1]["weather"] is None
    assert response.json["days"][1]["suitability"] is None
    assert cached["fetched_at"].endswith("+00:00")
    assert response.json["fetched_at"].endswith("Z")
