from redis import Redis
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from redis.retry import Retry

from backend.bootstrap.config import RedisSettings


def build_redis(settings: RedisSettings) -> Redis:
    """Create a lazy, binary Redis client for use within one process."""
    return Redis.from_url(
        settings.url,
        socket_connect_timeout=settings.connect_timeout,
        socket_timeout=settings.socket_timeout,
        decode_responses=False,
        retry=Retry(NoBackoff(), 0),
    )


def redis_is_ready(client: Redis) -> bool:
    try:
        return client.ping() is True
    except RedisError:
        return False
