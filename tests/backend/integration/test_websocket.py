import json
import logging
import os
import shutil
import subprocess
import sys
from contextlib import ExitStack, closing, contextmanager
from http.client import HTTPConnection
from pathlib import Path
from socket import create_connection, socket
from threading import Event, Thread
from time import monotonic, sleep, time
from uuid import uuid4

import pytest
from flask import request
from werkzeug.serving import make_server
from wsproto import ConnectionType, WSConnection
from wsproto.events import (
    AcceptConnection,
    CloseConnection,
    RejectConnection,
    Request,
    TextMessage,
)

from backend.bootstrap.config import (
    RedisSettings,
    Settings,
    WebSocketSettings,
    database_url,
)
from backend.infra.notifications.connections import Connections
from backend.infra.redis.realtime import EVENT_CHANNEL, RedisEventPublisher
from backend.services.realtime import (
    GOING_AWAY,
    ROLE_REQUEST_CREATED,
    SESSION_REVOKED,
    TRY_AGAIN,
    WebSocketIdentity,
)


ORIGIN = "http://client.example.test"


@contextmanager
def ws_client(port, *, origin=ORIGIN, session=None):
    protocol = WSConnection(ConnectionType.CLIENT)
    headers = [(b"origin", origin.encode())]
    if session is not None:
        headers.append((b"cookie", f"test_access={session}".encode()))
    with create_connection(("127.0.0.1", port), timeout=3) as sock:
        sock.sendall(
            protocol.send(
                Request(host=f"127.0.0.1:{port}", target="/ws", extra_headers=headers)
            )
        )

        def events():
            while True:
                try:
                    data = sock.recv(4096)
                except TimeoutError:
                    return
                if not data:
                    return
                protocol.receive_data(data)
                yield from protocol.events()

        pending = events()
        yield pending


class TestSessionAuth:
    __test__ = False

    def __init__(self):
        self.users = {
            session_id: WebSocketIdentity(user_id, session_id, role, 1, time() + 60)
            for user_id, session_id, role in (
                ("1", "admin-one", "admin"),
                ("2", "admin-two", "admin"),
                ("3", "fisher", "fisher"),
            )
        }
        self.checked = {session_id: Event() for session_id in self.users}

    def authenticate(self):
        return self.users.get(request.cookies.get("test_access"))

    def revalidate(self, identity):
        self.checked[identity.session_id].set()
        return self.users.get(identity.session_id)


@pytest.fixture
def ws_server(app_factory, monkeypatch):
    redis_url = os.environ.get("TEST_REDIS_URL")
    if not redis_url:
        pytest.skip("Set TEST_REDIS_URL to a disposable Redis instance.")
    auth = TestSessionAuth()

    def configure_api(app, _api, _database):
        app.extensions["ws_auth"] = auth

    app = app_factory(
        settings=Settings(
            database_url("mysql+mysqlconnector://test@localhost/fishing_test"),
            RedisSettings(redis_url),
            allowed_origins=(ORIGIN,),
            ws_max_connections=3,
            websocket=WebSocketSettings(auth_check_interval_seconds=0.1),
        ),
        configure_api=configure_api,
    )
    subscribed = Event()
    mark_subscribed = Connections.subscribed

    def record_subscription(connections):
        mark_subscribed(connections)
        subscribed.set()

    monkeypatch.setattr(Connections, "subscribed", record_subscription)
    redis = app.extensions["redis"]
    client_name = f"ws-test-{uuid4().hex}"
    redis.connection_pool.connection_kwargs["client_name"] = client_name
    listener = app.extensions["ws_listener"]
    listener.start()
    listener.start()
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def subscription_id(previous=None):
        deadline = monotonic() + 5
        while monotonic() < deadline:
            ids = [
                client["id"]
                for client in redis.client_list(_type="pubsub")
                if client["name"] == client_name
            ]
            assert len(ids) <= 1
            if ids and ids[0] != previous:
                assert subscribed.wait(timeout=2)
                return ids[0]
            sleep(0.02)
        pytest.fail("WebSocket Redis subscription was not established")

    try:
        subscription_id()
        yield app, auth, server.server_port, redis, subscription_id, subscribed
    finally:
        listener.stop()
        server.shutdown()
        thread.join(timeout=3)
        server.server_close()


def open_session(stack, auth, port, session):
    auth.checked[session].clear()
    events = stack.enter_context(ws_client(port, session=session))
    assert isinstance(next(events), AcceptConnection)
    assert auth.checked[session].wait(timeout=2)
    return events


def test_origin_and_unauthorized_upgrade(ws_server):
    _, _, port, _, _, _ = ws_server
    with ws_client(port, origin="http://wrong.example.test") as events:
        rejected = next(events)
        assert isinstance(rejected, RejectConnection)
        assert rejected.status_code == 403
    with ws_client(port) as events:
        assert isinstance(next(events), AcceptConnection)
        assert next(events).code == 4401


def test_redis_fanout_limit_and_session_revocation(ws_server):
    app, auth, port, redis, _, _ = ws_server
    publisher = app.extensions["event_publisher"]
    with ExitStack() as stack:
        admin_one = open_session(stack, auth, port, "admin-one")
        admin_two = open_session(stack, auth, port, "admin-two")
        fisher = open_session(stack, auth, port, "fisher")

        with ws_client(port, session="admin-one") as excess:
            assert isinstance(next(excess), AcceptConnection)
            assert next(excess).code == 1013

        redis.publish(
            EVENT_CHANNEL,
            '{"type":"role_request.created","data":{"request_id":"42","role":"fisher"}}',
        )
        assert publisher.publish_event(ROLE_REQUEST_CREATED, {"request_id": "7"})
        for events in (admin_one, admin_two):
            message = next(events)
            assert isinstance(message, TextMessage)
            assert json.loads(message.data) == {
                "type": ROLE_REQUEST_CREATED,
                "data": {"request_id": "7"},
            }

        # The revoke frame must be the next frame on the fisher socket.
        assert publisher.publish_event(SESSION_REVOKED, {"session_id": "fisher"})
        close = next(fisher)
        assert isinstance(close, CloseConnection)
        assert close.code == 4401
        assert publisher.publish_event(ROLE_REQUEST_CREATED, {"request_id": "8"})
        assert json.loads(next(admin_one).data)["data"]["request_id"] == "8"


def test_redis_disconnect_resubscribes_and_shutdown_closes_socket(ws_server):
    app, auth, port, redis, subscription_id, subscribed = ws_server
    publisher = app.extensions["event_publisher"]
    with ExitStack() as stack:
        admin = open_session(stack, auth, port, "admin-one")
        original = subscription_id()
        subscribed.clear()
        assert redis.client_kill_filter(_id=original) == 1
        close = next(admin)
        assert isinstance(close, CloseConnection)
        assert close.code == 1013

        subscription_id(previous=original)
        admin = open_session(stack, auth, port, "admin-one")
        assert publisher.publish_event(ROLE_REQUEST_CREATED, {"request_id": "7"})
        assert json.loads(next(admin).data)["data"] == {"request_id": "7"}
        app.extensions["ws_listener"].stop()
        close = next(admin)
        assert isinstance(close, CloseConnection)
        assert close.code == 1001
        assert (
            publisher.publish_event(ROLE_REQUEST_CREATED, {"request_id": "8"}) is False
        )


@contextmanager
def run_process(command, log_path, *, cwd, env=None):
    with log_path.open("w") as log:
        process = subprocess.Popen(
            command, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT
        )
        try:
            yield process
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=13)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=3)


def nginx_config(tmp_path, template, client_port, engine_port):
    proxy = tmp_path / "proxy.conf"
    proxy.write_text(
        template.read_text()
        .replace("${ENGINE_UPSTREAM}", f"127.0.0.1:{engine_port}")
        .replace("listen 80;", f"listen 127.0.0.1:{client_port};")
    )
    config = tmp_path / "nginx.conf"
    config.write_text(
        "worker_processes 1;\n"
        "pid nginx.pid;\n"
        "events {}\n"
        "http {\n"
        "  access_log off;\n"
        "  client_body_temp_path client_body;\n"
        "  proxy_temp_path proxy;\n"
        "  fastcgi_temp_path fastcgi;\n"
        "  uwsgi_temp_path uwsgi;\n"
        "  scgi_temp_path scgi;\n"
        "  include proxy.conf;\n"
        "}\n"
    )
    return config


def checked_sessions(port):
    with closing(HTTPConnection("127.0.0.1", port, timeout=1)) as http:
        http.request("GET", "/api/v1/ws-probe")
        response = http.getresponse()
        payload = response.read()
        if response.status == 200:
            return json.loads(payload)["checked"]


def test_engine_websockets_through_nginx_keep_http_available_and_close_on_shutdown(
    rq_redis, tmp_path
):
    nginx = shutil.which("nginx")
    root = Path(__file__).resolve().parents[3]
    template = root / "frontend" / "nginx.conf"
    if nginx is None:
        pytest.skip("Install nginx to run the Engine proxy test.")
    assert template.is_file(), (
        "Make frontend/nginx.conf available to the backend tests."
    )

    with socket() as engine_socket, socket() as client_socket:
        engine_socket.bind(("127.0.0.1", 0))
        client_socket.bind(("127.0.0.1", 0))
        engine_port = engine_socket.getsockname()[1]
        client_port = client_socket.getsockname()[1]

    limit = 8
    test_dir = Path(__file__).resolve().parent
    env = dict(
        os.environ,
        ENGINE_APP="ws_engine_probe:create_probe_app()",
        ENGINE_PORT=str(engine_port),
        WORKER_MODULE="backend.worker",
        ALLOWED_ORIGINS=ORIGIN,
        WS_MAX_CONNECTIONS=str(limit),
        PATH=os.pathsep.join(
            filter(None, (str(Path(sys.executable).parent), os.environ.get("PATH")))
        ),
        PYTHONPATH=os.pathsep.join(
            filter(None, (str(test_dir), os.environ.get("PYTHONPATH")))
        ),
    )
    config = nginx_config(tmp_path, template, client_port, engine_port)
    engine_log = tmp_path / "engine.log"
    nginx_log = tmp_path / "nginx.log"

    with ExitStack() as stack:
        engine = stack.enter_context(
            run_process(
                [sys.executable, "-m", "backend.bootstrap.engine"],
                engine_log,
                cwd=root,
                env=env,
            )
        )
        proxy = stack.enter_context(
            run_process(
                [
                    nginx,
                    "-p",
                    f"{tmp_path}/",
                    "-c",
                    str(config),
                    "-e",
                    "stderr",
                    "-g",
                    "daemon off;",
                ],
                nginx_log,
                cwd=root,
            )
        )
        deadline = monotonic() + 10
        while monotonic() < deadline:
            assert engine.poll() is None, engine_log.read_text()
            assert proxy.poll() is None, nginx_log.read_text()
            try:
                if (
                    checked_sessions(client_port) == 0
                    and rq_redis.pubsub_numsub(EVENT_CHANNEL)[0][1] == 1
                ):
                    break
            except OSError:
                pass
            sleep(0.05)
        else:
            pytest.fail(engine_log.read_text() + nginx_log.read_text())

        sockets = []
        for i in range(limit):
            events = stack.enter_context(
                ws_client(client_port, session=f"engine-test-{i}")
            )
            assert isinstance(next(events), AcceptConnection)
            sockets.append(events)

        with ws_client(client_port, session="engine-test-excess") as excess:
            assert isinstance(next(excess), AcceptConnection)
            assert next(excess).code == TRY_AGAIN

        deadline = monotonic() + 3
        while monotonic() < deadline:
            if checked_sessions(client_port) == limit:
                break
            sleep(0.05)
        else:
            pytest.fail("HTTP did not confirm that all WebSocket sessions were active.")

        publisher = RedisEventPublisher(rq_redis, logging.getLogger(__name__))
        assert publisher.publish_event(ROLE_REQUEST_CREATED, {"request_id": "7"})
        for events in sockets:
            message = next(events)
            assert isinstance(message, TextMessage)
            assert json.loads(message.data) == {
                "type": ROLE_REQUEST_CREATED,
                "data": {"request_id": "7"},
            }
        assert checked_sessions(client_port) == limit

        engine.terminate()
        for events in sockets:
            close = next(events)
            assert isinstance(close, CloseConnection)
            assert close.code == GOING_AWAY
        assert engine.wait(timeout=12) == 0, engine_log.read_text()
        assert "exceeded the shutdown deadline" not in engine_log.read_text()
        assert "exceeded shutdown deadline" not in engine_log.read_text()
