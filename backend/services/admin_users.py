"""Administrative user listing and transactional account deletion."""

from dataclasses import dataclass
from datetime import datetime
import logging
import re
from typing import Callable, Protocol

from backend.services.authentication import CurrentUser
from backend.services.author_requests import validate_pagination
from backend.services.errors import (
    Conflict,
    Forbidden,
    NotFound,
    Unavailable,
    ValidationError,
)
from backend.services.profile import ProfileUsers
from backend.services.ranking_cache import RankingChange
from backend.services.unit_of_work import UnitOfWork


LOGGER = logging.getLogger(__name__)
DELETION_MODES = ("account_only", "with_resources")


@dataclass(frozen=True)
class AdminUser:
    id: str
    first_name: str
    last_name: str
    email: str
    role: str
    created_at: datetime


@dataclass(frozen=True)
class AdminUserPage:
    items: tuple[AdminUser, ...]
    page: int
    page_size: int
    total: int


@dataclass(frozen=True)
class DeletedUser:
    id: str
    mode: str


class AdminUsers(Protocol):
    def list(self, role: str, page: int, page_size: int) -> AdminUserPage: ...

    def lock_target(self, actor: CurrentUser, user_id: str) -> AdminUser:
        """Lock actor/target in ID order and recheck the actor's SQL identity."""
        ...

    def admin_count(self) -> int: ...

    def delete_resources(self, user_id: str) -> None: ...

    def delete_account(self, user_id: str) -> None: ...


class AdminUserUnitOfWork(UnitOfWork, Protocol):
    @property
    def users(self) -> ProfileUsers: ...

    @property
    def accounts(self) -> AdminUsers: ...


class AdminUserService:
    def __init__(
        self,
        uow_factory: Callable[[], AdminUserUnitOfWork],
        invalidate: Callable[[RankingChange], bool],
    ):
        self._uow_factory = uow_factory
        self._invalidate = invalidate

    @staticmethod
    def _require_admin(actor: CurrentUser) -> None:
        if actor.role != "admin":
            raise Forbidden("Samo administrator može upravljati korisnicima.")

    def list(
        self, actor: CurrentUser, role: str = "all", page: int = 1, page_size: int = 20
    ) -> AdminUserPage:
        self._require_admin(actor)
        validate_pagination(page, page_size)
        if role not in ("all", "fisher", "author", "admin"):
            raise ValidationError("Uloga korisnika nije ispravna.")
        with self._uow_factory() as uow:
            uow.users.read(actor)
            return uow.accounts.list(role, page, page_size)

    def delete(self, actor: CurrentUser, user_id: str, mode: str) -> DeletedUser:
        self._require_admin(actor)
        if (
            not isinstance(user_id, str)
            or re.fullmatch(r"[1-9][0-9]{0,19}", user_id) is None
            or int(user_id) > 2**64 - 1
        ):
            raise NotFound("Korisnik nije pronađen.")
        if mode not in DELETION_MODES:
            raise ValidationError(
                "Izaberite režim brisanja.",
                {"mode": "Izaberite account_only ili with_resources."},
            )
        with self._uow_factory() as uow:
            target = uow.accounts.lock_target(actor, user_id)
            if target.id == actor.id:
                raise Forbidden("Ne možete obrisati sopstveni nalog.")
            if target.role == "admin" and uow.accounts.admin_count() <= 1:
                raise Conflict("Poslednji administrator ne može biti obrisan.")
            if mode == "with_resources":
                uow.accounts.delete_resources(target.id)
            uow.accounts.delete_account(target.id)
            uow.commit()
        # SQL existence checks reject every old access/refresh token and WS
        # identity. Existing SID records retain their original expiry; no scan.
        try:
            invalidated = self._invalidate(RankingChange.USER_DELETED)
        except Unavailable:
            invalidated = False
        if not invalidated:
            LOGGER.warning("User deletion committed; ranking invalidation unavailable.")
        return DeletedUser(target.id, mode)
