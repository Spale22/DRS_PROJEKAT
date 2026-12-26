"""HTTP representation of asynchronous fishing forecasts."""

from dataclasses import asdict
from datetime import timezone

from flask import Blueprint, jsonify

from backend.api.authentication import get_active_user
from backend.services.fishing_config import FORECAST_RETRY_AFTER_SECONDS
from backend.services.forecast import ForecastService
from backend.services.weather_cache import WeatherCacheState
from backend.services.weather_forecast import FishingDay


def _day_json(item: FishingDay) -> dict:
    day = item.day
    score = None if item.suitability is None else asdict(item.suitability)
    if score is not None:
        score["category"] = item.suitability.category.value
    return {
        "date": day.date.isoformat(),
        "valid_hours": day.valid_hours,
        "expected_hours": day.expected_hours,
        "weather": None if day.weather is None else asdict(day.weather),
        "suitability": score,
    }


def forecast_blueprint(service: ForecastService) -> Blueprint:
    blueprint = Blueprint("forecast", __name__)

    @blueprint.after_request
    def no_store(response):
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @blueprint.get("/locations/<location_id>/forecast")
    def forecast(location_id: str):
        get_active_user()
        result = service.read(location_id)
        if result.state == WeatherCacheState.PENDING:
            response = jsonify(
                status=result.state.value,
                retry_after_seconds=FORECAST_RETRY_AFTER_SECONDS,
            )
            response.headers["Retry-After"] = str(FORECAST_RETRY_AFTER_SECONDS)
            return response, 202

        data = result.forecast
        message = {
            WeatherCacheState.FRESH: None,
            WeatherCacheState.STALE: "Prikazani su poslednji dostupni podaci.",
            WeatherCacheState.UNAVAILABLE: "Prognoza trenutno nije dostupna.",
        }[result.state]
        return jsonify(
            status=result.state.value,
            fetched_at=None
            if data is None
            else data.fetched_at.astimezone(timezone.utc)
            .isoformat()
            .replace("+00:00", "Z"),
            timezone=None if data is None else data.timezone,
            days=[] if data is None else [_day_json(item) for item in data.days],
            message=message,
            refresh_pending=result.refresh_pending,
        )

    return blueprint
