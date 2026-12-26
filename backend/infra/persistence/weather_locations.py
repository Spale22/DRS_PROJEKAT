from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from backend.infra.persistence.models import Location
from backend.services.weather_job import WeatherLocation


class SqlAlchemyWeatherLocations:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def read(self, location_id: int) -> WeatherLocation | None:
        query = select(
            Location.weather_revision, Location.latitude, Location.longitude
        ).where(
            Location.id == location_id,
        )
        with self._sessions() as session:
            row = session.execute(query).one_or_none()
        if row is None:
            return None
        revision, latitude, longitude = row
        return WeatherLocation(revision, float(latitude), float(longitude))
