"""Profile HTTP, SQL integrity, transaction and cache integration checks."""

import pytest
from sqlalchemy import event
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from backend.infra.persistence.models import User
from backend.infra.persistence.profile import SqlAlchemyProfileUnitOfWork
from backend.infra.redis.ranking_generations import generation_key
from backend.services.authentication import CurrentUser, Unauthenticated
from backend.services.ranking_cache import Ranking
from test_auth_sessions_mysql import (
    ORIGIN,
    access_headers,
    change_user,
    login,
    session_app,
)  # noqa: F401


def test_full_private_profile_and_partial_patch_preserve_other_fields(session_app):
    app, client, database, _ = session_app
    assert login(client).status_code == 200
    before = client.get("/api/v1/me")
    assert before.status_code == 200 and before.headers["Cache-Control"] == "no-store"
    assert set(before.json["user"]) == {
        "id",
        "email",
        "first_name",
        "last_name",
        "birth_date",
        "gender",
        "country",
        "street",
        "street_number",
        "role",
        "created_at",
    }
    response = client.patch(
        "/api/v1/me", json={"street": " Nova ulica "}, headers=access_headers(client)
    )
    assert response.status_code == 200 and response.json["user"] == {
        **before.json["user"],
        "street": "Nova ulica",
    }
    assert client.get("/api/v1/me").json == response.json
    with database.sessions() as session:
        user = session.get(User, int(app.config["TEST_USER_ID"]))
        assert user.street == "Nova ulica" and user.auth_version == 1


def test_profile_birth_date_boundary(session_app):
    _, client, _, _ = session_app
    assert login(client).status_code == 200
    path = "/api/v1/me"
    headers = access_headers(client)
    saved = client.patch(path, json={"birth_date": "1000-01-01"}, headers=headers)
    assert saved.status_code == 200
    assert saved.json["user"]["birth_date"] == "1000-01-01"
    rejected = client.patch(
        path, json={"birth_date": "0999-12-31", "street": "Rejected"}, headers=headers
    )
    assert rejected.status_code == 422
    assert "birth_date" in rejected.json["error"]["fields"]
    assert client.get(path).json == saved.json


def test_profile_rejects_invalid_fields_without_partial_write(session_app):
    _, client, _, _ = session_app
    assert login(client).status_code == 200
    before = client.get("/api/v1/me").json
    for payload in (
        {},
        {"role": "admin"},
        {"id": "2"},
        {"auth_version": 9},
        {"password": "secret"},
        {"email": None},
        {"email": "invalid@host..test"},
        {"first_name": " "},
        {"birth_date": "2001-02-29"},
        {"birth_date": "3000-01-01"},
        {"birth_date": "2000-1-1"},
        {"street_number": 12},
    ):
        response = client.patch(
            "/api/v1/me",
            json={"street": "Must rollback", **payload} if payload else {},
            headers=access_headers(client),
        )
        assert response.status_code == 422, payload
        assert client.get("/api/v1/me").json == before, payload


def test_profile_email_normalizes_and_conflict_rolls_back_all_changes(session_app):
    app, client, _, _ = session_app
    login(client)
    changed = client.patch(
        "/api/v1/me",
        json={"email": " NEW@Example.test "},
        headers=access_headers(client),
    )
    assert (
        changed.status_code == 200
        and changed.json["user"]["email"] == "new@example.test"
    )
    other = app.test_client()
    from test_registration_mysql import payload

    assert (
        other.post(
            "/api/v1/auth/register",
            headers={"Origin": ORIGIN},
            json=payload(email="taken@example.test"),
        ).status_code
        == 201
    )
    conflict = client.patch(
        "/api/v1/me",
        json={"email": "TAKEN@example.test", "street": "Must rollback"},
        headers=access_headers(client),
    )
    assert conflict.status_code == 409
    assert client.get("/api/v1/me").json == changed.json
    assert (
        client.patch(
            "/api/v1/me", json={"street_number": "44B"}, headers=access_headers(client)
        ).status_code
        == 200
    )


def test_profile_requires_session_csrf_origin_and_json(session_app):
    app, client, _, _ = session_app
    assert client.get("/api/v1/me").status_code == 401
    assert (
        client.patch(
            "/api/v1/me", json={"street": "No"}, headers={"Origin": ORIGIN}
        ).status_code
        == 401
    )
    login(client)
    for headers in (
        {"Origin": ORIGIN},
        {**access_headers(client), "Origin": "https://evil.example"},
        {"X-CSRF-TOKEN": client.get_cookie("csrf_access_token").value},
    ):
        assert (
            client.patch(
                "/api/v1/me", json={"street": "No"}, headers=headers
            ).status_code
            == 403
        )
    assert (
        client.patch(
            "/api/v1/me", data="text", headers=access_headers(client)
        ).status_code
        == 415
    )
    assert app.test_client().get("/api/v1/me").status_code == 401


def test_profile_rechecks_version_role_and_deletion_inside_write_transaction(
    session_app,
):
    app, client, database, _ = session_app
    login(client)
    actor = CurrentUser(app.config["TEST_USER_ID"], "fisher", "unused", 1)
    for changes in (
        {"auth_version": 2},
        {"auth_version": 1, "role": "author"},
        {"delete": True},
    ):
        change_user(app, database, **changes)
        with SqlAlchemyProfileUnitOfWork(database.sessions) as uow:
            with pytest.raises(Unauthenticated):
                uow.users.update(actor, {"street": "Forbidden"})


def test_profile_uses_authenticated_id_not_another_users_data(session_app):
    app, client, _, _ = session_app
    login(client)
    from test_registration_mysql import payload

    other = app.test_client()
    registered = other.post(
        "/api/v1/auth/register",
        headers={"Origin": ORIGIN},
        json=payload(email="other@example.test"),
    )
    assert registered.status_code == 201
    assert login(other, email="other@example.test").status_code == 200
    assert (
        client.patch(
            "/api/v1/me",
            json={"id": registered.json["id"], "street": "No"},
            headers=access_headers(client),
        ).status_code
        == 422
    )
    assert (
        client.patch(
            "/api/v1/me", json={"street": "Only mine"}, headers=access_headers(client)
        ).status_code
        == 200
    )
    assert other.get("/api/v1/me").json["user"]["street"] == "Primer ulice"


def test_sql_failure_rolls_back_and_releases_connection(session_app):
    _, client, database, _ = session_app
    login(client)
    before = client.get("/api/v1/me").json

    def fail(_session):
        raise OperationalError("commit", {}, Exception("private database error"))

    event.listen(Session, "before_commit", fail)
    try:
        response = client.patch(
            "/api/v1/me", json={"street": "Rollback"}, headers=access_headers(client)
        )
    finally:
        event.remove(Session, "before_commit", fail)
    assert response.status_code == 503 and "private database error" not in response.text
    assert client.get("/api/v1/me").json == before
    assert database.engine.pool.checkedout() == 0


def test_a_previously_read_profile_cannot_overwrite_another_committed_field(
    session_app,
):
    app, client, database, _ = session_app
    login(client)
    actor = CurrentUser(app.config["TEST_USER_ID"], "fisher", "unused", 1)
    with SqlAlchemyProfileUnitOfWork(database.sessions) as earlier:
        loaded = earlier.users.account(actor)
        assert loaded.street == "Primer"
        with SqlAlchemyProfileUnitOfWork(database.sessions) as other:
            other.users.update(actor, {"street": "Druga transakcija"})
            other.commit()
        result = earlier.users.update(actor, {"street_number": "55C"})
        earlier.commit()
        assert result.street == "Druga transakcija" and result.street_number == "55C"
    assert client.get("/api/v1/me").json["user"]["street"] == "Druga transakcija"


def test_author_name_advances_existing_ranking_generations_after_commit(session_app):
    app, client, database, redis = session_app
    change_user(app, database, role="author")
    login(client)
    keys = [generation_key(ranking) for ranking in Ranking]
    before = [int(redis.get(key) or 0) for key in keys]
    try:
        response = client.patch(
            "/api/v1/me",
            json={"first_name": "Novo ime"},
            headers=access_headers(client),
        )
        assert response.status_code == 200
        assert [int(redis.get(key)) for key in keys] == [value + 1 for value in before]
    finally:
        redis.delete(*keys)
