"""Password changes: short reads, hashing outside SQL and atomic revocation."""

import logging
from typing import Callable, Protocol

from backend.services.authentication import CurrentUser, SessionStore
from backend.services.errors import Unavailable, ValidationError
from backend.services.realtime import EventPublisher, SESSION_REVOKED
from backend.services.unit_of_work import UnitOfWork


LOGGER = logging.getLogger(__name__)


class PasswordUsers(Protocol):
    def password_hash(self, actor: CurrentUser) -> str: ...

    def change_password(
        self, actor: CurrentUser, expected_hash: str, new_hash: str
    ) -> None: ...


class PasswordUnitOfWork(UnitOfWork, Protocol):
    @property
    def users(self) -> PasswordUsers: ...


class PasswordService:
    def __init__(
        self,
        uow_factory: Callable[[], PasswordUnitOfWork],
        verify_password: Callable[[str, str], bool],
        hash_password: Callable[[str], str],
        sessions: SessionStore,
        publisher: EventPublisher,
        credential_budget: object | None = None,
    ):
        self._uow_factory = uow_factory
        self._verify = verify_password
        self._hash = hash_password
        self._sessions = sessions
        self._publisher = publisher
        self._credential_budget = credential_budget

    def change(
        self, actor: CurrentUser, current_password: str, new_password: str
    ) -> None:
        errors = {}
        if (
            not isinstance(current_password, str)
            or not 1 <= len(current_password) <= 128
        ):
            errors["current_password"] = (
                "Unesite trenutnu lozinku od najviše 128 znakova."
            )
        if (
            not isinstance(new_password, str)
            or not 8 <= len(new_password) <= 128
            or not new_password.strip()
        ):
            errors["new_password"] = "Nova lozinka mora imati od 8 do 128 znakova."
        if errors:
            raise ValidationError("Podaci za promenu lozinke nisu ispravni.", errors)

        if self._credential_budget is not None:
            self._credential_budget.check_password(actor.id)

        with self._uow_factory() as uow:
            original = uow.users.password_hash(actor)
        # Do not hold a connection or row lock during either expensive scrypt operation.
        matches = self._verify(original, current_password)
        if self._credential_budget is not None:
            self._credential_budget.finish_password(
                actor.id, succeeded=matches
            )
        if not matches:
            raise ValidationError(
                "Trenutna lozinka nije ispravna.",
                {"current_password": "Trenutna lozinka nije ispravna."},
            )
        replacement = self._hash(new_password)
        with self._uow_factory() as uow:
            uow.users.change_password(actor, original, replacement)
            uow.commit()

        # SQL auth_version already invalidates every old access/refresh token.
        # Cleanup is best effort; remaining SID records expire on their original TTL.
        try:
            self._sessions.revoke(actor.session_id)
        except Unavailable:
            LOGGER.warning("Password committed; current SID cleanup unavailable.")
        self._publisher.publish_event(SESSION_REVOKED, {"session_id": actor.session_id})
