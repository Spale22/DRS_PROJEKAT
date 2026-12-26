"""Public identity and one page of published locations in the same SQL snapshot."""

from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError, TimeoutError
from sqlalchemy.orm import Session, sessionmaker

from backend.domain.users import UserRole
from backend.infra.persistence.author_ranking import author_scores
from backend.infra.persistence.models import Location, LocationImage, User, UserImage
from backend.services.author_profiles import AuthorDetails, PublishedLocation
from backend.services.errors import Unavailable


class SqlAlchemyAuthorProfiles:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def read(
        self, author_id: int, page: int, page_size: int
    ) -> Optional[AuthorDetails]:
        scores = author_scores(author_id)
        owned = Location.author_id == author_id
        total = select(func.count(Location.id)).where(owned).scalar_subquery()
        locations = (
            select(Location.id, Location.author_id, Location.name, Location.water_type)
            .where(owned)
            .order_by(Location.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .subquery()
        )
        query = (
            select(
                User.id,
                User.first_name,
                User.last_name,
                User.created_at,
                UserImage.owner_id.is_not(None).label("has_image"),
                scores.c.average_rating,
                total.label("total"),
                locations.c.id.label("location_id"),
                locations.c.name,
                locations.c.water_type,
                LocationImage.owner_id.is_not(None).label("has_location_image"),
            )
            .select_from(User)
            .outerjoin(UserImage, UserImage.owner_id == User.id)
            .outerjoin(scores, scores.c.author_id == User.id)
            .outerjoin(locations, locations.c.author_id == User.id)
            .outerjoin(LocationImage, LocationImage.owner_id == locations.c.id)
            .where(User.id == author_id, User.role == UserRole.AUTHOR.value)
            .order_by(locations.c.id.desc())
        )
        try:
            with self._sessions() as session:
                rows = session.execute(query).all()
        except (DBAPIError, TimeoutError):
            raise Unavailable("Profil autora trenutno nije dostupan.") from None
        if not rows:
            return None
        author = rows[0]
        return AuthorDetails(
            id=str(author.id),
            first_name=author.first_name,
            last_name=author.last_name,
            created_at=author.created_at,
            has_image=bool(author.has_image),
            average_rating=float(author.average_rating)
            if author.average_rating is not None
            else None,
            total=author.total,
            locations=tuple(
                PublishedLocation(
                    str(row.location_id),
                    row.name,
                    row.water_type,
                    bool(row.has_location_image),
                )
                for row in rows
                if row.location_id is not None
            ),
        )
