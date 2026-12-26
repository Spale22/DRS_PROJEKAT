"""Atomic password/version change, actual cookies, SQL, Redis and WS revocation."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import MagicMock

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import event
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from werkzeug.security import check_password_hash
from wsproto.events import CloseConnection

from backend.infra.persistence.models import User
from backend.infra.persistence.passwords import (
    SqlAlchemyPasswordUnitOfWork,
    SqlAlchemyPasswordUsers,
)
from backend.infra.redis.keys import redis_key
from backend.infra.security.passwords import PasswordVerifier, hash_password
from backend.services.authentication import CurrentUser, Unauthenticated
from backend.services.passwords import PasswordService
from test_auth_sessions_mysql import (
    AUTH,
    ORIGIN,
    PASSWORD,
    access_headers,
    change_user,
    login,
    real_websocket,
    refresh_headers,
    session_app,
    token_data,
)  # noqa: F401


PATH = "/api/v1/me/password"
NEW_PASSWORD = " New password for KT1 "


def change(client, **options):
    return client.post(
        PATH,
        headers=access_headers(client),
        json={
            "current_password": PASSWORD,
            "new_password": NEW_PASSWORD,
            **options,
        },
    )


def saved_user(app, database):
    with database.sessions() as session:
        user = session.get(User, int(app.config["TEST_USER_ID"]))
        return user.password_hash, user.auth_version


def replay_client(app, client):
    replay = app.test_client()
    for name, path in (
        ("access_token_cookie", "/"),
        ("refresh_token_cookie", AUTH),
        ("csrf_access_token", "/"),
        ("csrf_refresh_token", "/"),
    ):
        replay.set_cookie(name, client.get_cookie(name, path=path).value, path=path)
    return replay


def test_change_invalidates_both_sessions_and_old_cookies_but_accepts_new_password(
    session_app, caplog
):
    app, client, database, redis = session_app
    assert login(client).status_code == 200
    other = app.test_client()
    assert login(other).status_code == 200
    replay = replay_client(app, client)
    claims, old_token = token_data(app, client)
    other_claims, _ = token_data(app, other)
    response = change(client)
    assert response.status_code == 204 and not response.data
    assert response.headers["Cache-Control"] == "no-store"
    assert len(response.headers.getlist("Set-Cookie")) == 4
    for name, path in (
        ("access_token_cookie", "/"),
        ("refresh_token_cookie", AUTH),
        ("csrf_access_token", "/"),
        ("csrf_refresh_token", "/"),
    ):
        assert client.get_cookie(name, path=path) is None
    stored_hash, version = saved_user(app, database)
    assert version == 2 and check_password_hash(stored_hash, NEW_PASSWORD)
    assert not check_password_hash(stored_hash, PASSWORD)
    assert not check_password_hash(stored_hash, NEW_PASSWORD.strip())
    assert redis.get(redis_key("auth:session:" + claims["sid"])) is None
    assert redis.get(redis_key("auth:session:" + other_claims["sid"])) is not None
    for old in (other, replay):
        assert old.get("/api/v1/me").status_code == 401
        assert (
            old.post(AUTH + "refresh", headers=refresh_headers(old)).status_code == 401
        )
    assert login(client).status_code == 401
    assert login(client, password=NEW_PASSWORD).status_code == 200
    assert token_data(app, client)[0]["auth_version"] == 2
    assert client.get("/api/v1/me").status_code == 200
    assert (
        PASSWORD not in response.text + caplog.text
        and NEW_PASSWORD not in response.text + caplog.text
    )
    assert stored_hash not in response.text and old_token not in response.text


def test_invalid_payload_does_not_change_hash_version_or_session(session_app):
    app, client, database, _ = session_app
    assert login(client).status_code == 200
    before = saved_user(app, database)
    cases = {
        "empty body": {},
        "missing new password": {"current_password": PASSWORD},
        "missing current password": {"new_password": NEW_PASSWORD},
        "null current password": {
            "current_password": None,
            "new_password": NEW_PASSWORD,
        },
        "short new password": {"current_password": PASSWORD, "new_password": "short"},
        "blank new password": {"current_password": PASSWORD, "new_password": " " * 8},
        "oversize new password": {
            "current_password": PASSWORD,
            "new_password": "a" * 129,
        },
        "injected user ID": {
            "current_password": PASSWORD,
            "new_password": NEW_PASSWORD,
            "id": "99",
        },
        "injected auth version": {
            "current_password": PASSWORD,
            "new_password": NEW_PASSWORD,
            "auth_version": 5,
        },
        "unexpected confirmation": {
            "current_password": PASSWORD,
            "new_password": NEW_PASSWORD,
            "confirm_password": NEW_PASSWORD,
        },
    }
    for label, payload in cases.items():
        response = client.post(PATH, json=payload, headers=access_headers(client))
        assert response.status_code == 422 and not response.headers.getlist(
            "Set-Cookie"
        ), label
        assert saved_user(app, database) == before, label
        assert client.get("/api/v1/me").status_code == 200, label


def test_wrong_current_password_is_422_and_does_not_log_out_or_change_the_account(
    session_app,
):
    app, client, database, _ = session_app
    login(client)
    before = saved_user(app, database)
    response = change(client, current_password="wrong")
    assert response.status_code == 422 and set(response.json["error"]["fields"]) == {
        "current_password"
    }
    assert saved_user(app, database) == before and not response.headers.getlist(
        "Set-Cookie"
    )
    assert client.get("/api/v1/me").status_code == 200


def test_password_write_requires_session_origin_csrf_and_json(session_app):
    _, client, _, _ = session_app
    assert client.post(PATH, json={}, headers={"Origin": ORIGIN}).status_code == 401
    login(client)
    for headers in (
        {"Origin": ORIGIN},
        {**access_headers(client), "Origin": "https://foreign.example"},
        {"X-CSRF-TOKEN": client.get_cookie("csrf_access_token").value},
    ):
        assert client.post(PATH, json={}, headers=headers).status_code == 403
    assert (
        client.post(PATH, data="text", headers=access_headers(client)).status_code
        == 415
    )


def test_sql_commit_failure_rolls_back_hash_and_version_without_clearing_cookies(
    session_app,
):
    app, client, database, _ = session_app
    login(client)
    before = saved_user(app, database)

    def fail(_session):
        raise OperationalError("commit", {}, Exception("private SQL detail"))

    event.listen(Session, "before_commit", fail)
    try:
        response = change(client)
    finally:
        event.remove(Session, "before_commit", fail)
    assert response.status_code == 503 and not response.headers.getlist("Set-Cookie")
    assert saved_user(app, database) == before
    assert "private SQL detail" not in response.text
    assert database.engine.pool.checkedout() == 0


def test_redis_failing_after_sql_commit_cannot_restore_any_old_session(
    session_app, monkeypatch
):
    app, client, database, redis = session_app
    login(client)
    replay = replay_client(app, client)
    claims, _ = token_data(app, client)

    def fail(*_args, **_kwargs):
        raise RedisConnectionError("post-commit outage")

    with monkeypatch.context() as patch:

        def outage(_session):
            for method in ("get", "delete", "publish"):
                patch.setattr(redis, method, fail)

        event.listen(Session, "after_commit", outage)
        try:
            response = change(client)
        finally:
            event.remove(Session, "after_commit", outage)
        assert response.status_code == 204
        assert saved_user(app, database)[1] == 2
        assert replay.get("/api/v1/me").status_code == 503
    assert redis.get(redis_key("auth:session:" + claims["sid"])) is not None
    assert replay.get("/api/v1/me").status_code == 401
    assert (
        replay.post(AUTH + "refresh", headers=refresh_headers(replay)).status_code
        == 401
    )
    assert login(client, password=NEW_PASSWORD).status_code == 200


def test_redis_failure_before_authentication_prevents_the_write(
    session_app, monkeypatch
):
    app, client, database, redis = session_app
    login(client)
    before = saved_user(app, database)

    def fail(*_args, **_kwargs):
        raise RedisConnectionError("outage")

    with monkeypatch.context() as patch:
        patch.setattr(redis, "get", fail)
        response = change(client)
    assert response.status_code == 503 and not response.headers.getlist("Set-Cookie")
    assert saved_user(app, database) == before


@pytest.mark.parametrize(
    "mutation", [{"auth_version": 2}, {"role": "author"}, {"delete": True}]
)
def test_stale_identity_is_rejected_again_under_the_password_write_lock(
    session_app, monkeypatch, mutation
):
    app, client, database, _ = session_app
    login(client)
    original = SqlAlchemyPasswordUsers.change_password

    def concurrently_changed(users, actor, expected_hash, new_hash):
        change_user(app, database, **mutation)
        return original(users, actor, expected_hash, new_hash)

    monkeypatch.setattr(
        SqlAlchemyPasswordUsers, "change_password", concurrently_changed
    )
    response = change(client)
    assert response.status_code == 401 and not response.headers.getlist("Set-Cookie")
    if not mutation.get("delete"):
        assert check_password_hash(saved_user(app, database)[0], PASSWORD)


def test_two_password_changes_using_one_old_identity_have_only_one_winner(session_app):
    app, _, database, _ = session_app
    actor = CurrentUser(app.config["TEST_USER_ID"], "fisher", "a" * 43, 1)
    barrier = Barrier(2)
    verifier = PasswordVerifier()

    def verify(stored, supplied):
        valid = verifier.verify(stored, supplied)
        barrier.wait(timeout=10)
        return valid

    service = PasswordService(
        lambda: SqlAlchemyPasswordUnitOfWork(database.sessions),
        verify,
        hash_password,
        MagicMock(),
        MagicMock(),
    )

    def attempt(new_password):
        try:
            service.change(actor, PASSWORD, new_password)
            return new_password
        except Unauthenticated:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, [NEW_PASSWORD, " Other new password "]))
    winners = [result for result in results if result]
    assert len(winners) == 1
    stored, version = saved_user(app, database)
    assert version == 2 and check_password_hash(stored, winners[0])


@pytest.mark.parametrize("other_session", [False, True])
def test_real_websocket_closes_after_actual_password_change(
    session_app, monkeypatch, other_session
):
    app, client, _, _ = session_app
    login(client)
    ws_client = app.test_client() if other_session else client
    if other_session:
        login(ws_client)
    _, token = token_data(app, ws_client)
    with real_websocket(app, token, monkeypatch) as events:
        assert change(client).status_code == 204
        closed = next(events)
        assert isinstance(closed, CloseConnection) and closed.code == 4401
