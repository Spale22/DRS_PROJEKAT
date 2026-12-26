from dataclasses import replace
from threading import Lock
from time import time

from flask import request

from backend.bootstrap.app import create_app
from backend.bootstrap.config import Settings
from backend.services.realtime import WebSocketIdentity


class TestAuth:
    def __init__(self):
        self._checked = set()
        self._lock = Lock()

    def authenticate(self):
        session_id = request.cookies.get("test_access")
        if not session_id or not session_id.startswith("engine-test-"):
            return None
        return WebSocketIdentity("1", session_id, "admin", 1, time() + 60)

    def revalidate(self, identity):
        with self._lock:
            self._checked.add(identity.session_id)
        return identity

    def checked_count(self):
        with self._lock:
            return len(self._checked)


def create_probe_app():
    settings = Settings.from_env()
    settings = replace(
        settings, websocket=replace(settings.websocket, auth_check_interval_seconds=0.1)
    )

    def configure_api(app, api, _database):
        auth = TestAuth()
        app.extensions["ws_auth"] = auth

        @api.get("/ws-probe")
        def status():
            return {"checked": auth.checked_count()}

    return create_app(settings, configure_api=configure_api)
