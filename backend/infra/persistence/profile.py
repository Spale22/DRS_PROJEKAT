"""Private profile persistence using the existing users table and unit of work."""

from contextlib import contextmanager

from sqlalchemy import select
from sqlalchemy.exc import DBAPIError, IntegrityError, TimeoutError

from backend.infra.persistence.models import User
from backend.infra.persistence.unit_of_work import SqlAlchemyUnitOfWork
from backend.services.authentication import CurrentUser, Unauthenticated
from backend.services.errors import Conflict, Unavailable
from backend.services.profile import Profile


@contextmanager
def profile_errors():
    try:
        yield
    except IntegrityError as error:
        if getattr(error.orig, "errno", None) == 1062 and "uq_users_email" in str(
            error.orig
        ):
            raise Conflict("Nalog sa ovom imejl adresom već postoji.") from None
        raise
    except (DBAPIError, TimeoutError) as error:
        if getattr(getattr(error, "orig", None), "errno", None) in (1205, 1213):
            raise Conflict("Podaci su istovremeno menjani. Pokušajte ponovo.") from None
        raise Unavailable("Profil trenutno nije dostupan. Pokušajte ponovo.") from None


def profile_of(user: User) -> Profile:
    return Profile(
        str(user.id),
        user.email,
        user.first_name,
        user.last_name,
        user.birth_date,
        user.gender,
        user.country,
        user.street,
        user.street_number,
        user.role,
        user.created_at,
    )


class SqlAlchemyProfileUsers:
    def __init__(self, session):
        self._session = session

    def account(self, actor: CurrentUser, *, lock=False) -> User:
        statement = (
            select(User)
            .where(User.id == int(actor.id))
            .execution_options(populate_existing=True)
        )
        if lock:
            statement = statement.with_for_update()
        with profile_errors():
            user = self._session.scalar(statement)
        if (
            user is None
            or user.auth_version != actor.auth_version
            or user.role != actor.role
        ):
            raise Unauthenticated()
        return user

    def read(self, actor: CurrentUser, *, lock=False) -> Profile:
        return profile_of(self.account(actor, lock=lock))

    def update(self, actor: CurrentUser, changes: dict) -> Profile:
        user = self.account(actor, lock=True)
        for key, value in changes.items():
            setattr(user, key, value)
        with profile_errors():
            self._session.flush()
        return profile_of(user)


class SqlAlchemyProfileUnitOfWork(SqlAlchemyUnitOfWork):
    @property
    def users(self) -> SqlAlchemyProfileUsers:
        return SqlAlchemyProfileUsers(self.session)

    def commit(self):
        with profile_errors():
            super().commit()
