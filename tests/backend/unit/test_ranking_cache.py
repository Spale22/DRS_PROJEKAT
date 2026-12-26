from unittest.mock import Mock

import pytest

from backend.bootstrap.config import RANKING_TTL_SECONDS
from backend.services.cache import CacheUnavailable
from backend.services.ranking_cache import (
    Ranking,
    RankingCache,
    RankingChange,
    affected_rankings,
)


class MemoryCache:
    def __init__(self):
        self.data = {}
        self.ttls = {}

    def get(self, key):
        return self.data.get(key)

    def set(self, key, value, *, ttl_seconds):
        self.data[key] = value
        self.ttls[key] = ttl_seconds


class MemoryGenerations:
    def __init__(self):
        self.values = {ranking: 0 for ranking in Ranking}

    def current(self, ranking):
        return self.values[ranking]

    def advance(self, rankings):
        for ranking in rankings:
            self.values[ranking] += 1


def test_cache_hit_and_ttl():
    cache = MemoryCache()
    service = RankingCache(cache, MemoryGenerations(), RANKING_TTL_SECONDS)
    load = Mock(return_value=b"[]")
    assert service.get_or_load(Ranking.LOCATIONS, load) == b"[]"
    assert service.get_or_load(Ranking.LOCATIONS, load) == b"[]"
    load.assert_called_once_with()
    assert cache.ttls["rank:locations:0"] == 300


def test_old_sql_fill_cannot_pollute_new_generation():
    cache = MemoryCache()
    service = RankingCache(cache, MemoryGenerations(), RANKING_TTL_SECONDS)

    def slow_sql_read():
        service.invalidate_after_commit(RankingChange.RATING)
        return b"old"

    assert service.get_or_load(Ranking.LOCATIONS, slow_sql_read) == b"old"
    assert cache.data == {"rank:locations:0": b"old"}
    assert service.get_or_load(Ranking.LOCATIONS, lambda: b"new") == b"new"
    assert cache.data["rank:locations:1"] == b"new"


@pytest.mark.parametrize(
    "change,expected",
    [
        (RankingChange.LOCATION, tuple(Ranking)),
        (RankingChange.RATING, tuple(Ranking)),
        (RankingChange.AUTHOR_PROFILE, tuple(Ranking)),
        (RankingChange.USER_DELETED, tuple(Ranking)),
        (RankingChange.FAVORITE, (Ranking.LOCATIONS,)),
        (RankingChange.CATCH, ()),
        (RankingChange.COMMENT, ()),
    ],
)
def test_policy(change, expected):
    assert affected_rankings(change) == expected


@pytest.mark.parametrize("failure_at", ["generation", "read", "write"])
def test_sql_fallback_when_cache_unavailable(failure_at):
    cache = Mock()
    generations = Mock()
    generations.current.return_value = 0
    cache.get.return_value = None
    target = {"generation": generations.current, "read": cache.get, "write": cache.set}[
        failure_at
    ]
    target.side_effect = CacheUnavailable()
    load = Mock(return_value=b"sql")
    assert (
        RankingCache(cache, generations, RANKING_TTL_SECONDS).get_or_load(
            Ranking.AUTHORS, load
        )
        == b"sql"
    )
    load.assert_called_once_with()


def test_invalidation_failure_is_best_effort():
    generations = Mock()
    generations.advance.side_effect = CacheUnavailable()
    service = RankingCache(Mock(), generations, RANKING_TTL_SECONDS)
    assert service.invalidate_after_commit(RankingChange.RATING) is False


def test_sql_exception_is_not_swallowed():
    service = RankingCache(MemoryCache(), MemoryGenerations(), RANKING_TTL_SECONDS)
    with pytest.raises(RuntimeError):
        service.get_or_load(
            Ranking.AUTHORS, Mock(side_effect=RuntimeError("SQL failure"))
        )
