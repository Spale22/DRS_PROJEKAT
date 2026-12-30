"""Read admin page items and totals from the same real MySQL statement."""

from datetime import datetime

import pytest
from sqlalchemy import event

from backend.infra.persistence.admin_author_requests import SqlAlchemyAdminAuthorRequests
from backend.infra.persistence.admin_users import SqlAlchemyAdminUsers
from backend.infra.persistence.models import RoleRequest, User
from test_users import profile

pytestmark = pytest.mark.mysql_only
STAMP = datetime(2026, 1, 1)


def user(session, email, role="fisher"):
    row = User(**profile(email=email, role=role, created_at=STAMP))
    session.add(row)
    session.flush()
    return row.id


def read_with_commit(database, read, write):
    statements = []
    with database.sessions() as reader:
        connection = reader.connection()

        def after_select(conn, cursor, statement, params, context, many):
            if statement.lstrip().upper().startswith("SELECT"):
                statements.append(statement)
                if len(statements) == 1:
                    with database.sessions.begin() as writer:
                        write(writer)

        event.listen(connection, "after_cursor_execute", after_select)
        try:
            result = read(reader)
        finally:
            event.remove(connection, "after_cursor_execute", after_select)
    assert len(statements) == 1
    assert "password_hash" not in statements[0].lower()
    return result


@pytest.mark.parametrize("change", ["insert", "role", "delete"])
def test_admin_users_page_is_coherent_during_concurrent_changes(user_database, change):
    db = user_database
    with db.sessions.begin() as session:
        first = user(session, "first@example.test")
        second = user(session, "second@example.test")

    def write(session):
        if change == "insert":
            user(session, "third@example.test")
        elif change == "role":
            session.get(User, second).role = "author"
        else:
            session.delete(session.get(User, second))

    result = read_with_commit(db, lambda s: SqlAlchemyAdminUsers(s).list("fisher", 1, 20), write)
    assert result.total == 2
    assert [item.id for item in result.items] == [str(second), str(first)]
    with db.sessions() as session:
        empty = SqlAlchemyAdminUsers(session).list("fisher", 10, 20)
        assert empty.items == ()
        assert empty.total == (3 if change == "insert" else 1)


@pytest.mark.parametrize("change", ["insert", "status", "delete"])
def test_admin_requests_page_is_coherent_during_concurrent_changes(user_database, change):
    db = user_database
    with db.sessions.begin() as session:
        admin = user(session, "admin@example.test", "admin")
        first = user(session, "first@example.test")
        second = user(session, "second@example.test")
        rows = [RoleRequest(user_id=identifier, status="pending", created_at=STAMP)
                for identifier in (first, second)]
        session.add_all(rows)
        session.flush()
        first_request, second_request = (row.id for row in rows)

    def write(session):
        if change == "insert":
            third = user(session, "third@example.test")
            session.add(RoleRequest(user_id=third, status="pending", created_at=STAMP))
        elif change == "status":
            row = session.get(RoleRequest, second_request)
            row.status = "approved"
            row.decided_at = STAMP
            row.decided_by = admin
            session.get(User, second).role = "author"
        else:
            session.delete(session.get(User, second))

    result = read_with_commit(db, lambda s: SqlAlchemyAdminAuthorRequests(s).list("pending", 1, 20), write)
    assert result.total == 2
    assert [item.id for item in result.items] == [str(second_request), str(first_request)]
    assert [item.requester.role for item in result.items] == ["fisher", "fisher"]
    with db.sessions() as session:
        empty = SqlAlchemyAdminAuthorRequests(session).list("pending", 10, 20)
        assert empty.items == ()
        assert empty.total == (3 if change == "insert" else 1)
