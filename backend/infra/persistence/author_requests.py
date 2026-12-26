"""Author request persistence uses the same transaction as the locked identity."""

from sqlalchemy import func, select

from backend.infra.persistence.models import RoleRequest
from backend.infra.persistence.profile import (
    SqlAlchemyProfileUnitOfWork,
    profile_errors,
)
from backend.services.author_requests import AuthorRequest, AuthorRequestPage


def request_of(row: RoleRequest) -> AuthorRequest:
    return AuthorRequest(
        str(row.id), row.status, row.rejection_reason, row.created_at, row.decided_at
    )


class SqlAlchemyAuthorRequests:
    def __init__(self, session):
        self._session = session

    def has_pending(self, user_id: str) -> bool:
        with profile_errors():
            return (
                self._session.scalar(
                    select(RoleRequest.id)
                    .where(
                        RoleRequest.user_id == int(user_id),
                        RoleRequest.status == "pending",
                    )
                    .limit(1)
                )
                is not None
            )

    def create(self, user_id: str) -> AuthorRequest:
        row = RoleRequest(user_id=int(user_id))
        with profile_errors():
            self._session.add(row)
            self._session.flush()
        return request_of(row)

    def history(self, user_id: str, page: int, page_size: int) -> AuthorRequestPage:
        own = RoleRequest.user_id == int(user_id)
        with profile_errors():
            total = self._session.scalar(
                select(func.count()).select_from(RoleRequest).where(own)
            )
            rows = self._session.scalars(
                select(RoleRequest)
                .where(own)
                .order_by(RoleRequest.created_at.desc(), RoleRequest.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).all()
            pending = self.has_pending(user_id)
        return AuthorRequestPage(
            tuple(request_of(row) for row in rows), page, page_size, total, pending
        )


class SqlAlchemyAuthorRequestUnitOfWork(SqlAlchemyProfileUnitOfWork):
    @property
    def requests(self) -> SqlAlchemyAuthorRequests:
        return SqlAlchemyAuthorRequests(self.session)
