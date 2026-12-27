from dataclasses import dataclass
from queue import Empty, Full, Queue
from threading import BoundedSemaphore, Lock
from time import time
from typing import Callable, Optional

from backend.services.realtime import (
    AUTH_REQUIRED,
    GOING_AWAY,
    TRY_AGAIN,
    WebSocketIdentity,
)


@dataclass(eq=False)
class Connection:
    _owner: "Connections"
    _messages: Queue[str]
    identity: Optional[WebSocketIdentity] = None
    close_code: Optional[int] = None

    def authenticate(self, identity: WebSocketIdentity) -> None:
        self._owner._authenticate(self, identity)

    def next_message(self) -> Optional[str]:
        try:
            return self._messages.get_nowait()
        except Empty:
            return None

    def release(self) -> None:
        self._owner._remove(self)


class Connections:
    def __init__(self, limit: int, queue_size: int):
        if limit < 1 or queue_size < 1:
            raise ValueError("WebSocket connection and queue limits must be positive.")
        self._slots = BoundedSemaphore(limit)
        self._queue_size = queue_size
        self._lock = Lock()
        self._connections: set[Connection] = set()
        self._ready = False
        self._stopping = False

    def admit(self) -> Optional[Connection]:
        with self._lock:
            if (
                not self._ready
                or self._stopping
                or not self._slots.acquire(blocking=False)
            ):
                return None
            connection = Connection(self, Queue(maxsize=self._queue_size))
            self._connections.add(connection)
            return connection

    def _authenticate(
        self, connection: Connection, identity: WebSocketIdentity
    ) -> None:
        with self._lock:
            connection.identity = identity

    def _remove(self, connection: Connection) -> None:
        with self._lock:
            self._connections.remove(connection)
            self._slots.release()

    def subscribed(self) -> None:
        with self._lock:
            self._ready = True

    def disconnected(self, *, stopping: bool = False) -> None:
        with self._lock:
            self._ready = False
            self._stopping |= stopping
            for connection in self._connections:
                if connection.close_code is None:
                    connection.close_code = GOING_AWAY if self._stopping else TRY_AGAIN

    def send_to_role(self, role: str, message: str) -> None:
        self._send(message, lambda identity: identity.role == role)

    def connected_user_ids(self) -> frozenset[str]:
        with self._lock:
            now = time()
            return frozenset(
                connection.identity.user_id
                for connection in self._connections
                if connection.close_code is None
                and connection.identity is not None
                and connection.identity.expires_at > now
            )

    def send_to_users(self, user_ids: set[str], message: str) -> None:
        self._send(message, lambda identity: identity.user_id in user_ids)

    def _send(self, message: str, matches: Callable[[WebSocketIdentity], bool]) -> None:
        with self._lock:
            for connection in self._connections:
                identity = connection.identity
                if (
                    connection.close_code is not None
                    or identity is None
                    or not matches(identity)
                ):
                    continue
                try:
                    connection._messages.put_nowait(message)
                except Full:
                    connection.close_code = TRY_AGAIN

    def revoke(self, session_id: str) -> None:
        with self._lock:
            for connection in self._connections:
                identity = connection.identity
                if identity is not None and identity.session_id == session_id:
                    connection.close_code = AUTH_REQUIRED
