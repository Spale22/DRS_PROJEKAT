import re
from dataclasses import dataclass, field
from typing import Mapping, Optional, Protocol


ROLE_REQUEST_CREATED = "role_request.created"
SESSION_REVOKED = "session.revoked"
AUTH_REQUIRED = 4401
TRY_AGAIN = 1013
GOING_AWAY = 1001


@dataclass(frozen=True)
class WebSocketIdentity:
    user_id: str
    session_id: str = field(repr=False)
    role: str
    auth_version: int
    expires_at: float


class NotificationConnection(Protocol):
    @property
    def close_code(self) -> Optional[int]:
        ...

    def authenticate(self, identity: WebSocketIdentity) -> None:
        ...

    def next_message(self) -> Optional[str]:
        """Take a pending notification without blocking."""
        ...

    def release(self) -> None:
        """Return the admission slot when the WebSocket handler exits."""
        ...


def event_payload(event_type: str, data: Mapping[str, str]) -> dict:
    """Validate the server event and build its JSON envelope."""
    if event_type == ROLE_REQUEST_CREATED and data.keys() == {"request_id"}:
        request_id = data["request_id"]
        if isinstance(request_id, str) and re.fullmatch(r"[1-9][0-9]{0,19}", request_id):
            return {"type": event_type, "data": {"request_id": request_id}}
    if event_type == SESSION_REVOKED and data.keys() == {"session_id"}:
        session_id = data["session_id"]
        if isinstance(session_id, str) and 0 < len(session_id) <= 128:
            return {"type": event_type, "data": {"session_id": session_id}}
    raise ValueError("Invalid real-time event.")


class EventPublisher(Protocol):
    def publish_event(self, event_type: str, data: Mapping[str, str]) -> bool:
        """Publish after commit. False means Redis failed or had no subscribers."""
        ...
