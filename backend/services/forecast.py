"""Read the current revision's cached forecast or request a background refresh."""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Protocol

from backend.services.cache import CacheUnavailable
from backend.services.catch_queries import ResourceId, parse_resource_id
from backend.services.errors import NotFound, ValidationError
from backend.services.job_queue import QueueUnavailable
from backend.services.weather_cache import WeatherCacheSnapshot, WeatherCacheState
from backend.services.weather_forecast import FishingForecast
from backend.services.weather_job import WeatherLocationReader
from backend.services.weather_serialization import (
    InvalidForecastPayload,
    deserialize_forecast,
    forecast_for_now,
)


@dataclass(frozen=True)
class ForecastResult:
    state: WeatherCacheState
    forecast: FishingForecast | None = None
    refresh_pending: bool = False


class ForecastCache(Protocol):
    def reserve_refresh(
        self, location_id: int, revision: int
    ) -> WeatherCacheSnapshot: ...


class ForecastService:
    def __init__(
        self,
        locations: WeatherLocationReader,
        cache: ForecastCache,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self._locations = locations
        self._cache = cache
        self._clock = clock

    def read(self, location_id: ResourceId) -> ForecastResult:
        try:
            ident = parse_resource_id(location_id, "location_id")
        except ValidationError:
            raise NotFound("Lokacija nije pronađena.") from None
        location = self._locations.read(ident)
        if location is None:
            raise NotFound("Lokacija nije pronađena.")

        try:
            snapshot = self._cache.reserve_refresh(ident, location.revision)
        except (CacheUnavailable, QueueUnavailable):
            return ForecastResult(WeatherCacheState.UNAVAILABLE)

        forecast = None
        if snapshot.payload is not None and snapshot.state in (
            WeatherCacheState.FRESH,
            WeatherCacheState.STALE,
        ):
            try:
                forecast = forecast_for_now(
                    deserialize_forecast(snapshot.payload), self._clock()
                )
            except InvalidForecastPayload:
                pass

        if forecast is None and not snapshot.refresh_pending:
            return ForecastResult(WeatherCacheState.UNAVAILABLE)

        current = self._locations.read(ident)
        if current is None:
            raise NotFound("Lokacija nije pronađena.")
        if current.revision != location.revision:
            return ForecastResult(WeatherCacheState.UNAVAILABLE)

        if forecast is not None:
            return ForecastResult(snapshot.state, forecast, snapshot.refresh_pending)
        return ForecastResult(WeatherCacheState.PENDING, refresh_pending=True)
