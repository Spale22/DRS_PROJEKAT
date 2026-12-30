from __future__ import annotations

from typing import TYPE_CHECKING

from redis import Redis

from backend.bootstrap.config import JobSettings, WeatherSettings
from backend.infra.persistence.weather_locations import SqlAlchemyWeatherLocations
from backend.infra.redis.cache import RedisCache
from backend.infra.redis.jobs import RqJobQueue
from backend.infra.redis.weather_breaker import RedisBreakerStore
from backend.infra.redis.weather_cache import (
    RedisWeatherForecastWriter,
    RedisWeatherLockStore,
)
from backend.infra.weather.open_meteo import OpenMeteoWeatherProvider
from backend.services.weather_breaker import WeatherCircuitBreaker
from backend.services.weather_cache import WeatherCacheService
from backend.services.weather_forecast import FishingForecastService
from backend.services.weather_job import WeatherJobService, record_weather_failure

if TYPE_CHECKING:
    from backend.bootstrap.jobs import JobResources


def build_weather_cache(
    redis: Redis,
    settings: WeatherSettings,
    jobs: JobSettings,
) -> WeatherCacheService:
    settings.validate_reservation(jobs)
    return WeatherCacheService(
        RedisCache(redis),
        RedisWeatherLockStore(redis),
        RqJobQueue(redis, settings=jobs),
        RedisWeatherForecastWriter(redis),
        settings.cache,
    )


def run_weather_job(
    resources: JobResources, location_id: int, revision: int, reserved_id: str
) -> None:
    if reserved_id != resources.job_id:
        raise ValueError("Weather reservation does not match the RQ job ID.")
    settings = resources.settings.weather
    forecast = FishingForecastService(
        OpenMeteoWeatherProvider(
            connect_timeout=settings.connect_timeout,
            read_timeout=settings.read_timeout,
        ),
        WeatherCircuitBreaker(
            RedisBreakerStore(resources.redis),
            failure_threshold=settings.failure_threshold,
            open_seconds=settings.open_seconds,
        ),
    )
    WeatherJobService(
        SqlAlchemyWeatherLocations(resources.database.sessions),
        forecast,
        build_weather_cache(resources.redis, settings, resources.settings.jobs),
    ).run(location_id, revision, resources.job_id)


def handle_weather_failure(
    redis: Redis, job_id: str, location_id: int, revision: int, reserved_id: str
) -> None:
    if reserved_id == job_id:
        cache = build_weather_cache(
            redis, WeatherSettings.from_env(), JobSettings.from_env()
        )
        record_weather_failure(cache, location_id, revision, job_id)
