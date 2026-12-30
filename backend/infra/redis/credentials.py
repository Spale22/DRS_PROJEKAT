"""Narrow Redis budgets for expensive registration and password operations."""

from redis import Redis
from redis.exceptions import RedisError

from backend.infra.redis.keys import redis_key
from backend.services.errors import Unavailable
from backend.services.login import LoginThrottled


REGISTRATION_LIMIT = 30
REGISTRATION_WINDOW_SECONDS = 60
PASSWORD_LIMIT = 5
PASSWORD_WINDOW_SECONDS = 15 * 60


class RedisCredentialBudget:
    def __init__(self, client: Redis) -> None:
        self._client = client

    def check_registration(self, client_ip: str) -> None:
        key = redis_key(f"credential:registration:{client_ip}")
        self._check(
            key,
            REGISTRATION_LIMIT,
            REGISTRATION_WINDOW_SECONDS,
            "Registracija je privremeno ograničena. Pokušajte ponovo kasnije.",
        )

    def check_password(self, account_id: str) -> None:
        key = redis_key(f"credential:password:{account_id}")
        self._check(
            key,
            PASSWORD_LIMIT,
            PASSWORD_WINDOW_SECONDS,
            "Promena lozinke je privremeno ograničena. Pokušajte ponovo kasnije.",
        )

    def finish_password(self, account_id: str, *, succeeded: bool) -> None:
        key = redis_key(f"credential:password:{account_id}")
        try:
            if succeeded:
                self._client.delete(key)
            else:
                count = self._client.incr(key)
                if count == 1:
                    self._client.expire(key, PASSWORD_WINDOW_SECONDS)
        except RedisError:
            raise Unavailable(
                "Provera lozinke trenutno nije dostupna. Pokušajte ponovo kasnije."
            ) from None

    def _check(self, key: str, limit: int, window: int, throttled: str) -> None:
        try:
            with self._client.pipeline(transaction=True) as pipeline:
                pipeline.incr(key)
                pipeline.ttl(key)
                count, ttl = pipeline.execute()
            if count == 1:
                self._client.expire(key, window)
                ttl = window
            if count > limit:
                retry_after = max(1, ttl if ttl > 0 else window)
                raise LoginThrottled(retry_after)
        except LoginThrottled:
            raise
        except RedisError:
            raise Unavailable(
                "Credential provera trenutno nije dostupna. Pokušajte ponovo kasnije."
            ) from None
