from sqlalchemy import func, select, true
from sqlalchemy.exc import DBAPIError, TimeoutError
from sqlalchemy.orm import Session, sessionmaker

from backend.domain.users import UserRole
from backend.infra.persistence.catch_queries import (
    _species_count_from_row,
    _species_counts_query,
)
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

        site = select(
            users_in_role(UserRole.AUTHOR).label("authors"),
            users_in_role(UserRole.FISHER).label("fishers"),
            select(func.count(Location.id)).scalar_subquery().label("locations"),
        ).subquery()
        # Sum all species groups before LIMIT selects the winner. The outer
        # join keeps the site counts available even with no recorded catches.
        counts = _species_counts_query()
        total = func.sum(counts.selected_columns.catch_count).over()
        winner = (
            counts.add_columns(total.label("total_catches")).limit(1).subquery()
        )
        query = select(site, winner).select_from(site.outerjoin(winner, true()))
        try:
            with self._sessions() as session:
                row = session.execute(query).mappings().one()
        except (DBAPIError, TimeoutError):
            raise Unavailable("Statistika trenutno nije dostupna.") from None
        return SiteStatistics(
            authors=row["authors"],
            fishers=row["fishers"],
            locations=row["locations"],
            total_catches=int(row["total_catches"] or 0),
            most_common_species=(
                _species_count_from_row(row) if row["species_id"] is not None else None
            ),
        )
