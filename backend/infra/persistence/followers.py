from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from backend.infra.persistence.models import Follow
from backend.services.catch_queries import parse_resource_id


class SqlAlchemyFollowers:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def list_follower_ids(self, location_id: str) -> list[str]:
        numeric_id = parse_resource_id(location_id, "location_id")
        query = select(Follow.user_id).where(Follow.location_id == numeric_id)
        with self._sessions() as session:
            return [str(user_id) for user_id in session.scalars(query)]
