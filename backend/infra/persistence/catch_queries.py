"""SQLAlchemy projections for catch records and statistics."""

from contextlib import contextmanager
from typing import Iterator, Mapping, Optional

from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError, TimeoutError
from sqlalchemy.orm import Session, sessionmaker

from backend.infra.persistence.models import (
    Catch,
    CatchImage,
    FishSpecies,
    Location,
    User,
)
from backend.services.catch_queries import (
    CatchRecord,
    LocationCatchCount,
    SpeciesCatchCount,
)
from backend.services.errors import Unavailable
from backend.services.resource_ids import ResourceId, parse_resource_id


def _catch_projection():
    has_image = (
        select(CatchImage.owner_id)
        .where(CatchImage.owner_id == Catch.id)
        .exists()
        .label("has_image")
    )
    return (
        select(
            Catch.id,
            Catch.location_id,
            Location.name.label("location_name"),
            Catch.species_id,
            FishSpecies.name.label("species_name"),
            Catch.user_id,
            User.first_name.label("fisher_first_name"),
            User.last_name.label("fisher_last_name"),
            Catch.weight_kg,
            Catch.length_cm,
            Catch.caught_on,
            has_image,
        )
        .select_from(Catch)
        .join(Location, Location.id == Catch.location_id)
        .join(FishSpecies, FishSpecies.id == Catch.species_id)
        .outerjoin(User, User.id == Catch.user_id)
    )


def _record_query():
    return _catch_projection().order_by(Catch.weight_kg.desc(), Catch.id.asc()).limit(1)


def _record_from_row(row: Mapping) -> CatchRecord:
    return CatchRecord(
        id=str(row["id"]),
        location_id=str(row["location_id"]),
        location_name=row["location_name"],
        species_id=str(row["species_id"]),
        species_name=row["species_name"],
        user_id=str(row["user_id"]) if row["user_id"] is not None else None,
        fisher_first_name=row["fisher_first_name"],
        fisher_last_name=row["fisher_last_name"],
        weight_kg=row["weight_kg"],
        length_cm=row["length_cm"],
        caught_on=row["caught_on"],
        has_image=bool(row["has_image"]),
    )


def _species_counts_query():
    catch_count = func.count(Catch.id).label("catch_count")
    return (
        select(
            FishSpecies.id.label("species_id"),
            FishSpecies.name.label("species_name"),
            catch_count,
        )
        .select_from(Catch)
        .join(FishSpecies, FishSpecies.id == Catch.species_id)
        .group_by(FishSpecies.id, FishSpecies.name)
        .order_by(catch_count.desc(), FishSpecies.name.asc(), FishSpecies.id.asc())
    )


def _species_count_from_row(row: Mapping) -> SpeciesCatchCount:
    return SpeciesCatchCount(
        species_id=str(row["species_id"]),
        species_name=row["species_name"],
        catch_count=int(row["catch_count"]),
    )


class SqlAlchemyCatchQueries:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    @contextmanager
    def _read_session(self) -> Iterator[Session]:
        try:
            with self._sessions() as session:
                yield session
        except (DBAPIError, TimeoutError):
            raise Unavailable("Podaci o ulovima trenutno nisu dostupni.") from None

    def _read_record(self, query) -> Optional[CatchRecord]:
        with self._read_session() as session:
            row = session.execute(query).mappings().one_or_none()
            return None if row is None else _record_from_row(row)

    def get_record(self, location_id: ResourceId) -> Optional[CatchRecord]:
        numeric_id = parse_resource_id(location_id, "location_id")
        return self._read_record(_record_query().where(Catch.location_id == numeric_id))

    def get_author_location_record(
        self, author_id: ResourceId
    ) -> Optional[CatchRecord]:
        numeric_id = parse_resource_id(author_id, "author_id")
        return self._read_record(
            _record_query().where(Location.author_id == numeric_id)
        )

    def count(self) -> int:
        with self._read_session() as session:
            return int(session.execute(select(func.count(Catch.id))).scalar_one())

    def counts_by_species(self) -> list[SpeciesCatchCount]:
        with self._read_session() as session:
            rows = session.execute(_species_counts_query()).mappings()
            return [_species_count_from_row(row) for row in rows]

    def most_caught_species(self) -> Optional[SpeciesCatchCount]:
        with self._read_session() as session:
            row = (
                session.execute(_species_counts_query().limit(1))
                .mappings()
                .one_or_none()
            )
            return None if row is None else _species_count_from_row(row)

    def counts_by_author_locations(
        self, author_id: ResourceId
    ) -> list[LocationCatchCount]:
        numeric_id = parse_resource_id(author_id, "author_id")
        query = (
            select(
                Location.id.label("location_id"),
                Location.name.label("location_name"),
                func.count(Catch.id).label("catch_count"),
            )
            .select_from(Location)
            .outerjoin(Catch, Catch.location_id == Location.id)
            .where(Location.author_id == numeric_id)
            .group_by(Location.id, Location.name)
            .order_by(Location.id.asc())
        )
        with self._read_session() as session:
            rows = session.execute(query).mappings()
            return [
                LocationCatchCount(
                    location_id=str(row["location_id"]),
                    location_name=row["location_name"],
                    catch_count=int(row["catch_count"]),
                )
                for row in rows
            ]
