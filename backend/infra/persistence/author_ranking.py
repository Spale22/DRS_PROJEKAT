from sqlalchemy import Numeric, cast, func, select
from sqlalchemy.exc import DBAPIError, TimeoutError
from sqlalchemy.orm import Session, sessionmaker

from backend.domain.users import UserRole
from backend.infra.persistence.models import Location, Rating, User
from backend.services.author_ranking import RankedAuthor
from backend.services.errors import Unavailable


class SqlAlchemyAuthorRankings:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def top(self, limit: int) -> list[RankedAuthor]:
        location_scores = (
            select(
                Location.author_id,
                func.avg(cast(Rating.value, Numeric(24, 16))).label("average_rating"),
            )
            .select_from(Location)
            .join(Rating, Rating.location_id == Location.id)
            .where(Location.author_id.is_not(None))
            .group_by(Location.id, Location.author_id)
            .subquery()
        )
        # Keep extra precision in the inner average before comparing author scores.
        average_rating = func.round(func.avg(location_scores.c.average_rating), 12).label("average_rating")
        rated_location_count = func.count().label("rated_location_count")
        query = (
            select(User.id, User.first_name, User.last_name, average_rating, rated_location_count)
            .select_from(User)
            .join(location_scores, location_scores.c.author_id == User.id)
            .where(User.role == UserRole.AUTHOR.value)
            .group_by(User.id, User.first_name, User.last_name)
            .order_by(average_rating.desc(), rated_location_count.desc(), User.id)
            .limit(limit)
        )
        try:
            with self._sessions() as session:
                return [
                    RankedAuthor(
                        id=str(row.id), first_name=row.first_name, last_name=row.last_name,
                        average_rating=float(row.average_rating), rated_location_count=row.rated_location_count,
                    )
                    for row in session.execute(query)
                ]
        except (DBAPIError, TimeoutError):
            raise Unavailable("Rangiranje autora trenutno nije dostupno.") from None
