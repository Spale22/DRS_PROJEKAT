"""Adapt the shared weather location reader to the REST failure contract."""

from sqlalchemy.exc import DBAPIError, TimeoutError
from sqlalchemy.orm import Session, sessionmaker

from backend.infra.persistence.weather_locations import SqlAlchemyWeatherLocations
from backend.services.errors import Unavailable
from backend.services.weather_job import WeatherLocation


class ForecastLocations:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._reader = SqlAlchemyWeatherLocations(sessions)

    def read(self, location_id: int) -> WeatherLocation | None:
        try:
            return self._reader.read(location_id)
        except (DBAPIError, TimeoutError):
            raise Unavailable("Podaci lokacije trenutno nisu dostupni.") from None
