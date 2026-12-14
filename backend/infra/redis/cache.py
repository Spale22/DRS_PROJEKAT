from typing import Optional, cast

from redis import Redis
from redis.exceptions import RedisError

from backend.infra.redis.keys import redis_key
from backend.services.cache import Cache, CacheUnavailable


class RedisCache(Cache):
    def __init__(self, client: Redis) -> None:
        self._client = client

    def get(self, key: str) -> Optional[bytes]:
        try:
            return cast(Optional[bytes], self._client.get(redis_key(key)))
        except RedisError:
            raise CacheUnavailable() from None

    def set(self, key: str, value: bytes, *, ttl_seconds: int) -> None:
        if type(ttl_seconds) is not int or ttl_seconds <= 0:
            raise ValueError("Cache TTL must be a positive integer number of seconds.")
        try:
            self._client.set(redis_key(key), value, ex=ttl_seconds)
        except RedisError:
            raise CacheUnavailable() from None

    def delete(self, key: str) -> bool:
        try:
            return bool(self._client.delete(redis_key(key)))
        except RedisError:
            raise CacheUnavailable() from None
