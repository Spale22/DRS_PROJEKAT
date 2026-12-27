from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
from time import time
from unittest.mock import Mock

import pytest
from flask import Flask
from redis.exceptions import ConnectionError as RedisConnectionError
from simple_websocket import ConnectionClosed

from backend.api import websocket
from backend.bootstrap.config import WebSocketSettings
from backend.infra.notifications.connections import Connections
from backend.infra.redis.realtime import RedisEventListener, RedisEventPublisher
from backend.services.errors import Unavailable
from backend.services.realtime import (
    AUTH_REQUIRED,
    GOING_AWAY,
    ROLE_REQUEST_CREATED,
    TRY_AGAIN,
    WebSocketIdentity,
    event_payload,
)


ORIGIN = "https://client.example.test"


def identity(role="admin"):
    return WebSocketIdentity("42", "sid", role, 1, time() + 60)


@pytest.fixture
def route(monkeypatch):
    app = Flask(__name__)
    manager = Connections(1, queue_size=1)
    manager.subscribed()
    settings = WebSocketSettings()
    websocket.register_websocket(
        app,
        manager.admit,
        (ORIGIN,),
        auth_check_interval=settings.auth_check_interval_seconds,
        receive_timeout=settings.receive_timeout_seconds,
        write_timeout=settings.write_timeout_seconds,
    )
    ws = Mock()
    ws.mode = "werkzeug"
    ws.receive.side_effect = ConnectionClosed()
    server = Mock(return_value=ws)
    monkeypatch.setattr("flask_sock.Server", server)

    def connect(origin=ORIGIN):
        headers = {"Upgrade": "websocket", "Connection": "Upgrade"}
        if origin is not None:
            headers["Origin"] = origin
        return app.test_client().get(
            "/ws", base_url="ws://engine.example.test", headers=headers
        )

    return app, manager, ws, server, connect


def test_admission_is_atomic_and_cleanup_releases_limit():
    manager = Connections(8, queue_size=1)
    assert manager.admit() is None
    manager.subscribed()
    with ThreadPoolExecutor(24) as pool:
        active = [
            connection
            for connection in pool.map(lambda _: manager.admit(), range(24))
            if connection
        ]
    assert len(active) == 8
    active.pop().release()
    replacement = manager.admit()
    assert replacement is not None
    manager.disconnected(stopping=True)
    assert all(
        connection.close_code == GOING_AWAY for connection in [*active, replacement]
    )
    manager.subscribed()
    assert manager.admit() is None


def test_slow_admin_cannot_fill_other_connections_queue():
    manager = Connections(3, queue_size=1)
    manager.subscribed()
    slow, fast, fisher = (manager.admit() for _ in range(3))
    slow.authenticate(identity())
    fast.authenticate(identity())
    fisher.authenticate(identity("fisher"))
    manager.send_to_role("admin", "first")
    assert fast.next_message() == "first"
    manager.send_to_role("admin", "second")
    assert slow.close_code == TRY_AGAIN
    assert slow.next_message() == "first"
    assert slow.next_message() is None
    assert fast.next_message() == "second"
    assert fisher.next_message() is None
    assert manager.admit() is None
    slow.release()
    assert manager.admit() is not None


def test_revocation_targets_one_session_and_disconnect_blocks_admission():
    manager = Connections(2, queue_size=1)
    manager.subscribed()
    revoked, active = (manager.admit() for _ in range(2))
    principal = identity()
    revoked.authenticate(principal)
    active.authenticate(replace(principal, session_id="other"))
    manager.revoke(principal.session_id)
    assert revoked.close_code == AUTH_REQUIRED
    assert active.close_code is None
    manager.disconnected()
    assert active.close_code == TRY_AGAIN
    active.release()
    assert manager.admit() is None
    manager.subscribed()
    assert manager.admit() is not None


@pytest.mark.parametrize(
    "origin", [None, "null", "http://client.example.test", ORIGIN + ".invalid"]
)
def test_rejects_invalid_origin_before_upgrade(route, origin):
    _, _, _, server, connect = route
    assert connect(origin).status_code == 403
    server.assert_not_called()


def test_factory_uses_fail_closed_route_without_adapter(app_factory):
    client = app_factory().test_client()
    response = client.get("/ws", base_url="ws://engine.example.test")
    assert response.status_code == 403


def test_no_auth_adapter_closes_socket(route):
    _, manager, ws, _, connect = route
    connect()
    ws.close.assert_any_call(reason=AUTH_REQUIRED)
    ws.send.assert_not_called()
    assert manager.admit() is not None


@pytest.mark.parametrize("failure", ["missing", "expired", "unavailable"])
def test_failed_auth_releases_connection_slot(route, failure):
    app, manager, ws, _, connect = route
    auth = Mock()
    app.extensions["ws_auth"] = auth
    auth.authenticate.return_value = None
    if failure == "expired":
        auth.authenticate.return_value = replace(identity(), expires_at=time() - 1)
    if failure == "unavailable":
        auth.authenticate.side_effect = Unavailable("Session check failed.")

    connect()
    ws.close.assert_any_call(
        reason=TRY_AGAIN if failure == "unavailable" else AUTH_REQUIRED
    )
    ws.send.assert_not_called()
    assert manager.admit() is not None


@pytest.mark.parametrize("change", ["role", "auth_version", "session"])
def test_auth_is_rechecked_before_sending_queued_event(route, change):
    app, manager, ws, _, connect = route
    principal = identity()
    latest = {
        "role": replace(principal, role="fisher"),
        "auth_version": replace(principal, auth_version=2),
        "session": None,
    }[change]
    app.extensions["ws_auth"] = Mock(
        authenticate=Mock(return_value=principal),
        revalidate=Mock(return_value=latest),
    )

    def enqueue_once(timeout):
        manager.send_to_role("admin", "event")
        ws.receive.side_effect = ConnectionClosed()

    ws.receive.side_effect = enqueue_once
    connect()
    ws.close.assert_any_call(reason=AUTH_REQUIRED)
    ws.send.assert_not_called()
    assert manager.admit() is not None


def test_handler_cleans_up_after_client_disconnect(route):
    app, manager, ws, _, connect = route
    app.extensions["ws_auth"] = Mock(authenticate=Mock(return_value=identity()))
    connect()
    ws.sock.shutdown.assert_called_once()
    assert manager.admit() is not None


def test_idle_connection_is_revalidated(route, monkeypatch):
    app, _, ws, _, connect = route
    auth = Mock(
        authenticate=Mock(return_value=identity()), revalidate=Mock(return_value=None)
    )
    app.extensions["ws_auth"] = auth
    clock = iter((0, WebSocketSettings().auth_check_interval_seconds))
    monkeypatch.setattr(websocket, "monotonic", lambda: next(clock))
    connect()
    auth.revalidate.assert_called_once()
    ws.close.assert_any_call(reason=AUTH_REQUIRED)


def test_client_messages_cannot_choose_recipients(route):
    app, _, ws, _, connect = route
    app.extensions["ws_auth"] = Mock(authenticate=Mock(return_value=identity("fisher")))
    ws.receive.side_effect = None
    ws.receive.return_value = '{"type":"role_request.created","role":"admin"}'
    connect()
    ws.close.assert_any_call(reason=1008)
    ws.send.assert_not_called()


@pytest.mark.parametrize("value", [1, "0", "01", "+1", "-1", "1.0", "１２", str(2**64)])
def test_notification_ids_must_be_canonical_unsigned_strings(value):
    with pytest.raises(ValueError):
        event_payload(ROLE_REQUEST_CREATED, {"request_id": value})
    for field in ("location_id", "catch_id"):
        data = {"location_id": "7", "catch_id": "11", field: value}
        with pytest.raises(ValueError):
            event_payload("catch.created", data)


def test_notifications_preserve_the_largest_unsigned_id():
    maximum = str(2**64 - 1)
    for kind, data in (
        (ROLE_REQUEST_CREATED, {"request_id": maximum}),
        ("catch.created", {"location_id": maximum, "catch_id": maximum}),
    ):
        assert event_payload(kind, data) == {"type": kind, "data": data}


def test_publisher_rejects_extra_fields_and_handles_redis_unavailability():
    redis = Mock()
    publisher = RedisEventPublisher(redis, Mock())
    with pytest.raises(ValueError, match="Invalid real-time event"):
        publisher.publish_event(
            ROLE_REQUEST_CREATED, {"request_id": "7", "role": "admin"}
        )
    redis.publish.assert_not_called()
    redis.publish.side_effect = RedisConnectionError()
    assert publisher.publish_event(ROLE_REQUEST_CREATED, {"request_id": "7"}) is False


def test_catch_lookup_skips_inactive_connections_and_deduplicates_tabs():
    manager = Connections(5, queue_size=2)
    manager.subscribed()
    followers = Mock(return_value={"42"})
    listener = RedisEventListener(
        Mock(), manager, Mock(), WebSocketSettings(), list_follower_ids=followers
    )
    event = b'{"type":"catch.created","data":{"location_id":"7","catch_id":"11"}}'
    listener._dispatch(event)
    first, second, expired, revoked, pending = (manager.admit() for _ in range(5))
    expired.authenticate(replace(identity(), user_id="43", expires_at=time() - 1))
    revoked.authenticate(replace(identity(), user_id="44", session_id="revoked"))
    manager.revoke("revoked")
    listener._dispatch(event)
    followers.assert_not_called()

    first.authenticate(identity("fisher"))
    second.authenticate(replace(identity("fisher"), session_id="second"))
    listener._dispatch(event)
    followers.assert_called_once_with("7", candidate_ids=frozenset({"42"}))
    assert first.next_message() == second.next_message() == event.decode()
    assert all(c.next_message() is None for c in (expired, revoked, pending))

    listener._dispatch(b'{"type":"session.revoked","data":{"session_id":"sid"}}')
    assert first.close_code == AUTH_REQUIRED
    listener._dispatch(event)
    assert first.next_message() is None
    assert second.next_message() == event.decode()
    second.release()
    listener._dispatch(event)
    assert followers.call_count == 2


def test_catch_delivery_uses_current_followers_and_isolates_lookup_failure():
    manager = Connections(3, queue_size=3)
    manager.subscribed()
    admin, fisher, author = (manager.admit() for _ in range(3))
    admin.authenticate(identity())
    fisher.authenticate(replace(identity("fisher"), user_id="43"))
    author.authenticate(replace(identity("author"), user_id="44"))
    followers = Mock(side_effect=[{"43"}, {"44"}, Unavailable("SQL unavailable")])
    listener = RedisEventListener(
        Mock(), manager, Mock(), WebSocketSettings(), list_follower_ids=followers
    )
    event = {"type": "catch.created", "data": {"location_id": "7", "catch_id": "11"}}
    listener._dispatch(json.dumps(event).encode())
    assert json.loads(fisher.next_message()) == event
    assert author.next_message() is None
    listener._dispatch(json.dumps(event).encode())
    assert json.loads(author.next_message()) == event
    assert fisher.next_message() is None
    listener._dispatch(json.dumps(event).encode())
    assert (
        fisher.next_message() is author.next_message() is admin.next_message() is None
    )

    event["data"]["location_id"] = "18446744073709551616"
    listener._dispatch(json.dumps(event).encode())
    assert followers.call_count == 3
    followers.assert_called_with("7", candidate_ids=frozenset({"42", "43", "44"}))
    listener._dispatch(b'{"type":"role_request.created","data":{"request_id":"1"}}')
    assert json.loads(admin.next_message())["type"] == ROLE_REQUEST_CREATED
