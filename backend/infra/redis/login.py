"""Atomic login protection on the project's shared Redis client."""

import hmac
from uuid import uuid4

from redis import Redis
from redis.exceptions import RedisError

from backend.domain.users import normalize_email
from backend.infra.redis.keys import redis_key
from backend.services.errors import Unavailable
from backend.services.login import (
    BLOCK_SECONDS,
    FAILURE_LIMIT,
    FAILURE_WINDOW_SECONDS,
    IP_LIMIT,
    IP_WINDOW_SECONDS,
    LoginThrottled,
)


_CHECK = """
local count = tonumber(redis.call('GET', KEYS[1]) or '0')
local ip_ttl = redis.call('PTTL', KEYS[1])
if ip_ttl == -1 then return redis.error_reply('AUTH_IP_TTL') end
if count >= tonumber(ARGV[1]) then
    return {2, math.max(1, math.ceil(ip_ttl / 1000))}
end
count = redis.call('INCR', KEYS[1])
if count == 1 then redis.call('PEXPIRE', KEYS[1], ARGV[2]) end
local ttl = redis.call('PTTL', KEYS[2])
if ttl == -1 then return redis.error_reply('AUTH_BLOCK_TTL') end
if ttl >= 0 then return {1, math.max(1, math.ceil(ttl / 1000))} end
return {0, 0}
"""

_FINISH = """
local ttl = redis.call('PTTL', KEYS[2])
if ttl == -1 then return redis.error_reply('AUTH_BLOCK_TTL') end
if ttl >= 0 then return {1, math.max(1, math.ceil(ttl / 1000))} end
if ARGV[1] == '1' then
    redis.call('DEL', KEYS[1])
    return {0, 0}
end
local clock = redis.call('TIME')
local now = tonumber(clock[1]) * 1000 + math.floor(tonumber(clock[2]) / 1000)
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now - tonumber(ARGV[2]))
redis.call('ZADD', KEYS[1], now, ARGV[5])
redis.call('PEXPIRE', KEYS[1], ARGV[2])
if redis.call('ZCARD', KEYS[1]) >= tonumber(ARGV[3]) then
    redis.call('SET', KEYS[2], '1', 'PX', ARGV[4])
    redis.call('DEL', KEYS[1])
    return {1, math.ceil(tonumber(ARGV[4]) / 1000)}
end
return {0, 0}
"""


class RedisLoginAttempts:
    def __init__(self, client: Redis, hmac_secret: bytes) -> None:
        if not isinstance(hmac_secret, bytes) or len(hmac_secret) < 32:
            raise ValueError("Login HMAC secret must contain at least 32 bytes.")
        self._client = client
        self._secret = hmac_secret

    def _account_keys(self, email: str) -> tuple[str, str]:
        digest = hmac.digest(
            self._secret,
            b"login-email:" + normalize_email(email).encode("utf-8"),
            "sha256",
        ).hex()
        return redis_key(f"auth:failed:{digest}"), redis_key(f"auth:block:{digest}")

    def _run(self, script: str, keys: tuple[str, ...], *args) -> None:
        try:
            result = self._client.eval(script, len(keys), *keys, *args)
        except RedisError:
            raise Unavailable(
                "Prijava trenutno nije dostupna. Pokušajte ponovo kasnije."
            ) from None
        if result == [0, 0]:
            return
        if (
            isinstance(result, list)
            and len(result) == 2
            and result[0] in (1, 2)
            and type(result[1]) is int
            and result[1] > 0
        ):
            raise LoginThrottled(result[1])
        raise Unavailable("Prijava trenutno nije dostupna. Pokušajte ponovo kasnije.")

    def check(self, email: str, client_ip: str) -> None:
        _, block = self._account_keys(email)
        self._run(
            _CHECK,
            (redis_key(f"auth:ip:{client_ip}"), block),
            IP_LIMIT,
            IP_WINDOW_SECONDS * 1000,
        )

    def finish(self, email: str, *, succeeded: bool) -> None:
        failed, block = self._account_keys(email)
        self._run(
            _FINISH,
            (failed, block),
            int(succeeded),
            FAILURE_WINDOW_SECONDS * 1000,
            FAILURE_LIMIT,
            BLOCK_SECONDS * 1000,
            uuid4().hex,
        )
