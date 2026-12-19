"""Redis lock and guarded pointer operations for weather refresh scheduling."""

from typing import Optional

from redis import Redis
from redis.exceptions import LockNotOwnedError, RedisError
from redis.lock import Lock

from backend.infra.redis.keys import redis_key
from backend.services.cache import CacheUnavailable
from backend.services.weather_cache import WeatherLockLease

_RESERVE_JOB = """
if redis.call('get', KEYS[1]) ~= ARGV[1] then
    return 0
end
if redis.call('pttl', KEYS[1]) < tonumber(ARGV[2]) then
    return 0
end
if redis.call('exists', KEYS[3], KEYS[4]) ~= 0 then
    return 0
end
local current = redis.call('get', KEYS[2])
if ARGV[3] == '1' then
    if current ~= ARGV[4] then
        return 0
    end
elseif current ~= false then
    return 0
end
redis.call('set', KEYS[2], ARGV[5], 'EX', ARGV[6])
return 1
"""

_CAN_ENQUEUE = """
if redis.call('get', KEYS[1]) ~= ARGV[1]
    or redis.call('pttl', KEYS[1]) < tonumber(ARGV[2])
    or redis.call('get', KEYS[2]) ~= ARGV[3]
    or redis.call('exists', KEYS[3], KEYS[4]) ~= 0 then
    return 0
end
return 1
"""

_DISCARD_JOB = """
if redis.call('get', KEYS[1]) == ARGV[1]
    and redis.call('get', KEYS[2]) == ARGV[2] then
    return redis.call('del', KEYS[2])
end
return 0
"""


class RedisWeatherLockLease:
    def __init__(self, client: Redis, lock: Lock, key: str, token: str) -> None:
        self._client = client
        self._lock = lock
        self._key = key
        self._token = token

    def reserve_job(
        self,
        pointer_key: str,
        fresh_key: str,
        retry_key: str,
        expected_pointer: Optional[bytes],
        job_id: str,
        *,
        ttl_seconds: int,
        min_remaining_ms: int,
    ) -> bool:
        try:
            return bool(self._client.eval(
                _RESERVE_JOB,
                4,
                self._key,
                redis_key(pointer_key),
                redis_key(fresh_key),
                redis_key(retry_key),
                self._token,
                min_remaining_ms,
                "1" if expected_pointer is not None else "0",
                expected_pointer if expected_pointer is not None else b"",
                job_id,
                ttl_seconds,
            ))
        except RedisError:
            raise CacheUnavailable() from None

    def can_enqueue(
        self,
        pointer_key: str,
        fresh_key: str,
        retry_key: str,
        job_id: str,
        *,
        min_remaining_ms: int,
    ) -> bool:
        try:
            return bool(self._client.eval(
                _CAN_ENQUEUE,
                4,
                self._key,
                redis_key(pointer_key),
                redis_key(fresh_key),
                redis_key(retry_key),
                self._token,
                min_remaining_ms,
                job_id,
            ))
        except RedisError:
            raise CacheUnavailable() from None

    def discard_job(self, pointer_key: str, job_id: str) -> bool:
        try:
            return bool(self._client.eval(
                _DISCARD_JOB,
                2,
                self._key,
                redis_key(pointer_key),
                self._token,
                job_id,
            ))
        except RedisError:
            raise CacheUnavailable() from None

    def release(self) -> bool:
        try:
            self._lock.release()
            return True
        except LockNotOwnedError:
            return False
        except RedisError:
            raise CacheUnavailable() from None


class RedisWeatherLockStore:
    def __init__(self, client: Redis) -> None:
        self._client = client

    def acquire(
        self, key: str, token: str, ttl_seconds: int
    ) -> Optional[WeatherLockLease]:
        qualified_key = redis_key(key)
        try:
            lock = self._client.lock(qualified_key, timeout=ttl_seconds, blocking=False)
            if not lock.acquire(blocking=False, token=token):
                return None
            return RedisWeatherLockLease(self._client, lock, qualified_key, token)
        except RedisError:
            raise CacheUnavailable() from None
