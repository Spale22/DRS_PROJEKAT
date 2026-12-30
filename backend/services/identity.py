"""Registration use case and the ports it needs."""

from dataclasses import dataclass
from datetime import date
from typing import Callable, Protocol

from backend.domain.users import InvalidRegistration, RegistrationData
from backend.services.errors import ValidationError
from backend.services.unit_of_work import UnitOfWork


@dataclass(frozen=True)
class RegisteredUser:
    id: str
    email: str
    role: str


class RegistrationUsers(Protocol):
    def add(self, data: RegistrationData, password_hash: str) -> RegisteredUser: ...


class RegistrationUnitOfWork(UnitOfWork, Protocol):
    @property
    def users(self) -> RegistrationUsers: ...


class RegistrationService:
    def __init__(
        self,
        uow_factory: Callable[[], RegistrationUnitOfWork],
        hash_password: Callable[[str], str],
        credential_budget: object | None = None,
        *,
        today: Callable[[], date] = date.today,
    ) -> None:
        self._uow_factory = uow_factory
        self._hash_password = hash_password
        self._credential_budget = credential_budget
        self._today = today

    def register(
        self, data: RegistrationData, *, client_ip: str | None = None
    ) -> RegisteredUser:
        try:
            validated = data.validated(self._today())
        except InvalidRegistration as error:
            raise ValidationError(str(error), error.fields) from None
        if self._credential_budget is not None:
            self._credential_budget.check_registration(client_ip or "")
        password_hash = self._hash_password(validated.password)
        with self._uow_factory() as uow:
            user = uow.users.add(validated, password_hash)
            uow.commit()
        return user
