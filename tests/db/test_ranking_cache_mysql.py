"""Exercise the ranking cache contract with committed MySQL writes and Redis."""

import os

import pytest
from sqlalchemy import func, select

from backend.bootstrap.config import RANKING_TTL_SECONDS
from backend.bootstrap.config import RedisSettings
from backend.bootstrap.redis import build_redis
from backend.infra.persistence.models import Favorite, Location, Rating, User
from backend.infra.redis.cache import RedisCache
from backend.infra.redis.keys import redis_key
from backend.infra.redis.ranking_generations import RedisRankingGenerations, generation_key
from backend.services.ranking_cache import Ranking, RankingCache, RankingChange
from test_users import profile


@pytest.fixture
def ranking_redis():
    url = os.environ.get("TEST_REDIS_URL")
    if not url:
        pytest.skip("Set TEST_REDIS_URL to disposable Redis.")
    with build_redis(RedisSettings(url)) as client:
        pattern = redis_key("rank:*")
        assert not list(client.scan_iter(match=pattern)), "Use an empty disposable ranking namespace."
        try:
            yield client
        finally:
            keys = list(client.scan_iter(match=pattern))
            if keys:
                client.delete(*keys)


def test_ranking_cache_after_committed_location_rating_and_favorite_writes(
    ranking_redis, user_database
):
    with user_database.sessions.begin() as session:
        author = User(**profile(email="cache-author@example.test", role="author"))
        fisher = User(**profile(email="cache-fisher@example.test"))
        session.add_all([author, fisher])
        session.flush()
        author_id, fisher_id = author.id, fisher.id

    generations = RedisRankingGenerations(ranking_redis)
    cache = RankingCache(RedisCache(ranking_redis), generations, RANKING_TTL_SECONDS)
    loads = dict.fromkeys(Ranking, 0)

    def load(ranking):
        loads[ranking] += 1
        with user_database.sessions() as session:
            locations = session.scalar(select(func.count()).select_from(Location))
            rating_sum = session.scalar(select(func.coalesce(func.sum(Rating.value), 0)))
            favorites = session.scalar(select(func.count()).select_from(Favorite))
        values = (locations, int(rating_sum))
        if ranking == Ranking.LOCATIONS:
            values += (favorites,)
        return ":".join(map(str, values)).encode("ascii")

    def read(ranking):
        return cache.get_or_load(ranking, lambda: load(ranking))

    def current():
        return tuple(generations.current(ranking) for ranking in Ranking)

    def check_write(change, write, expected_generations, expected_locations, expected_authors):
        before = current()
        previous_loads = loads.copy()
        with user_database.sessions.begin() as session:
            result = write(session)
            session.flush()
            assert current() == before
        assert cache.invalidate_after_commit(change)
        assert current() == expected_generations
        assert read(Ranking.LOCATIONS) == expected_locations
        assert read(Ranking.AUTHORS) == expected_authors
        assert loads[Ranking.LOCATIONS] == previous_loads[Ranking.LOCATIONS] + 1
        assert loads[Ranking.AUTHORS] == previous_loads[Ranking.AUTHORS] + (
            change != RankingChange.FAVORITE
        )
        return result

    assert read(Ranking.LOCATIONS) == b"0:0:0"
    assert read(Ranking.AUTHORS) == b"0:0"
    assert current() == (0, 0)

    def create_location(session):
        location = Location(
            author_id=author_id, name="Cache test location", latitude=44, longitude=20,
            water_type="river", recommended_season="spring",
            recommended_time_of_day="morning", duration_minutes=60,
            difficulty="beginner", recommended_fisher_count=1,
            equipment_bait="Bait", technique_steps="Cast",
        )
        session.add(location)
        session.flush()
        return location.id

    location_id = check_write(
        RankingChange.LOCATION, create_location, (1, 1), b"1:0:0", b"1:0"
    )
    check_write(
        RankingChange.RATING,
        lambda session: session.add(Rating(location_id=location_id, user_id=fisher_id, value=4)),
        (2, 2), b"1:4:0", b"1:4",
    )

    def update_rating(session):
        session.get(Rating, (location_id, fisher_id)).value = 5

    check_write(RankingChange.RATING, update_rating, (3, 3), b"1:5:0", b"1:5")
    check_write(
        RankingChange.FAVORITE,
        lambda session: session.add(Favorite(user_id=fisher_id, location_id=location_id)),
        (4, 3), b"1:5:1", b"1:5",
    )
    check_write(
        RankingChange.FAVORITE,
        lambda session: session.delete(session.get(Favorite, (fisher_id, location_id))),
        (5, 3), b"1:5:0", b"1:5",
    )

    # A rolled-back SQL write must not trigger an invalidation.
    with user_database.sessions() as session:
        session.get(Rating, (location_id, fisher_id)).value = 1
        session.flush()
        session.rollback()
    assert current() == (5, 3)
    assert read(Ranking.LOCATIONS) == b"1:5:0"
    assert read(Ranking.AUTHORS) == b"1:5"
    with user_database.sessions() as session:
        assert session.get(Rating, (location_id, fisher_id)).value == 5

    check_write(
        RankingChange.RATING,
        lambda session: session.delete(session.get(Rating, (location_id, fisher_id))),
        (6, 4), b"1:0:0", b"1:0",
    )
    def edit_location(session):
        session.get(Location, location_id).name = "Updated cache test location"

    check_write(RankingChange.LOCATION, edit_location, (7, 5), b"1:0:0", b"1:0")
    with user_database.sessions() as session:
        assert session.get(Location, location_id).name == "Updated cache test location"

    check_write(
        RankingChange.LOCATION,
        lambda session: session.delete(session.get(Location, location_id)), (8, 6), b"0:0:0", b"0:0",
    )
    for ranking, generation in zip(Ranking, current()):
        assert ranking_redis.ttl(generation_key(ranking)) == -1
        assert 0 < ranking_redis.ttl(redis_key(f"rank:{ranking.value}:{generation}")) <= 300
