import json
from math import isfinite

from redis import Redis
from redis.exceptions import RedisError

from backend.infra.redis.keys import redis_key
from backend.services.cache import CacheUnavailable
from backend.services.weather_breaker import BreakerSnapshot, BreakerState, BreakerStore


class RedisBreakerStore(BreakerStore):
    def __init__(self, client: Redis) -> None:
        self._client = client
        self._key = redis_key("weather:breaker")

    def read(self) -> BreakerSnapshot:
        try:
            raw = self._client.get(self._key)
            if raw is None:
                return BreakerSnapshot()
            data = json.loads(raw)
            state = BreakerState(data["state"])
            failures = data["failures"]
            deadline = data["open_until"]
            if (
                type(failures) is not int
                or failures < 0
                or type(deadline) not in (int, float)
                or not isfinite(deadline)
                or deadline < 0
            ):
                raise ValueError("Invalid breaker snapshot.")
            return BreakerSnapshot(state, failures, deadline)
        except (RedisError, ValueError, TypeError, KeyError, OverflowError):
            raise CacheUnavailable() from None

    def write(self, snapshot: BreakerSnapshot) -> None:
        try:
            self._client.set(
                self._key,
                json.dumps(
                    {
                        "state": snapshot.state.value,
                        "failures": snapshot.failures,
                        "open_until": snapshot.open_until,
                    }
                ).encode("utf-8"),
            )
        except RedisError:
            raise CacheUnavailable() from None
