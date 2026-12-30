"""Business logic for an individual revision-aware weather refresh job."""

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Callable, Optional, Protocol

from backend.services.cache import CacheUnavailable
from backend.services.errors import Unavailable
from backend.services.resource_ids import is_resource_number
from backend.services.weather_cache import WeatherCacheService
from backend.services.weather_forecast import FishingForecastService
from backend.services.weather_serialization import forecast_for_now, serialize_forecast


@dataclass(frozen=True)
class WeatherLocation:
    revision: int
    latitude: float
    longitude: float


class WeatherLocationReader(Protocol):
    def read(self, location_id: int) -> Optional[WeatherLocation]:
        """Read the current committed coordinates and revision in a short SQL read."""
        ...


class WeatherJobOutcome(str, Enum):
    STORED = "stored"
    SKIPPED = "skipped"


class WeatherJobError(Unavailable):
    """A refresh job could not produce or store a usable forecast."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _validate_job(location_id: int, revision: int, job_id: str) -> None:
    if not is_resource_number(location_id):
        raise ValueError("Location ID must be a positive integer.")
    if type(revision) is not int or revision <= 0:
        raise ValueError("Weather revision must be a positive integer.")
    if type(job_id) is not str or not job_id or not job_id.isascii():
        raise ValueError("Invalid weather job ID.")


class WeatherJobService:
    def __init__(
        self,
        locations: WeatherLocationReader,
        forecast: FishingForecastService,
        cache: WeatherCacheService,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._locations = locations
        self._forecast = forecast
        self._cache = cache
        self._clock = clock

    def _current_location(
        self, location_id: int, revision: int, job_id: str
    ) -> Optional[WeatherLocation]:
        location = self._locations.read(location_id)
        if location is None or location.revision != revision:
            return None
        try:
            if not self._cache.is_current_job(location_id, revision, job_id):
                return None
        except CacheUnavailable:
            raise WeatherJobError(
                "Weather job ownership could not be verified."
            ) from None
        return location

    def run(self, location_id: int, revision: int, job_id: str) -> WeatherJobOutcome:
        """Execute in the background child, without creating a second process."""
        _validate_job(location_id, revision, job_id)
        original = self._current_location(location_id, revision, job_id)
        if original is None:
            return WeatherJobOutcome.SKIPPED

        forecast = self._forecast.calculate(original.latitude, original.longitude)
        payload = serialize_forecast(forecast)
        if forecast_for_now(forecast, self._clock()) is None:
            raise WeatherJobError("Forecast has no usable current or future days.")

        current = self._current_location(location_id, revision, job_id)
        if current != original:
            return WeatherJobOutcome.SKIPPED

        try:
            stored = self._cache.store_success(location_id, revision, payload, job_id)
        except CacheUnavailable:
            raise WeatherJobError("Weather forecast could not be cached.") from None
        return WeatherJobOutcome.STORED if stored else WeatherJobOutcome.SKIPPED


def record_weather_failure(
    cache: WeatherCacheService, location_id: int, revision: int, job_id: str
) -> bool:
    """Handle a failed or timed-out job without writing over its last good data."""
    _validate_job(location_id, revision, job_id)
    return cache.mark_failure(location_id, revision, job_id)
