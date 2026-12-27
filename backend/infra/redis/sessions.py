"""Active SID records with an absolute refresh deadline on shared Redis."""

from dataclasses import asdict
import json
from typing import Optional

from redis import Redis
from redis.exceptions import RedisError

from backend.infra.redis.keys import redis_key
from backend.services.authentication import SessionRecord
from backend.services.errors import Unavailable
from backend.services.resource_ids import is_resource_id


_UNAVAILABLE = "Autentifikacija trenutno nije dostupna. Pokušajte ponovo kasnije."


class RedisSessionStore:
    def __init__(self, client: Redis) -> None:
        self._client = client

    def create(self, session_id: str, record: SessionRecord) -> None:
        payload = json.dumps(asdict(record), separators=(",", ":"))
        try:
            created = self._client.set(
                redis_key(f"auth:session:{session_id}"),
                payload,
                nx=True,
                exat=record.expires_at,
            )
        except RedisError:
            raise Unavailable(_UNAVAILABLE) from None
        if not created:
            raise Unavailable(_UNAVAILABLE)

    def get(self, session_id: str) -> Optional[SessionRecord]:
        try:
            raw = self._client.get(redis_key(f"auth:session:{session_id}"))
            if raw is None:
                return None
            data = json.loads(raw)
            if (
                not isinstance(data, dict)
                or data.keys() != {"user_id", "auth_version", "expires_at"}
                or not is_resource_id(data["user_id"])
                or type(data["auth_version"]) is not int
                or data["auth_version"] < 1
                or type(data["expires_at"]) is not int
                or data["expires_at"] < 1
            ):
                raise ValueError
            return SessionRecord(**data)
        except (RedisError, ValueError, TypeError, KeyError):
            raise Unavailable(_UNAVAILABLE) from None

    def revoke(self, session_id: str) -> None:
        try:
            self._client.delete(redis_key(f"auth:session:{session_id}"))
        except RedisError:
            raise Unavailable(_UNAVAILABLE) from None
