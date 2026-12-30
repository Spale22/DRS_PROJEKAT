"""Admin queries and coordinated resource deletion in the caller's SQL UoW."""

from sqlalchemy import delete, func, select, true

from backend.infra.persistence.catches import delete_user_catches
from backend.infra.persistence.models import Comment, Location, User
from backend.infra.persistence.profile import (
    SqlAlchemyProfileUnitOfWork,
    profile_errors,
)
from backend.services.admin_users import AdminUser, AdminUserPage
from backend.services.authentication import Unauthenticated
from backend.services.errors import NotFound


def admin_user_of(user: User) -> AdminUser:
    return AdminUser(
        str(user.id),
        user.first_name,
        user.last_name,
        user.email,
        user.role,
        user.created_at,
    )


class SqlAlchemyAdminUsers:
    def __init__(self, session):
        self._session = session

    def list(self, role: str, page: int, page_size: int) -> AdminUserPage:
        filters = () if role == "all" else (User.role == role,)
        # Join an aggregate (always one row) to a limited page in one statement.
        page_rows = (
            select(
                User.id, User.first_name, User.last_name, User.email,
                User.role, User.created_at,
            )
            .where(*filters)
            .order_by(User.created_at.desc(), User.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .subquery()
        )
        total_rows = (
            select(func.count(User.id).label("total")).where(*filters).subquery()
        )
        query = (
            select(total_rows.c.total, *page_rows.c)
            .select_from(total_rows.outerjoin(page_rows, true()))
            .order_by(page_rows.c.created_at.desc(), page_rows.c.id.desc())
        )
        with profile_errors():
            rows = self._session.execute(query).mappings().all()
        return AdminUserPage(
            tuple(
                AdminUser(
                    str(row["id"]), row["first_name"], row["last_name"],
                    row["email"], row["role"], row["created_at"],
                )
                for row in rows if row["id"] is not None
            ),
            page,
            page_size,
            int(rows[0]["total"]),
        )

    def lock_target(self, actor, user_id: str) -> AdminUser:
        with profile_errors():
            locked = {}
            for identity_id in sorted({int(actor.id), int(user_id)}):
                locked[identity_id] = self._session.scalar(
                    select(User)
                    .where(User.id == identity_id)
                    .execution_options(populate_existing=True)
                    .with_for_update()
                )
            admin = locked[int(actor.id)]
            if (
                admin is None
                or admin.role != "admin"
                or admin.auth_version != actor.auth_version
            ):
                raise Unauthenticated()
            target = locked[int(user_id)]
            if target is None:
                raise NotFound("Korisnik nije pronađen.")
            return admin_user_of(target)

    def admin_count(self) -> int:
        # The actor is still locked and cannot concurrently be deleted/demoted.
        # Together with the self-delete guard this preserves a surviving admin,
        # including when two administrators attempt to delete each other.
        with profile_errors():
            return self._session.scalar(
                select(func.count()).select_from(User).where(User.role == "admin")
            )

    def delete_resources(self, user_id: str) -> None:
        with profile_errors():
            delete_user_catches(self._session, int(user_id))
            self._session.execute(
                delete(Comment).where(Comment.user_id == int(user_id))
            )
            self._session.execute(
                delete(Location).where(Location.author_id == int(user_id))
            )

    def delete_account(self, user_id: str) -> None:
        with profile_errors():
            result = self._session.execute(delete(User).where(User.id == int(user_id)))
            if result.rowcount != 1:
                raise NotFound("Korisnik nije pronađen.")


class SqlAlchemyAdminUserUnitOfWork(SqlAlchemyProfileUnitOfWork):
    @property
    def accounts(self) -> SqlAlchemyAdminUsers:
        return SqlAlchemyAdminUsers(self.session)
