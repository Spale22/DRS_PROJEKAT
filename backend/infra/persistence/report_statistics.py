from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError, TimeoutError
from sqlalchemy.orm import Session, sessionmaker

from backend.domain.users import UserRole
from backend.infra.persistence.models import Location, User
from backend.services.errors import Unavailable
from backend.services.report_statistics import SiteStatistics


class SqlAlchemySiteStatistics:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def read(self) -> SiteStatistics:
        def users_in_role(role: UserRole):
            return (
                select(func.count(User.id))
                .where(User.role == role.value)
                .scalar_subquery()
            )

        query = select(
            users_in_role(UserRole.AUTHOR),
            users_in_role(UserRole.FISHER),
            select(func.count(Location.id)).scalar_subquery(),
        )
        try:
            with self._sessions() as session:
                authors, fishers, locations = session.execute(query).one()
        except (DBAPIError, TimeoutError):
            raise Unavailable("Statistika trenutno nije dostupna.") from None
        return SiteStatistics(authors=authors, fishers=fishers, locations=locations)
