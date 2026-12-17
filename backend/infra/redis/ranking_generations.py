from typing import Tuple

from redis import Redis
from redis.exceptions import RedisError

from backend.infra.redis.keys import redis_key
from backend.services.cache import CacheUnavailable
from backend.services.ranking_cache import Ranking, RankingGenerations


def generation_key(ranking: Ranking) -> str:
    return redis_key(f"rank:{ranking.value}:gen")


class RedisRankingGenerations(RankingGenerations):
    def __init__(self, client: Redis) -> None:
        self._client = client

    def current(self, ranking: Ranking) -> int:
        try:
            # INCRBY 0 atomically initializes absent keys to zero, without a TTL.
            return int(self._client.incrby(generation_key(ranking), 0))
        except RedisError:
            raise CacheUnavailable() from None

    def advance(self, rankings: Tuple[Ranking, ...]) -> None:
        if not rankings:
            return
        try:
            with self._client.pipeline(transaction=True) as transaction:
                for ranking in rankings:
                    transaction.incr(generation_key(ranking))
                transaction.execute()
        except RedisError:
            raise CacheUnavailable() from None
