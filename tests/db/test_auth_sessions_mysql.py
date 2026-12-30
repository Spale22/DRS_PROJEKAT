"""Real HTTP/cookie/SQL/Redis and WebSocket authentication flows."""

from contextlib import contextmanager
import os
from socket import create_connection
from threading import Event, Thread
from time import time

import jwt
import pytest
from flask import jsonify
from flask_jwt_extended import decode_token
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import event
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from werkzeug.serving import make_server
from wsproto import ConnectionType, WSConnection
from wsproto.events import AcceptConnection, CloseConnection, Request

from backend.api.authentication import get_active_user, require_role
from backend.bootstrap.app import create_app
from backend.bootstrap.config import (
    AuthSettings,
    RedisSettings,
    Settings,
    WebSocketSettings,
)
from backend.infra.notifications.connections import Connections
from backend.infra.persistence.identity import SqlAlchemyIdentities
from backend.infra.persistence.models import User
from backend.infra.redis.keys import redis_key
from backend.infra.redis.sessions import RedisSessionStore
from backend.services.errors import Unavailable
from backend.services.authentication import SessionRecord


ORIGIN = "http://localhost:5173"
SECRET = "test-only-jwt-signing-key-at-least-32-bytes"
PASSWORD = " Original password "
AUTH = "/api/v1/auth/"


@pytest.fixture
def session_app(user_database):
    redis_url = os.environ.get("TEST_REDIS_URL")
    if not redis_url:
        pytest.skip("Set TEST_REDIS_URL to disposable Redis for session checks.")

    def routes(_app, api, _database):
        @api.post("/auth-test/write")
        @require_role("fisher")
        def write():
            return jsonify(id=get_active_user().id)

        @api.get("/auth-test/admin")
        @require_role("admin")
        def admin():
            return jsonify(id=get_active_user().id)

    app = create_app(
        Settings(
            user_database.engine.url,
            RedisSettings(redis_url),
            allowed_origins=(ORIGIN,),
            auth=AuthSettings(SECRET),
            websocket=WebSocketSettings(
                auth_check_interval_seconds=0.05, receive_timeout_seconds=0.05
            ),
        ),
        configure_api=routes,
    )
    app.config["TESTING"] = True
    redis = app.extensions["redis"]
    assert not list(redis.scan_iter(match=redis_key("auth:*"))), (
        "Use an empty disposable auth namespace."
    )
    client = app.test_client()
    response = client.post(
        AUTH + "register",
        headers={"Origin": ORIGIN},
        json=dict(
            first_name="Nikola",
            last_name="Primer",
            email="user@example.test",
            birth_date="2000-05-20",
            gender="muski",
            country="Srbija",
            street="Primer",
            street_number="12A",
            password=PASSWORD,
        ),
    )
    assert response.status_code == 201
    app.config["TEST_USER_ID"] = response.json["id"]
    try:
        yield app, client, user_database, redis
    finally:
        app.extensions["ws_listener"].stop()
        keys = [
            *redis.scan_iter(match=redis_key("auth:*")),
            *redis.scan_iter(match=redis_key("credential:*")),
        ]
        if keys:
            redis.delete(*keys)
        redis.close()
        app.extensions["database"].engine.dispose()


def login(client, **changes):
    return client.post(
        AUTH + "login",
        headers={"Origin": ORIGIN},
        json={
            "email": " USER@Example.test ",
            "password": PASSWORD,
            **changes,
        },
    )


def test_trusted_proxy_uses_independent_client_budgets_and_ignores_spoofed_forwarding(
    session_app,
):
    _, _, database, _ = session_app
    redis_url = os.environ["TEST_REDIS_URL"]
    proxy_app = create_app(
        Settings(
            database.engine.url,
            RedisSettings(redis_url),
            allowed_origins=(ORIGIN,),
            auth=AuthSettings(
                SECRET,
                trusted_proxy_cidrs=("127.0.0.2/32",),
            ),
            websocket=WebSocketSettings(
                auth_check_interval_seconds=0.05, receive_timeout_seconds=0.05
            ),
        )
    )
    proxy_app.config["TESTING"] = True
    proxy_redis = proxy_app.extensions["redis"]
    client_a_ip = "198.51.100.41"
    client_b_ip = "198.51.100.42"
    spoofed_ip = "198.51.100.43"
    try:
        proxy_redis.set(redis_key(f"auth:ip:{client_a_ip}"), "30", ex=60)
        proxy_redis.set(redis_key(f"auth:ip:{spoofed_ip}"), "30", ex=60)

        def forwarded_login(client, peer, forwarded):
            return client.post(
                AUTH + "login",
                headers={
                    "Origin": ORIGIN,
                    "X-Forwarded-For": forwarded,
                },
                json={"email": "user@example.test", "password": PASSWORD},
                environ_overrides={"REMOTE_ADDR": peer},
            )

        trusted_a = proxy_app.test_client()
        trusted_b = proxy_app.test_client()
        untrusted = proxy_app.test_client()
        assert forwarded_login(trusted_a, "127.0.0.2", client_a_ip).status_code == 429
        assert forwarded_login(trusted_b, "127.0.0.2", client_b_ip).status_code == 200
        assert forwarded_login(trusted_b, "127.0.0.2", client_b_ip).status_code == 200

        assert forwarded_login(untrusted, "127.0.0.3", client_a_ip).status_code == 200
        assert forwarded_login(untrusted, "127.0.0.3", spoofed_ip).status_code == 200
        assert forwarded_login(trusted_a, "127.0.0.2", spoofed_ip).status_code == 429

        assert proxy_redis.get(redis_key(f"auth:ip:{client_a_ip}")) == b"30"
        assert proxy_redis.get(redis_key(f"auth:ip:{client_b_ip}")) == b"2"
        assert proxy_redis.get(redis_key("auth:ip:127.0.0.3")) == b"2"
        assert proxy_redis.get(redis_key(f"auth:ip:{spoofed_ip}")) == b"30"
    finally:
        proxy_app.extensions["ws_listener"].stop()
        proxy_redis.close()
        proxy_app.extensions["database"].engine.dispose()


def refresh_headers(client):
    return {
        "Origin": ORIGIN,
        "X-CSRF-TOKEN": client.get_cookie("csrf_refresh_token").value,
    }


def access_headers(client):
    return {
        "Origin": ORIGIN,
        "X-CSRF-TOKEN": client.get_cookie("csrf_access_token").value,
    }


def token_data(app, client, *, refresh=False):
    name, path = (
        ("refresh_token_cookie", AUTH) if refresh else ("access_token_cookie", "/")
    )
    token = client.get_cookie(name, path=path).value
    with app.app_context():
        return decode_token(token), token


def change_user(app, database, **changes):
    with database.sessions.begin() as session:
        user = session.get(User, int(app.config["TEST_USER_ID"]))
        if changes.pop("delete", False):
            session.delete(user)
        else:
            for name, value in changes.items():
                setattr(user, name, value)


def test_login_issues_private_host_only_cookies_and_basic_me_identity(session_app):
    app, client, database, redis = session_app
    response = login(client)
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json == {
        "user": {
            "id": app.config["TEST_USER_ID"],
            "email": "user@example.test",
            "first_name": "Nikola",
            "last_name": "Primer",
            "role": "fisher",
        }
    }
    cookies = response.headers.getlist("Set-Cookie")
    assert len(cookies) == 4
    for cookie in cookies:
        assert (
            "SameSite=Lax" in cookie
            and "Domain=" not in cookie
            and "Secure" not in cookie
        )
        assert ("HttpOnly" in cookie) == ("token_cookie=" in cookie)
    assert "Path=/api/v1/auth/" in next(
        c for c in cookies if c.startswith("refresh_token_cookie=")
    )
    claims, token = token_data(app, client)
    refresh, refresh_token = token_data(app, client, refresh=True)
    assert claims["sub"] == app.config["TEST_USER_ID"] and claims["auth_version"] == 1
    assert "role" not in claims and "role" not in refresh
    assert claims["exp"] - claims["iat"] == 900
    assert refresh["exp"] - refresh["iat"] == 604800
    assert claims["sid"] == refresh["sid"] and claims["session_exp"] == refresh["exp"]
    assert 604795 <= redis.ttl(redis_key("auth:session:" + claims["sid"])) <= 604800
    assert token not in response.text and refresh_token not in response.text
    me = client.get("/api/v1/me")
    assert me.status_code == 200
    assert {
        key: me.json["user"][key] for key in response.json["user"]
    } == response.json["user"]
    assert me.json["user"]["birth_date"] == "2000-05-20"
    assert database.engine.pool.checkedout() == 0
    assert app.extensions["database"].engine.pool.checkedout() == 0


@pytest.mark.parametrize(
    "method,expected",
    [
        ("no_origin", 403),
        ("foreign_origin", 403),
        ("text", 415),
        ("malformed", 400),
        ("extra", 422),
        ("missing", 422),
        ("null", 422),
    ],
)
def test_invalid_login_transport_never_creates_session(session_app, method, expected):
    _, client, _, redis = session_app
    options = {
        "json": {"email": "user@example.test", "password": PASSWORD},
        "headers": {"Origin": ORIGIN},
    }
    if method == "no_origin":
        options["headers"] = {}
    elif method == "foreign_origin":
        options["headers"] = {"Origin": "http://evil.example.test"}
    elif method in ("text", "malformed"):
        options.pop("json")
        options.update(
            data="{",
            content_type="text/plain" if method == "text" else "application/json",
        )
    elif method == "extra":
        options["json"]["role"] = "admin"
    elif method == "missing":
        options["json"].pop("password")
    else:
        options["json"]["password"] = None
    response = client.post(AUTH + "login", **options)
    assert response.status_code == expected
    assert response.json["request_id"] == response.headers["X-Request-ID"]
    assert response.headers[
        "Cache-Control"
    ] == "no-store" and not response.headers.getlist("Set-Cookie")
    assert not list(redis.scan_iter(match=redis_key("auth:session:*")))


def test_wrong_and_unknown_credentials_share_error_and_third_failure_blocks(
    session_app,
):
    _, client, _, redis = session_app
    wrong = login(client, password="wrong")
    unknown = login(client, email="missing@example.test", password="wrong")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json["error"] == unknown.json["error"]
    assert login(client, password="wrong").status_code == 401
    blocked = login(client, password="wrong")
    assert blocked.status_code == 429
    assert 895 <= blocked.json["error"]["retry_after_seconds"] <= 900
    assert (
        int(blocked.headers["Retry-After"])
        == blocked.json["error"]["retry_after_seconds"]
    )
    assert login(client).status_code == 429
    assert not list(redis.scan_iter(match=redis_key("auth:session:*")))


def test_access_requires_cookie_and_write_requires_matching_access_csrf(session_app):
    app, client, _, _ = session_app
    assert client.get("/api/v1/me").status_code == 401
    assert login(client).status_code == 200
    _, token = token_data(app, client)
    anonymous = app.test_client()
    assert (
        anonymous.get(
            "/api/v1/me", headers={"Authorization": "Bearer " + token}
        ).status_code
        == 401
    )
    assert anonymous.get("/api/v1/me?jwt=" + token).status_code == 401
    assert client.post("/api/v1/auth-test/write").status_code == 403
    assert (
        client.post(
            "/api/v1/auth-test/write", headers=refresh_headers(client)
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/auth-test/write", headers=access_headers(client)
        ).status_code
        == 200
    )


def test_refresh_preserves_refresh_token_sid_and_absolute_ttl(session_app):
    app, client, _, redis = session_app
    assert login(client).status_code == 200
    original, refresh_token = token_data(app, client, refresh=True)
    key = redis_key("auth:session:" + original["sid"])
    before = redis.pttl(key)
    assert client.post(AUTH + "refresh").status_code == 403
    assert (
        client.post(AUTH + "refresh", headers=access_headers(client)).status_code == 403
    )
    response = client.post(AUTH + "refresh", headers=refresh_headers(client))
    assert response.status_code == 200
    assert all(
        not cookie.startswith(("refresh_token_cookie=", "csrf_refresh_token="))
        for cookie in response.headers.getlist("Set-Cookie")
    )
    assert token_data(app, client, refresh=True)[1] == refresh_token
    access, _ = token_data(app, client)
    assert access["sid"] == original["sid"] and access["session_exp"] == original["exp"]
    assert before - 2000 <= redis.pttl(key) <= before


def test_access_expiry_is_capped_at_session_deadline(session_app):
    app, client, _, redis = session_app
    assert login(client).status_code == 200
    claims, _ = token_data(app, client, refresh=True)
    claims["exp"] = claims["session_exp"] = int(time()) + 30
    redis.set(
        redis_key("auth:session:" + claims["sid"]),
        app.json.dumps(
            {
                "user_id": claims["sub"],
                "auth_version": 1,
                "expires_at": claims["exp"],
            }
        ),
        exat=claims["exp"],
    )
    client.set_cookie(
        "refresh_token_cookie", jwt.encode(claims, SECRET, algorithm="HS256"), path=AUTH
    )
    assert (
        client.post(AUTH + "refresh", headers=refresh_headers(client)).status_code
        == 200
    )
    assert token_data(app, client)[0]["exp"] == claims["exp"]


@pytest.mark.parametrize("path", ["refresh", "logout"])
def test_refresh_and_logout_reject_foreign_origin_missing_or_expired_refresh(
    session_app, path
):
    app, client, _, redis = session_app
    assert login(client).status_code == 200
    claims, token = token_data(app, client, refresh=True)
    key = redis_key("auth:session:" + claims["sid"])
    good_headers = refresh_headers(client)
    for headers in ({}, {**good_headers, "Origin": "http://evil.example.test"}):
        response = client.post(AUTH + path, headers=headers)
        assert response.status_code == 403 and not response.headers.getlist(
            "Set-Cookie"
        )
        assert redis.exists(key) == 1
    client.delete_cookie("refresh_token_cookie", path=AUTH)
    response = client.post(AUTH + path, headers=good_headers)
    assert response.status_code == 401 and not response.headers.getlist("Set-Cookie")
    claims["exp"] = int(time()) - 1
    client.set_cookie(
        "refresh_token_cookie", jwt.encode(claims, SECRET, algorithm="HS256"), path=AUTH
    )
    response = client.post(AUTH + path, headers=good_headers)
    assert (
        response.status_code == 401
        and response.json["error"]["code"] == "token_expired"
    )
    assert not response.headers.getlist("Set-Cookie") and redis.exists(key) == 1
    client.set_cookie("refresh_token_cookie", token, path=AUTH)
    assert client.get("/api/v1/me").status_code == 200


@pytest.mark.parametrize("changes", [{"auth_version": 2}, {"delete": True}])
def test_sql_revocation_rejects_access_refresh_and_logout_without_recreating_sid(
    session_app, changes
):
    app, client, database, redis = session_app
    assert login(client).status_code == 200
    claims, _ = token_data(app, client)
    change_user(app, database, **changes)
    assert client.get("/api/v1/me").status_code == 401
    assert (
        client.post(AUTH + "refresh", headers=refresh_headers(client)).status_code
        == 401
    )
    assert (
        client.post(AUTH + "logout", headers=refresh_headers(client)).status_code == 401
    )
    assert redis.exists(redis_key("auth:session:" + claims["sid"])) == 1


def test_role_guards_read_sql_role_and_do_not_grant_implicit_admin_bypass(session_app):
    app, client, database, _ = session_app
    assert login(client).status_code == 200
    assert client.get("/api/v1/auth-test/admin").status_code == 403
    change_user(app, database, role="admin")
    assert client.get("/api/v1/me").json["user"]["role"] == "admin"
    assert client.get("/api/v1/auth-test/admin").status_code == 200
    assert (
        client.post(
            "/api/v1/auth-test/write", headers=access_headers(client)
        ).status_code
        == 403
    )


def test_logout_with_expired_access_revokes_only_one_session_and_old_cookies_cannot_refresh(
    session_app,
):
    app, client, _, redis = session_app
    assert login(client).status_code == 200
    other = app.test_client()
    assert login(other).status_code == 200
    access, old_access = token_data(app, client)
    _, old_refresh = token_data(app, client, refresh=True)
    csrf = client.get_cookie("csrf_refresh_token").value
    access["exp"] = int(time()) - 1
    client.set_cookie(
        "access_token_cookie", jwt.encode(access, SECRET, algorithm="HS256")
    )
    assert client.get("/api/v1/me").json["error"]["code"] == "token_expired"
    assert (
        client.post(AUTH + "logout", headers=access_headers(client)).status_code == 403
    )
    assert redis.exists(redis_key("auth:session:" + access["sid"])) == 1
    response = client.post(AUTH + "logout", headers=refresh_headers(client))
    assert (
        response.status_code == 204 and len(response.headers.getlist("Set-Cookie")) == 4
    )
    assert redis.exists(redis_key("auth:session:" + access["sid"])) == 0
    assert other.get("/api/v1/me").status_code == 200
    client.set_cookie("access_token_cookie", old_access)
    client.set_cookie("refresh_token_cookie", old_refresh, path=AUTH)
    assert client.get("/api/v1/me").status_code == 401
    assert (
        client.post(
            AUTH + "refresh", headers={"Origin": ORIGIN, "X-CSRF-TOKEN": csrf}
        ).status_code
        == 401
    )
    assert redis.exists(redis_key("auth:session:" + access["sid"])) == 0


@pytest.mark.parametrize("dependency", ["redis", "sql"])
def test_dependency_failure_is_503_and_never_clears_or_issues_cookies(
    session_app, monkeypatch, caplog, dependency
):
    _, client, _, redis = session_app
    assert login(client).status_code == 200

    def fail(*_args, **_kwargs):
        if dependency == "redis":
            raise RedisConnectionError("private-dependency-details")
        raise OperationalError(None, None, RuntimeError("private-dependency-details"))

    with monkeypatch.context() as patch:
        patch.setattr(
            redis if dependency == "redis" else Session,
            "get" if dependency == "redis" else "execute",
            fail,
        )
        for method, path, headers in [
            ("get", "/api/v1/me", {}),
            ("post", AUTH + "refresh", refresh_headers(client)),
            ("post", AUTH + "logout", refresh_headers(client)),
        ]:
            response = getattr(client, method)(path, headers=headers)
            assert response.status_code == 503
            assert not response.headers.getlist("Set-Cookie")
            assert "private-dependency-details" not in response.text + caplog.text
    assert client.get("/api/v1/me").status_code == 200


def test_failed_session_creation_or_delete_never_reports_success(
    session_app, monkeypatch
):
    _, client, _, redis = session_app

    def fail(*_args, **_kwargs):
        raise RedisConnectionError("test outage")

    with monkeypatch.context() as patch:
        patch.setattr(redis, "set", fail)
        response = login(client)
        assert response.status_code == 503 and not response.headers.getlist(
            "Set-Cookie"
        )
    assert login(client).status_code == 200
    with monkeypatch.context() as patch:
        patch.setattr(redis, "delete", fail)
        response = client.post(AUTH + "logout", headers=refresh_headers(client))
        assert response.status_code == 503 and not response.headers.getlist(
            "Set-Cookie"
        )
    assert client.get("/api/v1/me").status_code == 200


def test_login_cannot_upgrade_version_changed_during_password_verification(
    session_app, monkeypatch
):
    app, client, database, redis = session_app
    original = SqlAlchemyIdentities.by_id

    def changed(accounts, user_id):
        change_user(app, database, auth_version=2)
        return original(accounts, user_id)

    monkeypatch.setattr(SqlAlchemyIdentities, "by_id", changed)
    response = login(client)
    assert response.status_code == 401 and not response.headers.getlist("Set-Cookie")
    assert not list(redis.scan_iter(match=redis_key("auth:session:*")))


def test_identity_reader_is_short_lived_fresh_and_never_selects_password_hash(
    session_app,
):
    app, _, database, _ = session_app
    reader = SqlAlchemyIdentities(database.sessions)
    statements = []

    def capture(_connection, _cursor, statement, *_args):
        statements.append(statement)

    event.listen(database.engine, "before_cursor_execute", capture)
    try:
        identity = reader.by_id(app.config["TEST_USER_ID"])
        assert identity.role == "fisher" and database.engine.pool.checkedout() == 0
    finally:
        event.remove(database.engine, "before_cursor_execute", capture)
    assert all("password_hash" not in statement for statement in statements)
    change_user(app, database, role="author", auth_version=2)
    assert (
        reader.by_id(identity.id).role == "author"
        and reader.by_id(identity.id).auth_version == 2
    )
    for invalid in ("0", "01", "-1", "not-an-id", str(2**64), None):
        assert reader.by_id(invalid) is None
    change_user(app, database, delete=True)
    assert reader.by_id(identity.id) is None


def test_redis_session_store_absolute_deadline_collision_malformed_and_revoke(
    session_app,
):
    _, _, _, redis = session_app
    store, sid = RedisSessionStore(redis), "a" * 43
    key = redis_key("auth:session:" + sid)
    record = SessionRecord("42", 1, int(time()) + 60)
    store.create(sid, record)
    assert store.get(sid) == record and 58 <= redis.ttl(key) <= 60
    with pytest.raises(Unavailable):
        store.create(sid, SessionRecord("43", 2, record.expires_at + 60))
    assert store.get(sid) == record
    for raw in (
        "{",
        "[]",
        '{"user_id":"42","auth_version":true,"expires_at":1}',
        '{"user_id":"42","auth_version":1,"expires_at":1,"extra":1}',
    ):
        redis.set(key, raw, ex=60)
        with pytest.raises(Unavailable):
            store.get(sid)
    store.revoke(sid)
    store.revoke(sid)
    assert store.get(sid) is None
    redis.set(key, "old", exat=int(time()) - 1)
    assert store.get(sid) is None


@contextmanager
def real_websocket(app, token, monkeypatch):
    ready, checked = Event(), Event()
    original = Connections.subscribed

    def subscribed(connections):
        original(connections)
        ready.set()

    monkeypatch.setattr(Connections, "subscribed", subscribed)
    auth = app.extensions["authentication"]
    original_auth = auth.authenticate

    def authenticate():
        identity = original_auth()
        if identity is not None:
            checked.set()
        return identity

    monkeypatch.setattr(auth, "authenticate", authenticate)
    listener = app.extensions["ws_listener"]
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = Thread(target=server.serve_forever, daemon=True)
    listener.start()
    thread.start()
    try:
        assert ready.wait(timeout=3)
        protocol = WSConnection(ConnectionType.CLIENT)
        with create_connection(("127.0.0.1", server.server_port), timeout=5) as sock:
            sock.sendall(
                protocol.send(
                    Request(
                        host=f"127.0.0.1:{server.server_port}",
                        target="/ws",
                        extra_headers=[
                            (b"origin", ORIGIN.encode()),
                            (b"cookie", ("access_token_cookie=" + token).encode()),
                        ],
                    )
                )
            )

            def events():
                while data := sock.recv(4096):
                    protocol.receive_data(data)
                    yield from protocol.events()

            pending = events()
            assert isinstance(next(pending), AcceptConnection)
            assert checked.wait(timeout=3)
            yield pending
    finally:
        listener.stop()
        server.shutdown()
        thread.join(timeout=3)
        server.server_close()


@pytest.mark.parametrize(
    "reason", ["logout", "version", "deleted", "role", "redis", "expiry"]
)
def test_real_websocket_revalidates_cookie_sql_sid_and_original_expiry(
    session_app, monkeypatch, reason
):
    app, client, database, redis = session_app
    assert login(client).status_code == 200
    claims, token = token_data(app, client)
    if reason == "expiry":
        claims["exp"] = int(time()) + 2
        token = jwt.encode(claims, SECRET, algorithm="HS256")
    with real_websocket(app, token, monkeypatch) as events:
        with monkeypatch.context() as patch:
            if reason == "logout":
                assert (
                    client.post(
                        AUTH + "logout", headers=refresh_headers(client)
                    ).status_code
                    == 204
                )
            elif reason == "version":
                change_user(app, database, auth_version=2)
            elif reason == "deleted":
                change_user(app, database, delete=True)
            elif reason == "role":
                change_user(app, database, role="admin")
            elif reason == "redis":

                def fail(*_args, **_kwargs):
                    raise RedisConnectionError("test outage")

                patch.setattr(redis, "get", fail)
            close = next(events)
            assert isinstance(close, CloseConnection)
            assert close.code == (1013 if reason == "redis" else 4401)
