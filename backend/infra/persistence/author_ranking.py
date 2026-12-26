from typing import Optional

from sqlalchemy import Numeric, cast, func, select
from sqlalchemy.exc import DBAPIError, TimeoutError
from sqlalchemy.orm import Session, sessionmaker

from backend.domain.users import UserRole
from backend.infra.persistence.models import Location, Rating, User
from backend.services.author_ranking import RankedAuthor
from backend.services.errors import Unavailable


def author_scores(author_id: Optional[int] = None):
    """Keep extra precision in each location average before averaging per author."""
    locations = (
        select(
            Location.author_id,
            func.avg(cast(Rating.value, Numeric(24, 16))).label("average_rating"),
        )
        .select_from(Location)
        .join(Rating, Rating.location_id == Location.id)
        .where(Location.author_id.is_not(None))
        .group_by(Location.id, Location.author_id)
    )
    if author_id is not None:
        locations = locations.where(Location.author_id == author_id)
    scores = locations.subquery()
    return (
        select(
            scores.c.author_id,
            func.round(func.avg(scores.c.average_rating), 12).label("average_rating"),
            func.count().label("rated_location_count"),
        )
        .group_by(scores.c.author_id)
        .subquery()
    )


class SqlAlchemyAuthorRankings:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def top(self, limit: int) -> list[RankedAuthor]:
        scores = author_scores()
        query = (
            select(
                User.id,
                User.first_name,
                User.last_name,
                scores.c.average_rating,
                scores.c.rated_location_count,
            )
            .select_from(User)
            .join(scores, scores.c.author_id == User.id)
            .where(User.role == UserRole.AUTHOR.value)
            .order_by(
                scores.c.average_rating.desc(),
                scores.c.rated_location_count.desc(),
                User.id,
            )
            .limit(limit)
        )
        try:
            with self._sessions() as session:
                return [
                    RankedAuthor(
                        id=str(row.id),
                        first_name=row.first_name,
                        last_name=row.last_name,
                        average_rating=float(row.average_rating),
                        rated_location_count=row.rated_location_count,
                    )
                    for row in session.execute(query)
                ]
        except (DBAPIError, TimeoutError):
            raise Unavailable("Rangiranje autora trenutno nije dostupno.") from None
