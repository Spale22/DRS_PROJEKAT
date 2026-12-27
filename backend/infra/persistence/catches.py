"""SQLAlchemy catch operations and transactional dependent-image storage."""

from contextlib import contextmanager

from sqlalchemy import delete, func, select, true
from sqlalchemy.exc import DBAPIError, IntegrityError, TimeoutError
from sqlalchemy.orm import Session

from backend.infra.media.images import validate_image_input
from backend.infra.persistence.catch_queries import (
    _catch_projection,
    _record_from_row,
    _record_query,
)
from backend.infra.persistence.image_storage import ImageStorage
from backend.infra.persistence.models import Catch, CatchImage, FishSpecies, Location
from backend.infra.persistence.profile import SqlAlchemyProfileUsers
from backend.infra.persistence.unit_of_work import SqlAlchemyUnitOfWork
from backend.services.catches import CatchPage
from backend.services.errors import Conflict, NotFound, Unavailable, ValidationError
from backend.services.resource_ids import is_resource_number


def delete_user_catches(session: Session, user_id: int) -> None:
    """Delete a user's catches using the caller's transaction."""
    if not is_resource_number(user_id):
        raise ValueError("User ID must be a positive integer.")
    session.execute(delete(Catch).where(Catch.user_id == user_id))


@contextmanager
def _catch_errors():
    try:
        yield
    except IntegrityError:
        raise Conflict("Podaci ulova su u međuvremenu promenjeni.") from None
    except (DBAPIError, TimeoutError) as error:
        if getattr(getattr(error, "orig", None), "errno", None) in (1205, 1213):
            raise Conflict("Podaci su istovremeno menjani. Pokušajte ponovo.") from None
        raise Unavailable("Podaci o ulovima trenutno nisu dostupni.") from None


class SqlAlchemyCatches:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._images = ImageStorage(session)

    def require_location(self, location_id: int, *, lock: bool = False) -> None:
        query = select(Location.id).where(Location.id == location_id)
        if lock:
            query = query.with_for_update()
        with _catch_errors():
            if self._session.scalar(query) is None:
                raise NotFound("Lokacija nije pronađena.")

    def require_species(self, species_id: int) -> None:
        with _catch_errors():
            if (
                self._session.scalar(
                    select(FishSpecies.id)
                    .where(FishSpecies.id == species_id)
                    .with_for_update(read=True)
                )
                is None
            ):
                raise ValidationError(
                    "Vrsta ribe nije dostupna.",
                    {"species_id": "Izaberite postojeću vrstu ribe."},
                )

    def _page(self, predicate, page: int, page_size: int) -> CatchPage:
        page_rows = (
            _catch_projection()
            .where(predicate)
            .order_by(Catch.caught_on.desc(), Catch.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .subquery()
        )
        total_rows = (
            select(func.count(Catch.id).label("total")).where(predicate).subquery()
        )
        query = (
            select(total_rows.c.total, *page_rows.c)
            .select_from(total_rows.outerjoin(page_rows, true()))
            .order_by(page_rows.c.caught_on.desc(), page_rows.c.id.desc())
        )
        with _catch_errors():
            rows = self._session.execute(query).mappings().all()
            items = tuple(
                _record_from_row(row) for row in rows if row["id"] is not None
            )
            return CatchPage(items, page, page_size, int(rows[0]["total"]))

    def list_by_location(
        self, location_id: int, page: int, page_size: int
    ) -> CatchPage:
        return self._page(Catch.location_id == location_id, page, page_size)

    def list_by_user(self, user_id: int, page: int, page_size: int) -> CatchPage:
        return self._page(Catch.user_id == user_id, page, page_size)

    def record(self, location_id: int):
        with _catch_errors():
            row = (
                self._session.execute(
                    _record_query().where(Catch.location_id == location_id)
                )
                .mappings()
                .one_or_none()
            )
            return None if row is None else _record_from_row(row)

    def _get(self, catch_id: int, *, lock: bool = False) -> Catch:
        query = (
            select(Catch)
            .where(Catch.id == catch_id)
            .execution_options(populate_existing=True)
        )
        if lock:
            query = query.with_for_update()
        with _catch_errors():
            row = self._session.scalar(query)
            if row is None:
                raise NotFound("Ulov nije pronađen.")
            return row

    def read_owner(self, catch_id: int) -> str | None:
        row = self._get(catch_id)
        return None if row.user_id is None else str(row.user_id)

    def lock_owner(self, catch_id: int) -> str | None:
        row = self._get(catch_id, lock=True)
        return None if row.user_id is None else str(row.user_id)

    def _record(self, catch_id: int):
        row = (
            self._session.execute(_catch_projection().where(Catch.id == catch_id))
            .mappings()
            .one()
        )
        return _record_from_row(row)

    def create(self, location_id: int, user_id: int, fields: dict, image):
        with _catch_errors():
            row = Catch(location_id=location_id, user_id=user_id, **fields)
            self._session.add(row)
            self._session.flush()
            if image is not None:
                self._images.store(CatchImage, row.id, image)
                self._session.flush()
            return self._record(row.id)

    def update(self, catch_id: int, fields: dict, image, remove_image: bool):
        with _catch_errors():
            row = self._get(catch_id)
            for key, value in fields.items():
                setattr(row, key, value)
            if image is not None:
                self._images.store(CatchImage, catch_id, image)
            elif remove_image:
                self._images.delete(CatchImage, catch_id)
            self._session.flush()
            return self._record(catch_id)

    def delete(self, catch_id: int) -> None:
        with _catch_errors():
            self._session.delete(self._get(catch_id))
            self._session.flush()

    def read_image(self, catch_id: int):
        with _catch_errors():
            self._get(catch_id)
            image = self._images.read(CatchImage, catch_id)
            if image is not None:
                try:
                    validate_image_input(image)
                except ValidationError:
                    raise Unavailable("Slika ulova trenutno nije dostupna.") from None
            return image


class SqlAlchemyCatchUnitOfWork(SqlAlchemyUnitOfWork):
    @property
    def users(self) -> SqlAlchemyProfileUsers:
        return SqlAlchemyProfileUsers(self.session)

    @property
    def catches(self) -> SqlAlchemyCatches:
        return SqlAlchemyCatches(self.session)

    def commit(self) -> None:
        with _catch_errors():
            super().commit()
