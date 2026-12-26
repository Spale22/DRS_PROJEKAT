"""Serialize password changes with the same user lock as profile/admin writes."""

from backend.infra.persistence.profile import (
    SqlAlchemyProfileUsers,
    SqlAlchemyProfileUnitOfWork,
    profile_errors,
)
from backend.services.authentication import CurrentUser, Unauthenticated


class SqlAlchemyPasswordUsers(SqlAlchemyProfileUsers):
    def password_hash(self, actor: CurrentUser) -> str:
        return self.account(actor).password_hash

    def change_password(
        self, actor: CurrentUser, expected_hash: str, new_hash: str
    ) -> None:
        user = self.account(actor, lock=True)
        if user.password_hash != expected_hash:
            raise Unauthenticated()
        user.password_hash = new_hash
        user.auth_version += 1
        with profile_errors():
            self._session.flush()


class SqlAlchemyPasswordUnitOfWork(SqlAlchemyProfileUnitOfWork):
    @property
    def users(self) -> SqlAlchemyPasswordUsers:
        return SqlAlchemyPasswordUsers(self.session)
