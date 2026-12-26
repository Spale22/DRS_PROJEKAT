"""Registration persistence on the shared SQLAlchemy unit of work."""

from typing import NoReturn, Optional

from sqlalchemy import select
from sqlalchemy.exc import DBAPIError, IntegrityError, SQLAlchemyError, TimeoutError
from sqlalchemy.orm import Session, sessionmaker

from backend.domain.users import RegistrationData, UserRole
from backend.infra.persistence.models import User
from backend.infra.persistence.unit_of_work import SqlAlchemyUnitOfWork
from backend.services.errors import Conflict, Unavailable
from backend.services.identity import RegisteredUser
from backend.services.login import LoginAccount
from backend.services.authentication import UserIdentity


def _raise_registration_error(error: SQLAlchemyError) -> NoReturn:
    if isinstance(error, IntegrityError):
        if getattr(error.orig, "errno", None) == 1062 and "uq_users_email" in str(
            error.orig
        ):
            raise Conflict("Nalog sa ovom imejl adresom već postoji.") from None
    elif isinstance(error, (DBAPIError, TimeoutError)):
        raise Unavailable(
            "Registracija trenutno nije dostupna. Pokušajte ponovo kasnije."
        ) from None
    raise error


class SqlAlchemyRegistrationUsers:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, data: RegistrationData, password_hash: str) -> RegisteredUser:
        user = User(
            first_name=data.first_name,
            last_name=data.last_name,
            email=data.email,
            birth_date=data.birth_date,
            gender=data.gender,
            country=data.country,
            street=data.street,
            street_number=data.street_number,
            password_hash=password_hash,
            role=UserRole.FISHER.value,
            auth_version=1,
        )
        self._session.add(user)
        try:
            self._session.flush()
        except SQLAlchemyError as error:
            _raise_registration_error(error)
        return RegisteredUser(str(user.id), user.email, user.role)


class SqlAlchemyRegistrationUnitOfWork(SqlAlchemyUnitOfWork):
    @property
    def users(self) -> SqlAlchemyRegistrationUsers:
        return SqlAlchemyRegistrationUsers(self.session)

    def commit(self) -> None:
        try:
            super().commit()
        except SQLAlchemyError as error:
            _raise_registration_error(error)


class SqlAlchemyLoginAccounts:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def by_email(self, email: str) -> Optional[LoginAccount]:
        try:
            with self._sessions() as session:
                row = session.execute(
                    select(
                        User.id,
                        User.email,
                        User.role,
                        User.auth_version,
                        User.password_hash,
                    ).where(User.email == email)
                ).one_or_none()
        except (DBAPIError, TimeoutError):
            raise Unavailable(
                "Prijava trenutno nije dostupna. Pokušajte ponovo kasnije."
            ) from None
        # MySQL collation can equate different spellings. Use the same canonical
        # identity as the HMAC key, so aliases cannot bypass an account block.
        if row is None or row.email != email:
            return None
        return LoginAccount(str(row.id), row.role, row.auth_version, row.password_hash)


class SqlAlchemyIdentities:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def by_id(self, user_id: str) -> Optional[UserIdentity]:
        try:
            numeric_id = int(user_id)
        except (ValueError, TypeError):
            return None
        if str(numeric_id) != user_id or not 1 <= numeric_id <= 2**64 - 1:
            return None
        try:
            with self._sessions() as session:
                row = session.execute(
                    select(
                        User.id,
                        User.role,
                        User.auth_version,
                        User.email,
                        User.first_name,
                        User.last_name,
                    ).where(User.id == numeric_id)
                ).one_or_none()
        except (DBAPIError, TimeoutError):
            raise Unavailable(
                "Autentifikacija trenutno nije dostupna. Pokušajte ponovo kasnije."
            ) from None
        if row is None:
            return None
        return UserIdentity(
            str(row.id),
            row.role,
            row.auth_version,
            row.email,
            row.first_name,
            row.last_name,
        )
