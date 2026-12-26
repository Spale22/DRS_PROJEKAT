"""Generation-based ranking cache using the shared binary Cache port."""

import logging
from enum import Enum
from typing import Callable, Protocol, Tuple

from backend.services.cache import Cache, CacheUnavailable

LOGGER = logging.getLogger(__name__)


class Ranking(str, Enum):
    LOCATIONS = "locations"
    AUTHORS = "authors"


class RankingChange(str, Enum):
    LOCATION = "location"
    RATING = "rating"
    FAVORITE = "favorite"
    AUTHOR_PROFILE = "author_profile"
    USER_DELETED = "user_deleted"
    CATCH = "catch"
    COMMENT = "comment"


class RankingGenerations(Protocol):
    def current(self, ranking: Ranking) -> int: ...

    def advance(self, rankings: Tuple[Ranking, ...]) -> None: ...


def affected_rankings(change: RankingChange) -> Tuple[Ranking, ...]:
    if change in (
        RankingChange.LOCATION,
        RankingChange.RATING,
        RankingChange.AUTHOR_PROFILE,
        RankingChange.USER_DELETED,
    ):
        return Ranking.LOCATIONS, Ranking.AUTHORS
    if change == RankingChange.FAVORITE:
        return (Ranking.LOCATIONS,)
    return ()


class RankingCache:
    def __init__(
        self, cache: Cache, generations: RankingGenerations, ttl_seconds: int
    ) -> None:
        self._cache = cache
        self._generations = generations
        self._ttl_seconds = ttl_seconds

    def get_or_load(self, ranking: Ranking, load: Callable[[], bytes]) -> bytes:
        """Load serialized DTO bytes; loader must start SQL read after generation capture."""
        try:
            generation = self._generations.current(ranking)
            key = f"rank:{ranking.value}:{generation}"
            cached = self._cache.get(key)
        except CacheUnavailable:
            LOGGER.warning("Ranking cache read failed: %s", ranking.value)
            return load()
        if cached is not None:
            return cached

        value = load()
        try:
            self._cache.set(key, value, ttl_seconds=self._ttl_seconds)
        except CacheUnavailable:
            LOGGER.warning("Ranking cache fill failed: %s", ranking.value)
        return value

    def invalidate_after_commit(self, change: RankingChange) -> bool:
        """Best effort only; call after SQL commit. False means invalidation failed."""
        rankings = affected_rankings(change)
        if not rankings:
            return True
        try:
            self._generations.advance(rankings)
        except CacheUnavailable:
            LOGGER.warning("Ranking invalidation failed: %s", change.value)
            return False
        return True
