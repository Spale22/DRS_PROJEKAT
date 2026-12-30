"""Exercise the ranking cache contract with committed MySQL writes and Redis."""

import json
import os
from io import BytesIO

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import delete, event, func, select

from backend.bootstrap.config import RANKING_TTL_SECONDS, RedisSettings
from backend.bootstrap.redis import build_redis
from backend.infra.persistence.models import (
    Catch,
    CatchImage,
    Favorite,
    FishSpecies,
    Location,
    Rating,
    Tag,
    User,
)
from backend.infra.redis.cache import RedisCache
from backend.infra.redis.keys import redis_key
from backend.infra.redis.ranking_generations import (
    RedisRankingGenerations,
    generation_key,
)
from backend.services.errors import Unavailable
from backend.services.ranking_cache import Ranking, RankingCache, RankingChange
from test_auth_sessions_mysql import (  # noqa: F401
    AUTH,
    ORIGIN,
    access_headers,
    change_user,
    login,
    session_app,
)
from test_catches_mysql import catch_deletion_data, TEST_IMAGE  # noqa: F401
from test_locations_mysql import png
from test_registration_mysql import payload
from test_users import profile


@pytest.fixture
def ranking_redis():
    url = os.environ.get("TEST_REDIS_URL")
    if not url:
        pytest.skip("Set TEST_REDIS_URL to disposable Redis.")
    with build_redis(RedisSettings(url)) as client:
        pattern = redis_key("rank:*")
        assert not list(client.scan_iter(match=pattern)), (
            "Use an empty disposable ranking namespace."
        )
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
            rating_sum = session.scalar(
                select(func.coalesce(func.sum(Rating.value), 0))
            )
            favorites = session.scalar(select(func.count()).select_from(Favorite))
        values = (locations, int(rating_sum))
        if ranking == Ranking.LOCATIONS:
            values += (favorites,)
        return ":".join(map(str, values)).encode("ascii")

    def read(ranking):
        return cache.get_or_load(ranking, lambda: load(ranking))

    def current():
        return tuple(generations.current(ranking) for ranking in Ranking)

    def check_write(
        change, write, expected_generations, expected_locations, expected_authors
    ):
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
            author_id=author_id,
            name="Cache test location",
            latitude=44,
            longitude=20,
            water_type="river",
            recommended_season="spring",
            recommended_time_of_day="morning",
            duration_minutes=60,
            difficulty="beginner",
            recommended_fisher_count=1,
            equipment_bait="Bait",
            technique_steps="Cast",
        )
        session.add(location)
        session.flush()
        return location.id

    location_id = check_write(
        RankingChange.LOCATION, create_location, (1, 1), b"1:0:0", b"1:0"
    )
    check_write(
        RankingChange.RATING,
        lambda session: session.add(
            Rating(location_id=location_id, user_id=fisher_id, value=4)
        ),
        (2, 2),
        b"1:4:0",
        b"1:4",
    )

    def update_rating(session):
        session.get(Rating, (location_id, fisher_id)).value = 5

    check_write(RankingChange.RATING, update_rating, (3, 3), b"1:5:0", b"1:5")
    check_write(
        RankingChange.FAVORITE,
        lambda session: session.add(
            Favorite(user_id=fisher_id, location_id=location_id)
        ),
        (4, 3),
        b"1:5:1",
        b"1:5",
    )
    check_write(
        RankingChange.FAVORITE,
        lambda session: session.delete(session.get(Favorite, (fisher_id, location_id))),
        (5, 3),
        b"1:5:0",
        b"1:5",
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
        (6, 4),
        b"1:0:0",
        b"1:0",
    )

    def edit_location(session):
        session.get(Location, location_id).name = "Updated cache test location"

    check_write(RankingChange.LOCATION, edit_location, (7, 5), b"1:0:0", b"1:0")
    with user_database.sessions() as session:
        assert session.get(Location, location_id).name == "Updated cache test location"

    check_write(
        RankingChange.LOCATION,
        lambda session: session.delete(session.get(Location, location_id)),
        (8, 6),
        b"0:0:0",
        b"0:0",
    )
    for ranking, generation in zip(Ranking, current()):
        assert ranking_redis.ttl(generation_key(ranking)) == -1
        assert (
            0
            < ranking_redis.ttl(redis_key(f"rank:{ranking.value}:{generation}"))
            <= 300
        )


def test_slow_ranking_fill_cannot_populate_new_redis_generation(
    ranking_redis, user_database
):
    with user_database.sessions.begin() as session:
        author = User(**profile(email="slow-rank@example.test", role="author"))
        session.add(author)
        session.flush()
        author_id = author.id

    generations = RedisRankingGenerations(ranking_redis)
    cache = RankingCache(RedisCache(ranking_redis), generations, RANKING_TTL_SECONDS)
    before = generations.current(Ranking.LOCATIONS)

    def count_locations():
        with user_database.sessions() as session:
            return str(session.scalar(select(func.count()).select_from(Location))).encode()

    def slow_load():
        old = count_locations()
        with user_database.sessions.begin() as session:
            session.add(
                Location(
                    author_id=author_id,
                    name="Committed while loading",
                    latitude=44,
                    longitude=20,
                    water_type="Jezero",
                    recommended_season="spring",
                    recommended_time_of_day="morning",
                    duration_minutes=60,
                    difficulty="beginner",
                    recommended_fisher_count=1,
                    equipment_bait="bait",
                    technique_steps="cast",
                )
            )
        assert cache.invalidate_after_commit(RankingChange.LOCATION)
        return old

    assert cache.get_or_load(Ranking.LOCATIONS, slow_load) == b"0"
    after = generations.current(Ranking.LOCATIONS)
    assert after > before
    assert ranking_redis.get(redis_key(f"rank:locations:{before}")) == b"0"
    assert cache.get_or_load(Ranking.LOCATIONS, count_locations) == b"1"
    assert ranking_redis.get(redis_key(f"rank:locations:{after}")) == b"1"


def test_location_api_invalidates_rankings_only_after_committed_changes(
    ranking_redis,
    session_app,
    monkeypatch,
):
    app, author, database, _ = session_app

    author_id = app.config["TEST_USER_ID"]
    change_user(app, database, role="author")
    assert login(author).status_code == 200
    fisher = app.test_client()
    response = fisher.post(
        AUTH + "register",
        headers={"Origin": ORIGIN},
        json=payload(email="ranking-fisher@example.test"),
    )
    assert response.status_code == 201, response.json
    fisher_id = int(response.json["id"])
    assert login(fisher, email="ranking-fisher@example.test").status_code == 200

    with database.sessions.begin() as session:
        species = FishSpecies(name="Ranking species")
        tag = Tag(code="free", name="Free")
        session.add_all([species, tag])
        session.flush()
        species_id = species.id

    values = {
        "name": "First lake",
        "latitude": 44.812345,
        "longitude": 20.456789,
        "water_type": "Jezero",
        "target_species_ids": [species_id],
        "recommended_season": "spring",
        "recommended_time_of_day": "morning",
        "duration_minutes": 60,
        "difficulty": "beginner",
        "recommended_fisher_count": 1,
        "equipment_bait": "bait",
        "technique_steps": "cast",
        "tag_codes": ["free"],
    }
    generations = RedisRankingGenerations(ranking_redis)
    sessions = app.extensions["database"].sessions

    def current():
        return tuple(generations.current(ranking) for ranking in Ranking)

    def cache_key(ranking, generation):
        return redis_key(f"rank:{ranking.value}:{generation}")

    def cached_values():
        return tuple(
            ranking_redis.get(cache_key(ranking, generation))
            for ranking, generation in zip(Ranking, current())
        )

    def assert_rankings(expected_ids, expected_authors, author_name=None):
        popular = fisher.get("/api/v1/locations/popular")
        top = fisher.get("/api/v1/authors/top")
        assert popular.status_code == top.status_code == 200
        assert [item["id"] for item in popular.json["items"]] == expected_ids
        ranked = top.json["items"]
        assert [
            (item["id"], item["average_rating"], item["rated_location_count"])
            for item in ranked
        ] == expected_authors
        if author_name is not None:
            assert ranked[0]["first_name"] == author_name
        for ranking, generation in zip(Ranking, current()):
            assert ranking_redis.ttl(generation_key(ranking)) == -1
            assert (
                0
                < ranking_redis.ttl(cache_key(ranking, generation))
                <= RANKING_TTL_SECONDS
            )
        location_payload, author_payload = cached_values()
        assert json.loads(location_payload) == expected_ids
        assert json.loads(author_payload) == ranked

        before = current()
        assert fisher.get("/api/v1/locations/popular").json == popular.json
        assert fisher.get("/api/v1/authors/top").json == top.json
        assert current() == before
        assert cached_values() == (location_payload, author_payload)

    def committed_write(write, delta, expected_status=200):
        before = current()
        previous_values = cached_values()
        assert all(value is not None for value in previous_values)
        observed = []

        def before_commit(_session):
            observed.append(current())
            assert observed[-1] == before

        event.listen(sessions, "before_commit", before_commit)
        try:
            response = write()
        finally:
            event.remove(sessions, "before_commit", before_commit)

        assert response.status_code == expected_status, response.json
        assert observed == [before]
        after = tuple(value + step for value, step in zip(before, delta))
        assert current() == after
        for ranking, old, new, previous in zip(Ranking, before, after, previous_values):
            assert ranking_redis.get(cache_key(ranking, old)) == previous
            if old != new:
                assert ranking_redis.get(cache_key(ranking, new)) is None
        return response

    def rejected_write(write, status):
        before = current()
        previous = cached_values()
        response = write()
        assert response.status_code == status, response.json
        assert current() == before
        assert cached_values() == previous

    def create_location(name):
        return author.post(
            "/api/v1/locations",
            headers=access_headers(author),
            data={
                "data": json.dumps(dict(values, name=name)),
                "image": (BytesIO(png()), "lake.png", "image/png"),
            },
        )

    def edit(client, location_id, name):
        return client.patch(
            f"/api/v1/locations/{location_id}",
            headers=access_headers(client),
            json={"name": name},
        )

    def rate(client, location_id, score):
        return client.put(
            f"/api/v1/locations/{location_id}/rating",
            headers=access_headers(client),
            json={"score": score},
        )

    def favorite(location_id, enabled):
        return fisher.open(
            f"/api/v1/locations/{location_id}/favorite",
            method="PUT" if enabled else "DELETE",
            headers=access_headers(fisher),
        )

    def erase(location_id):
        return author.delete(
            f"/api/v1/locations/{location_id}", headers=access_headers(author)
        )

    assert current() == (0, 0)
    assert_rankings([], [])
    first = committed_write(lambda: create_location("First lake"), (1, 1), 201).json[
        "location"
    ]["id"]
    assert_rankings([first], [])
    second = committed_write(lambda: create_location("Second lake"), (1, 1), 201).json[
        "location"
    ]["id"]
    assert_rankings([first, second], [])

    edited = committed_write(lambda: edit(author, first, "Renamed lake"), (1, 1))
    assert edited.json["location"]["name"] == "Renamed lake"
    assert_rankings([first, second], [])
    committed_write(lambda: edit(author, first, "Renamed lake"), (0, 0))
    assert_rankings([first, second], [])

    rejected_write(lambda: rate(author, first, 5), 403)
    rejected_write(lambda: edit(fisher, first, "Forbidden edit"), 403)
    rejected_write(
        lambda: fisher.put(f"/api/v1/locations/{first}/rating", json={"score": 5}), 403
    )
    assert (
        fisher.get(f"/api/v1/locations/{first}").json["location"]["name"]
        == "Renamed lake"
    )

    committed_write(lambda: rate(fisher, second, 4), (1, 1))
    assert_rankings([second, first], [(author_id, 4.0, 1)])
    committed_write(lambda: rate(fisher, first, 4), (1, 1))
    assert_rankings([first, second], [(author_id, 4.0, 2)])
    committed_write(lambda: rate(fisher, first, 4), (0, 0))
    assert_rankings([first, second], [(author_id, 4.0, 2)])

    committed_write(lambda: favorite(second, True), (1, 0))
    assert_rankings([second, first], [(author_id, 4.0, 2)])
    committed_write(lambda: favorite(second, True), (0, 0))
    assert_rankings([second, first], [(author_id, 4.0, 2)])
    committed_write(lambda: favorite(second, False), (1, 0))
    assert_rankings([first, second], [(author_id, 4.0, 2)])
    committed_write(lambda: favorite(second, False), (0, 0))
    assert_rankings([first, second], [(author_id, 4.0, 2)])

    before_failure = current()
    failure_observed = []

    def fail_commit(session):
        session.flush()
        failure_observed.append(current())
        raise Unavailable("Injected commit failure.")

    event.listen(sessions, "before_commit", fail_commit)
    try:
        rejected_write(lambda: rate(fisher, second, 1), 503)
    finally:
        event.remove(sessions, "before_commit", fail_commit)
    assert failure_observed == [before_failure]
    with database.sessions() as session:
        assert session.get(Rating, (int(second), fisher_id)).value == 4
    assert_rankings([first, second], [(author_id, 4.0, 2)])

    committed_write(lambda: rate(fisher, second, 5), (1, 1))
    assert_rankings([second, first], [(author_id, 4.5, 2)])

    api_redis = app.extensions["redis"]
    real_get = api_redis.get
    failed_keys = []
    rank_keys = {
        cache_key(ranking, generation)
        for ranking, generation in zip(Ranking, current())
    }
    before_fallback = current()
    cached_before_fallback = cached_values()

    def fail_ranking_reads(key):
        if key in rank_keys:
            failed_keys.append(key)
            raise RedisConnectionError("Injected ranking cache read failure.")
        return real_get(key)

    with monkeypatch.context() as patch:
        patch.setattr(api_redis, "get", fail_ranking_reads)
        popular = fisher.get("/api/v1/locations/popular")
        ranked = fisher.get("/api/v1/authors/top")
        assert popular.status_code == ranked.status_code == 200
        assert [item["id"] for item in popular.json["items"]] == [second, first]
        assert [
            (item["id"], item["average_rating"], item["rated_location_count"])
            for item in ranked.json["items"]
        ] == [(author_id, 4.5, 2)]
    assert set(failed_keys) == rank_keys
    assert current() == before_fallback
    assert cached_values() == cached_before_fallback

    committed_write(
        lambda: author.patch(
            "/api/v1/me", headers=access_headers(author), json={"first_name": "Renamed"}
        ),
        (1, 1),
    )
    with database.sessions() as session:
        assert session.get(User, int(author_id)).first_name == "Renamed"
    assert_rankings([second, first], [(author_id, 4.5, 2)], author_name="Renamed")

    committed_write(lambda: erase(second), (1, 1), 204)
    assert_rankings([first], [(author_id, 4.0, 1)], author_name="Renamed")
    committed_write(lambda: erase(first), (1, 1), 204)
    assert_rankings([], [])


def test_orphan_location_catch_lifecycle_through_location_api(
    ranking_redis,
    session_app,
    catch_deletion_data,
):
    app, author, database, _ = session_app
    data = catch_deletion_data

    with database.sessions.begin() as session:
        session.execute(delete(User).where(User.id == data.author_id))

    orphan = f"/api/v1/locations/{data.own_location_id}"
    retained = f"/api/v1/locations/{data.retained_location_id}"
    change_user(app, database, role="author")
    assert login(author).status_code == 200

    generations = RedisRankingGenerations(ranking_redis)

    def current():
        return tuple(generations.current(ranking) for ranking in Ranking)

    def assert_ranking(client, ids):
        response = client.get("/api/v1/locations/popular")
        assert response.status_code == 200, response.json
        assert {item["id"] for item in response.json["items"]} == ids
        assert client.get("/api/v1/authors/top").status_code == 200

    assert_ranking(author, {str(data.own_location_id), str(data.retained_location_id)})
    before = current()

    read = author.get(orphan)
    assert read.status_code == 200
    assert read.json["location"]["author_id"] is None
    assert read.json["location"]["can_edit"] is False
    assert read.json["location"]["can_delete"] is False
    assert (
        author.patch(
            orphan, headers=access_headers(author), json={"name": "Forbidden"}
        ).status_code
        == 403
    )
    assert author.delete(orphan, headers=access_headers(author)).status_code == 403
    assert current() == before

    with database.sessions() as session:
        assert session.get(User, data.author_id) is None
        assert session.get(Catch, data.own_on_own).user_id is None
        assert session.get(Catch, data.own_on_retained).user_id is None
        assert session.get(Catch, data.other_on_own).user_id == data.other_user_id
        assert session.get(Catch, data.other_on_retained).user_id == data.other_user_id
        for catch_id in data.catch_ids:
            assert session.get(CatchImage, catch_id).content == TEST_IMAGE

    change_user(app, database, role="admin")
    admin = app.test_client()
    assert login(admin).status_code == 200
    detail = admin.get(orphan).json["location"]
    assert detail["can_delete"] is True
    assert detail["can_edit"] is False
    assert (
        admin.patch(
            orphan, headers=access_headers(admin), json={"name": "Forbidden"}
        ).status_code
        == 403
    )
    assert admin.delete(retained, headers=access_headers(admin)).status_code == 403
    assert current() == before

    assert admin.delete(orphan, headers=access_headers(admin)).status_code == 204
    assert current() == tuple(value + 1 for value in before)
    assert admin.get(orphan).status_code == 404
    assert admin.get(retained).status_code == 200
    assert_ranking(admin, {str(data.retained_location_id)})

    with database.sessions() as session:
        assert session.get(Location, data.own_location_id) is None
        assert (
            session.get(Location, data.retained_location_id).author_id
            == data.other_user_id
        )
        remaining = {data.own_on_retained, data.other_on_retained}
        assert set(session.scalars(select(Catch.id))) == remaining
        assert set(session.scalars(select(CatchImage.owner_id))) == remaining
        assert session.get(Catch, data.own_on_retained).user_id is None
        assert session.get(Catch, data.other_on_retained).user_id == data.other_user_id
        for catch_id in remaining:
            assert session.get(CatchImage, catch_id).content == TEST_IMAGE
