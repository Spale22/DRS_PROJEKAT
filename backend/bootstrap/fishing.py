"""Compose catch and forecast API use cases using the existing shared adapters."""

from flask import Blueprint
from redis import Redis

from backend.api.catches import catches_blueprint
from backend.api.forecast import forecast_blueprint
from backend.bootstrap.config import Settings
from backend.bootstrap.weather_jobs import build_weather_cache
from backend.infra.media.images import process_image
from backend.infra.persistence.catches import SqlAlchemyCatchUnitOfWork
from backend.infra.persistence.database import Database
from backend.infra.persistence.forecast_locations import ForecastLocations
from backend.services.catches import CatchService
from backend.services.forecast import ForecastService
from backend.services.realtime import EventPublisher


def configure_fishing(
    api: Blueprint,
    database: Database,
    redis: Redis,
    settings: Settings,
    publisher: EventPublisher,
) -> None:
    api.register_blueprint(
        catches_blueprint(
            CatchService(
                lambda: SqlAlchemyCatchUnitOfWork(database.sessions),
                process_image=process_image,
                publisher=publisher,
            ),
            settings.allowed_origins,
        )
    )
    api.register_blueprint(
        forecast_blueprint(
            ForecastService(
                ForecastLocations(database.sessions),
                build_weather_cache(redis, settings.weather, settings.jobs),
            )
        )
    )
