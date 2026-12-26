from math import isfinite
from socket import SHUT_RDWR
from time import monotonic, time
from typing import Callable, Optional, Protocol

from flask import Blueprint, Flask, abort, request
from flask_sock import Sock
from simple_websocket import ConnectionClosed
from wsproto.utilities import LocalProtocolError

from backend.services.errors import Unavailable
from backend.services.realtime import (
    AUTH_REQUIRED,
    TRY_AGAIN,
    NotificationConnection,
    WebSocketIdentity,
)


class WebSocketAuth(Protocol):
    def authenticate(self) -> Optional[WebSocketIdentity]:
        """Read the access cookie and verify JWT, active SID and current SQL identity."""
        ...

    def revalidate(self, identity: WebSocketIdentity) -> Optional[WebSocketIdentity]:
        """Read fresh SID and SQL state and carry forward the original access expiry.

        Return None for a missing user or inactive SID. Raise Unavailable when a
        dependency fails. Use a short-lived SQL session for each check.
        """
        ...


def register_websocket(
    app: Flask,
    admit: Callable[[], Optional[NotificationConnection]],
    allowed_origins: tuple[str, ...],
    *,
    auth_check_interval: float,
    receive_timeout: float,
    write_timeout: float,
) -> None:
    blueprint = Blueprint("realtime", __name__)

    @blueprint.before_request
    def validate_origin() -> None:
        if request.headers.get("Origin") not in allowed_origins:
            abort(403)

    @Sock().route("/ws", bp=blueprint)
    def notifications(ws):
        connection = None
        close_code = 1000
        try:
            ws.sock.settimeout(write_timeout)
            auth: Optional[WebSocketAuth] = app.extensions.get("ws_auth")
            if auth is None:
                close_code = AUTH_REQUIRED
                return
            connection = admit()
            if connection is None:
                close_code = TRY_AGAIN
                return
            identity = auth.authenticate()
            if (
                identity is None
                or identity.role not in ("fisher", "author", "admin")
                or not isfinite(identity.expires_at)
                or identity.expires_at <= time()
            ):
                close_code = AUTH_REQUIRED
                return
            connection.authenticate(identity)

            check_at = monotonic() + auth_check_interval
            while connection.close_code is None:
                if identity.expires_at <= time():
                    close_code = AUTH_REQUIRED
                    break
                message = connection.next_message()
                if message is not None or monotonic() >= check_at:
                    if (
                        auth.revalidate(identity) != identity
                        or identity.expires_at <= time()
                    ):
                        close_code = AUTH_REQUIRED
                        break
                    check_at = monotonic() + auth_check_interval
                if connection.close_code is not None:
                    break
                if message is not None:
                    ws.send(message)
                timeout = receive_timeout if message is None else 0
                if ws.receive(timeout=timeout) is not None:
                    close_code = 1008
                    break
            close_code = connection.close_code or close_code
        except (Unavailable, TimeoutError):
            close_code = TRY_AGAIN
        except (ConnectionClosed, LocalProtocolError, OSError):
            pass
        except Exception:
            close_code = 1011
            app.logger.error("WebSocket handler failed.")
        finally:
            try:
                ws.close(reason=close_code)
            except (ConnectionClosed, LocalProtocolError, OSError):
                pass
            finally:
                try:
                    # Wake the protocol reader so it releases the socket promptly.
                    ws.sock.shutdown(SHUT_RDWR)
                except OSError:
                    pass
                if connection is not None:
                    connection.release()

    app.register_blueprint(blueprint)
