"""Administrator review of author requests and post-commit email scheduling."""

from dataclasses import dataclass
from typing import Callable, Optional, Protocol

from backend.services.authentication import CurrentUser
from backend.services.author_requests import AuthorRequest
from backend.services.email_queue import enqueue_email
from backend.services.errors import Forbidden, ValidationError
from backend.services.job_queue import JobQueue
from backend.services.mail import EmailKind
from backend.services.pagination import DEFAULT_PAGE_SIZE, validate_account_page
from backend.services.profile import ProfileUsers
from backend.services.ranking_cache import RankingChange
from backend.services.resource_ids import parse_resource_id
from backend.services.unit_of_work import UnitOfWork


@dataclass(frozen=True)
class Requester:
    id: str
    first_name: str
    last_name: str
    email: str
    role: str


@dataclass(frozen=True)
class AdminAuthorRequest(AuthorRequest):
    requester: Requester
    decided_by: Optional[str]


@dataclass(frozen=True)
class AdminAuthorRequestPage:
    items: tuple[AdminAuthorRequest, ...]
    page: int
    page_size: int
    total: int


@dataclass(frozen=True)
class AuthorDecision:
    request: AdminAuthorRequest
    email_queued: bool


def validate_decision(decision: str, reason: Optional[str]) -> Optional[str]:
    if decision not in ("approved", "rejected"):
        raise ValidationError(
            "Odluka nije ispravna.",
            {"decision": "Izaberite odobravanje ili odbijanje."},
        )
    if decision == "rejected":
        if (
            not isinstance(reason, str)
            or not reason.strip()
            or len(reason.strip()) > 1000
        ):
            raise ValidationError(
                "Razlog odbijanja nije ispravan.",
                {"reason": "Unesite razlog od 1 do 1000 znakova."},
            )
        return reason.strip()
    if reason is not None:
        raise ValidationError(
            "Odobravanje ne prima razlog odbijanja.",
            {"reason": "Izostavite razlog pri odobravanju."},
        )
    return None


class AdminAuthorRequests(Protocol):
    def list(
        self, status: str, page: int, page_size: int
    ) -> AdminAuthorRequestPage: ...

    def decide(
        self, actor: CurrentUser, request_id: str, decision: str, reason: Optional[str]
    ) -> AdminAuthorRequest:
        """Lock users in ID order, then request; recheck actor and pending state."""
        ...


class AdminAuthorRequestUnitOfWork(UnitOfWork, Protocol):
    @property
    def users(self) -> ProfileUsers: ...

    @property
    def requests(self) -> AdminAuthorRequests: ...


class AdminAuthorRequestService:
    def __init__(
        self,
        uow_factory: Callable[[], AdminAuthorRequestUnitOfWork],
        queue: JobQueue,
        invalidate: Callable[[RankingChange], bool],
    ):
        self._uow_factory = uow_factory
        self._queue = queue
        self._invalidate = invalidate

    @staticmethod
    def _require_admin(actor: CurrentUser) -> None:
        if actor.role != "admin":
            raise Forbidden("Samo administrator može razmatrati zahteve za autora.")

    def list(
        self,
        actor: CurrentUser,
        status: str = "pending",
        page: int = 1,
        page_size: int = DEFAULT_PAGE_SIZE,
    ) -> AdminAuthorRequestPage:
        self._require_admin(actor)
        validate_account_page(page, page_size)
        if status not in ("pending", "approved", "rejected"):
            raise ValidationError("Status zahteva nije ispravan.")
        with self._uow_factory() as uow:
            uow.users.read(actor)
            return uow.requests.list(status, page, page_size)

    def decide(
        self,
        actor: CurrentUser,
        request_id: str,
        decision: str,
        reason: Optional[str] = None,
    ) -> AuthorDecision:
        self._require_admin(actor)
        reason = validate_decision(decision, reason)
        with self._uow_factory() as uow:
            result = uow.requests.decide(actor, request_id, decision, reason)
            resource_id = parse_resource_id(result.id, "request_id")
            uow.commit()
        job_id = enqueue_email(self._queue, EmailKind.ROLE_DECISION, resource_id)
        if decision == "approved":
            self._invalidate(RankingChange.AUTHOR_PROFILE)
        return AuthorDecision(result, job_id is not None)
