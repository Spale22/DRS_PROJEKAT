"""SQL identity checks and a composition seam for B's image storage adapter."""

from typing import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.infra.persistence.models import User
from backend.infra.persistence.profile import (
    SqlAlchemyProfileUsers,
    SqlAlchemyProfileUnitOfWork,
    profile_errors,
)
from backend.services.errors import NotFound
from backend.services.profile_images import ProfileImages


class SqlAlchemyProfileImageUsers(SqlAlchemyProfileUsers):
    def role_of(self, user_id: str) -> str:
        with profile_errors():
            role = self._session.scalar(
                select(User.role).where(User.id == int(user_id))
            )
        if role is None:
            raise NotFound("Korisnik nije pronađen.")
        return role


class SqlAlchemyProfileImageUnitOfWork(SqlAlchemyProfileUnitOfWork):
    def __init__(self, sessions, images: Callable[[Session], ProfileImages]):
        super().__init__(sessions)
        self._images = images

    @property
    def users(self) -> SqlAlchemyProfileImageUsers:
        return SqlAlchemyProfileImageUsers(self.session)

    @property
    def images(self) -> ProfileImages:
        return self._images(self.session)
