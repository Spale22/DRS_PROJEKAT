"""A user's author requests; administrative decisions are a separate use case."""

from dataclasses import dataclass
from datetime import datetime
import logging
from typing import Callable, Optional, Protocol

from backend.services.authentication import CurrentUser
from backend.services.errors import Conflict, Forbidden, Unavailable, ValidationError
from backend.services.profile import ProfileUsers
from backend.services.realtime import EventPublisher, ROLE_REQUEST_CREATED
from backend.services.unit_of_work import UnitOfWork


LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class AuthorRequest:
    id: str
    status: str
    rejection_reason: Optional[str]
    created_at: datetime
    decided_at: Optional[datetime]


@dataclass(frozen=True)
class AuthorRequestPage:
    items: tuple[AuthorRequest, ...]
    page: int
    page_size: int
    total: int
    has_pending: bool


def validate_pagination(page: int, page_size: int) -> None:
    if (
        type(page) is not int
        or not 1 <= page <= 1_000_000
        or type(page_size) is not int
        or not 1 <= page_size <= 50
    ):
        raise ValidationError("Paginacija nije ispravna.")


class AuthorRequests(Protocol):
    def has_pending(self, user_id: str) -> bool: ...

    def create(self, user_id: str) -> AuthorRequest: ...

    def history(self, user_id: str, page: int, page_size: int) -> AuthorRequestPage: ...


class AuthorRequestUnitOfWork(UnitOfWork, Protocol):
    @property
    def users(self) -> ProfileUsers: ...

    @property
    def requests(self) -> AuthorRequests: ...


class AuthorRequestService:
    def __init__(
        self,
        uow_factory: Callable[[], AuthorRequestUnitOfWork],
        publisher: EventPublisher,
    ):
        self._uow_factory = uow_factory
        self._publisher = publisher

    def history(
        self, actor: CurrentUser, page: int = 1, page_size: int = 20
    ) -> AuthorRequestPage:
        if actor.role not in ("fisher", "author"):
            raise Forbidden("Nemate pristup istoriji zahteva za autora.")
        validate_pagination(page, page_size)
        with self._uow_factory() as uow:
            uow.users.read(actor)
            return uow.requests.history(actor.id, page, page_size)

    def create(self, actor: CurrentUser) -> AuthorRequest:
        if actor.role != "fisher":
            raise Forbidden("Samo ribolovac može podneti zahtev za autora.")
        with self._uow_factory() as uow:
            # Creation and future decisions lock this same current user row.
            uow.users.read(actor, lock=True)
            if uow.requests.has_pending(actor.id):
                raise Conflict("Već imate zahtev za autora na čekanju.")
            result = uow.requests.create(actor.id)
            uow.commit()
        try:
            delivered = self._publisher.publish_event(
                ROLE_REQUEST_CREATED, {"request_id": result.id}
            )
        except Unavailable:
            delivered = False
        if not delivered:
            LOGGER.warning(
                "Author request was committed; real-time event delivery was not confirmed."
            )
        return result
