"""Author request creation with the real migration, SQL, cookies, Redis and WS."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
from threading import Barrier, Event

from alembic import command
from alembic.script import ScriptDirectory
import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import event, func, inspect, select, text
from sqlalchemy.exc import DatabaseError, IntegrityError, OperationalError
from sqlalchemy.orm import Session
from wsproto.events import TextMessage

from backend.infra.persistence.author_requests import SqlAlchemyAuthorRequestUnitOfWork
from backend.infra.persistence.models import RoleRequest, User
from backend.services.authentication import CurrentUser, Unauthenticated
from test_auth_sessions_mysql import (
    ORIGIN,
    PASSWORD,
    access_headers,
    change_user,
    login,
    real_websocket,
    session_app,
    token_data,
)  # noqa: F401
from test_registration_mysql import payload
from test_users import profile


PATH = "/api/v1/me/author-requests"


def submit(client):
    return client.post(PATH, json={}, headers=access_headers(client))


def reject_for_test(database, request_id, reason="Dopunite profil."):
    # Test data for future decisions; there is no production decision endpoint yet.
    with database.sessions.begin() as session:
        row = session.get(RoleRequest, int(request_id))
        row.status, row.rejection_reason, row.decided_at = (
            "rejected",
            reason,
            datetime(2026, 12, 19, 12),
        )


def test_migration_preserves_existing_users_and_data_and_has_one_head(empty_mysql):
    database, config = empty_mysql
    heads = ScriptDirectory.from_config(config).get_heads()
    assert len(heads) == 1
    with database.engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "user_identities")
    with database.sessions.begin() as session:
        user = User(**profile())
        session.add(user)
        session.flush()
        user_id = user.id
    with database.engine.begin() as connection:
        config.attributes["connection"] = connection
        connection.execute(
            text("INSERT INTO fish_species(name) VALUES ('Preserved species')")
        )
        command.upgrade(config, "head")
        assert (
            connection.scalar(text("SELECT version_num FROM alembic_version"))
            == heads[0]
        )
        assert (
            connection.scalar(
                text("SELECT email FROM users WHERE id=:id"), {"id": user_id}
            )
            == "nikola@example.test"
        )
        assert (
            connection.scalar(text("SELECT name FROM fish_species"))
            == "Preserved species"
        )
        assert connection.scalar(text("SELECT COUNT(*) FROM role_requests")) == 0
        constraints = {
            fk["constrained_columns"][0]: fk
            for fk in inspect(connection).get_foreign_keys("role_requests")
        }
        assert constraints["user_id"]["options"]["ondelete"] == "CASCADE"
        assert constraints["decided_by"]["options"]["ondelete"] == "SET NULL"
        columns = {
            column["name"]: column
            for column in inspect(connection).get_columns("role_requests")
        }
        assert all(
            columns[name]["type"].unsigned for name in ("id", "user_id", "decided_by")
        )
        assert {
            index["name"] for index in inspect(connection).get_indexes("role_requests")
        } >= {"ix_role_requests_status_created_at", "ix_role_requests_user_id_status"}
        command.downgrade(config, "user_identities")
        assert not inspect(connection).has_table("role_requests")
        assert connection.scalar(text("SELECT COUNT(*) FROM users")) == 1
        command.upgrade(config, "head")
        assert (
            connection.scalar(text("SELECT version_num FROM alembic_version"))
            == heads[0]
        )
        assert inspect(connection).has_table("role_requests")


def test_submit_persists_pending_without_changing_identity_and_rejects_duplicate(
    session_app,
):
    app, client, database, _ = session_app
    assert login(client).status_code == 200
    before = client.get("/api/v1/me").json
    response = submit(client)
    assert (
        response.status_code == 201 and response.headers["Cache-Control"] == "no-store"
    )
    item = response.json["request"]
    assert set(item) == {"id", "status", "rejection_reason", "created_at", "decided_at"}
    assert (
        item["status"] == "pending"
        and item["rejection_reason"] is None
        and item["decided_at"] is None
    )
    assert item["created_at"].endswith("Z") and item["id"].isdigit()
    assert submit(client).status_code == 409
    history = client.get(PATH)
    assert history.json == {
        "items": [item],
        "page": 1,
        "page_size": 20,
        "total": 1,
        "has_pending": True,
    }
    assert history.headers["Cache-Control"] == "no-store"
    assert client.get("/api/v1/me").json == before
    with database.sessions() as session:
        row = session.get(RoleRequest, int(item["id"]))
        assert row.user_id == int(app.config["TEST_USER_ID"]) and row.decided_by is None
        user = session.get(User, row.user_id)
        assert user.role == "fisher" and user.auth_version == 1
    assert database.engine.pool.checkedout() == 0


def test_new_request_after_rejection_preserves_old_reason_and_stable_history(
    session_app,
):
    _, client, database, _ = session_app
    login(client)
    first = submit(client).json["request"]
    reject_for_test(database, first["id"], "Potrebno je više podataka.")
    second = submit(client).json["request"]
    assert second["id"] != first["id"]
    history = client.get(PATH + "?page_size=1").json
    assert history["total"] == 2 and history["has_pending"] is True
    assert history["items"][0]["id"] == second["id"]
    older = client.get(PATH + "?page=2&page_size=1").json
    assert older["has_pending"] is True
    assert older["items"][0]["status"] == "rejected"
    assert older["items"][0]["rejection_reason"] == "Potrebno je više podataka."
    assert client.get(PATH + "?page=3&page_size=1").json["items"] == []


def test_queries_and_payload_are_strict_and_cannot_choose_owner_or_status(session_app):
    _, client, database, _ = session_app
    login(client)
    for body in (
        {"user_id": "2"},
        {"id": "2"},
        {"status": "approved"},
        {"role": "author"},
        {"rejection_reason": "x"},
        [],
        None,
    ):
        response = client.post(
            PATH,
            data=json.dumps(body),
            content_type="application/json",
            headers=access_headers(client),
        )
        assert response.status_code == 422
    for query in (
        "user_id=2",
        "page=0",
        "page=-1",
        "page=true",
        "page=1.5",
        "page_size=51",
        "page=1000001",
        "page=1&page=2",
        "status=pending",
    ):
        assert client.get(PATH + "?" + query).status_code == 422
    assert (
        client.post(
            PATH + "?user_id=2", json={}, headers=access_headers(client)
        ).status_code
        == 422
    )
    with database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(RoleRequest)) == 0


def test_authentication_csrf_origin_content_type_and_role_boundaries(session_app):
    app, client, database, _ = session_app
    assert client.get(PATH).status_code == 401
    assert client.post(PATH, json={}, headers={"Origin": ORIGIN}).status_code == 401
    login(client)
    assert client.post(PATH, json={}, headers={"Origin": ORIGIN}).status_code == 403
    assert (
        client.post(
            PATH,
            json={},
            headers={**access_headers(client), "Origin": "https://other.example"},
        ).status_code
        == 403
    )
    assert (
        client.post(PATH, data="text", headers=access_headers(client)).status_code
        == 415
    )
    change_user(app, database, role="author")
    assert client.get(PATH).status_code == 200
    assert submit(client).status_code == 403
    change_user(app, database, role="admin")
    assert client.get(PATH).status_code == 403
    assert submit(client).status_code == 403


def test_history_is_private_to_requester(session_app):
    app, client, _, _ = session_app
    login(client)
    first = submit(client).json["request"]
    other = app.test_client()
    assert (
        other.post(
            "/api/v1/auth/register",
            headers={"Origin": ORIGIN},
            json=payload(email="other@example.test"),
        ).status_code
        == 201
    )
    login(other, email="other@example.test")
    assert other.get(PATH).json["items"] == []
    second = submit(other).json["request"]
    assert first["id"] != second["id"]
    assert [row["id"] for row in client.get(PATH).json["items"]] == [first["id"]]
    assert [row["id"] for row in other.get(PATH).json["items"]] == [second["id"]]


def test_sql_failure_rolls_back_and_never_publishes_event(session_app, monkeypatch):
    app, client, database, _ = session_app
    login(client)
    published = []
    monkeypatch.setattr(
        app.extensions["event_publisher"],
        "publish_event",
        lambda *args: published.append(args),
    )

    def fail(_session):
        raise OperationalError("commit", {}, Exception("private database detail"))

    event.listen(Session, "before_commit", fail)
    try:
        response = submit(client)
    finally:
        event.remove(Session, "before_commit", fail)
    assert (
        response.status_code == 503 and "private database detail" not in response.text
    )
    assert published == [] and client.get(PATH).json["total"] == 0
    assert database.engine.pool.checkedout() == 0


def test_publisher_observes_committed_row_and_redis_failure_does_not_undo_it(
    session_app, monkeypatch
):
    _, client, database, redis = session_app
    login(client)
    seen = []

    def fail_after_commit(_channel, payload):
        event = json.loads(payload)
        with database.sessions() as session:
            assert (
                session.get(RoleRequest, int(event["data"]["request_id"])).status
                == "pending"
            )
        seen.append(event)
        raise RedisConnectionError("test publish outage")

    monkeypatch.setattr(redis, "publish", fail_after_commit)
    response = submit(client)
    assert response.status_code == 201
    assert seen == [
        {
            "type": "role_request.created",
            "data": {"request_id": response.json["request"]["id"]},
        }
    ]
    assert client.get(PATH).json["total"] == 1


def test_redis_auth_outage_prevents_sql_creation(session_app, monkeypatch):
    _, client, database, redis = session_app
    login(client)

    def fail(*_args, **_kwargs):
        raise RedisConnectionError("test auth outage")

    monkeypatch.setattr(redis, "get", fail)
    assert submit(client).status_code == 503
    with database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(RoleRequest)) == 0


def test_two_concurrent_http_submissions_have_one_pending_and_one_event(
    session_app, monkeypatch
):
    app, client, database, _ = session_app
    other = app.test_client()
    login(client)
    login(other)
    barrier, published = Barrier(2), []
    monkeypatch.setattr(
        app.extensions["event_publisher"],
        "publish_event",
        lambda *args: published.append(args) or True,
    )

    def send(current):
        barrier.wait(timeout=5)
        return submit(current).status_code

    with ThreadPoolExecutor(max_workers=2) as workers:
        results = list(workers.map(send, (client, other)))
    assert sorted(results) == [201, 409]
    with database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(RoleRequest)) == 1
    assert len(published) == 1


def test_sql_waiting_creation_rechecks_identity_after_another_transaction_changes_version(
    session_app,
):
    app, client, database, _ = session_app
    login(client)
    waiting = Event()
    request_engine = app.extensions["database"].engine

    def entering_lock(_connection, _cursor, statement, _parameters, _context, _many):
        if "FOR UPDATE" in statement and "users" in statement:
            waiting.set()

    with ThreadPoolExecutor(max_workers=1) as workers:
        with database.sessions.begin() as session:
            user = session.scalar(
                select(User)
                .where(User.id == int(app.config["TEST_USER_ID"]))
                .with_for_update()
            )
            event.listen(request_engine, "before_cursor_execute", entering_lock)
            future = workers.submit(submit, client)
            try:
                assert waiting.wait(timeout=3)
                user.auth_version += 1
            finally:
                event.remove(request_engine, "before_cursor_execute", entering_lock)
        assert future.result(timeout=5).status_code == 401
    with database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(RoleRequest)) == 0


def test_stale_loaded_identity_is_refreshed_before_request_write(session_app):
    app, _, database, _ = session_app
    actor = CurrentUser(app.config["TEST_USER_ID"], "fisher", "sid", 1)
    with SqlAlchemyAuthorRequestUnitOfWork(database.sessions) as uow:
        retained = uow.users.account(actor)
        change_user(app, database, role="author")
        with pytest.raises(Unauthenticated):
            uow.users.read(actor, lock=True)
        assert retained.role == "author"


def test_real_admin_websocket_receives_event_from_actual_request_endpoint(
    session_app, monkeypatch
):
    app, fisher, database, _ = session_app
    login(fisher)
    admin = app.test_client()
    created = admin.post(
        "/api/v1/auth/register",
        headers={"Origin": ORIGIN},
        json=payload(email="admin@example.test"),
    )
    with database.sessions.begin() as session:
        session.get(User, int(created.json["id"])).role = "admin"
    assert login(admin, email="admin@example.test").status_code == 200
    _, token = token_data(app, admin)
    with real_websocket(app, token, monkeypatch) as events:
        response = submit(fisher)
        message = next(events)
        assert isinstance(message, TextMessage)
        assert json.loads(message.data) == {
            "type": "role_request.created",
            "data": {"request_id": response.json["request"]["id"]},
        }


def test_new_foreign_keys_cascade_requester_and_preserve_history_when_decider_deleted(
    user_database,
):
    database = user_database
    with database.sessions.begin() as session:
        requester, admin = (
            User(**profile()),
            User(**profile(email="admin@example.test", role="admin")),
        )
        session.add_all([requester, admin])
        session.flush()
        requester_id, admin_id = requester.id, admin.id
        row = RoleRequest(
            user_id=requester_id,
            status="rejected",
            rejection_reason="Dopunite podatke.",
            decided_by=admin_id,
            decided_at=datetime(2026, 12, 19),
        )
        session.add(row)
        session.flush()
        request_id = row.id
    with database.sessions.begin() as session:
        session.delete(session.get(User, admin_id))
    with database.sessions() as session:
        assert session.get(RoleRequest, request_id).decided_by is None
    with database.sessions.begin() as session:
        session.delete(session.get(User, requester_id))
    with database.sessions() as session:
        assert session.get(RoleRequest, request_id) is None
    with pytest.raises(IntegrityError):
        with database.sessions.begin() as session:
            session.add(RoleRequest(user_id=requester_id))


@pytest.mark.parametrize(
    "values",
    [
        {"status": "unknown"},
        {
            "status": "rejected",
            "rejection_reason": None,
            "decided_at": datetime(2026, 12, 19),
        },
        {
            "status": "rejected",
            "rejection_reason": " ",
            "decided_at": datetime(2026, 12, 19),
        },
        {"status": "approved"},
        {"status": "pending", "decided_at": datetime(2026, 12, 19)},
    ],
)
def test_database_rejects_invalid_status_reason_or_decision_state(
    user_database, values
):
    with user_database.sessions.begin() as session:
        user = User(**profile())
        session.add(user)
        session.flush()
        user_id = user.id
    with pytest.raises(DatabaseError):
        with user_database.sessions.begin() as session:
            session.add(RoleRequest(user_id=user_id, **values))
    with user_database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(RoleRequest)) == 0
