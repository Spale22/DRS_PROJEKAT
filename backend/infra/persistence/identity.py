"""Registration persistence on the shared SQLAlchemy unit of work."""

from typing import NoReturn

from sqlalchemy.exc import DBAPIError, IntegrityError, SQLAlchemyError, TimeoutError
from sqlalchemy.orm import Session

from backend.domain.users import RegistrationData, UserRole
from backend.infra.persistence.models import User
from backend.infra.persistence.unit_of_work import SqlAlchemyUnitOfWork
from backend.services.errors import Conflict, Unavailable
from backend.services.identity import RegisteredUser


def _raise_registration_error(error: SQLAlchemyError) -> NoReturn:
    if isinstance(error, IntegrityError):
        if getattr(error.orig, "errno", None) == 1062 and "uq_users_email" in str(error.orig):
            raise Conflict("Nalog sa ovom imejl adresom već postoji.") from None
    elif isinstance(error, (DBAPIError, TimeoutError)):
        raise Unavailable("Registracija trenutno nije dostupna. Pokušajte ponovo kasnije.") from None
    raise error


class SqlAlchemyRegistrationUsers:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, data: RegistrationData, password_hash: str) -> RegisteredUser:
        user = User(
            first_name=data.first_name, last_name=data.last_name, email=data.email,
            birth_date=data.birth_date, gender=data.gender, country=data.country,
            street=data.street, street_number=data.street_number,
            password_hash=password_hash, role=UserRole.FISHER.value, auth_version=1,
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
