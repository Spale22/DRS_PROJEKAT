"""SQL review shares the requester's lock with request creation and profile writes."""

from datetime import datetime, timezone

from sqlalchemy import func, select

from backend.infra.persistence.author_requests import request_of
from backend.infra.persistence.models import RoleRequest, User
from backend.infra.persistence.profile import (
    SqlAlchemyProfileUnitOfWork,
    profile_errors,
)
from backend.services.admin_author_requests import (
    AdminAuthorRequest,
    AdminAuthorRequestPage,
    Requester,
)
from backend.services.authentication import Unauthenticated
from backend.services.errors import Conflict, NotFound


def admin_request_of(row, user):
    item = request_of(row)
    return AdminAuthorRequest(
        item.id,
        item.status,
        item.rejection_reason,
        item.created_at,
        item.decided_at,
        Requester(str(user.id), user.first_name, user.last_name, user.email, user.role),
        str(row.decided_by) if row.decided_by is not None else None,
    )


class SqlAlchemyAdminAuthorRequests:
    def __init__(self, session):
        self._session = session

    def list(self, status, page, page_size):
        with profile_errors():
            total = self._session.scalar(
                select(func.count())
                .select_from(RoleRequest)
                .where(RoleRequest.status == status)
            )
            rows = self._session.execute(
                select(RoleRequest, User)
                .join(User, User.id == RoleRequest.user_id)
                .where(RoleRequest.status == status)
                .order_by(RoleRequest.created_at.desc(), RoleRequest.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).all()
        return AdminAuthorRequestPage(
            tuple(admin_request_of(row, user) for row, user in rows),
            page,
            page_size,
            total,
        )

    def decide(self, actor, request_id, decision, reason):
        with profile_errors():
            user_id = self._session.scalar(
                select(RoleRequest.user_id).where(RoleRequest.id == int(request_id))
            )
            if user_id is None:
                raise NotFound("Zahtev za autora nije pronađen.")
            # Individual primary-key reads enforce the same order for every caller.
            users = {}
            for identity_id in sorted({int(actor.id), user_id}):
                users[identity_id] = self._session.scalar(
                    select(User)
                    .where(User.id == identity_id)
                    .execution_options(populate_existing=True)
                    .with_for_update()
                )
            admin = users[int(actor.id)]
            if (
                admin is None
                or admin.role != "admin"
                or admin.auth_version != actor.auth_version
            ):
                raise Unauthenticated()
            requester = users[user_id]
            row = self._session.scalar(
                select(RoleRequest)
                .where(RoleRequest.id == int(request_id))
                .execution_options(populate_existing=True)
                .with_for_update()
            )
            if row is None or requester is None:
                raise NotFound("Zahtev za autora nije pronađen.")
            if (
                row.user_id != user_id
                or row.status != "pending"
                or requester.role != "fisher"
            ):
                raise Conflict("Zahtev više ne može biti obrađen. Osvežite listu.")
            if decision == "approved":
                requester.role = "author"
            row.status = decision
            row.rejection_reason = reason
            row.decided_by = int(actor.id)
            row.decided_at = datetime.now(timezone.utc).replace(tzinfo=None)
            self._session.flush()
            return admin_request_of(row, requester)


class SqlAlchemyAdminAuthorRequestUnitOfWork(SqlAlchemyProfileUnitOfWork):
    @property
    def requests(self):
        return SqlAlchemyAdminAuthorRequests(self.session)
