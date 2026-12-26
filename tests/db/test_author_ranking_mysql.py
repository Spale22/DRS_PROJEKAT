from backend.bootstrap.config import RANKING_TTL_SECONDS
from backend.infra.persistence.author_profiles import SqlAlchemyAuthorProfiles
from backend.infra.persistence.author_ranking import SqlAlchemyAuthorRankings
from backend.infra.persistence.models import Location, Rating, User
from backend.infra.redis.keys import redis_key
from backend.infra.redis.ranking_generations import RedisRankingGenerations
from backend.services.author_ranking import AuthorRanking
from backend.services.ranking_cache import RankingCache, RankingChange
from test_auth_sessions_mysql import login, session_app  # noqa: F401
from test_users import profile


def add_user(session, name, role="author"):
    user = User(
        **profile(first_name=name, email=f"rank-{name}@example.test", role=role)
    )
    session.add(user)
    session.flush()
    return user.id


def add_location(session, author_id, raters, *scores):
    location = Location(
        author_id=author_id,
        name="Test location",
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
    session.add_all(
        [
            Rating(location_id=location.id, user_id=rater, value=score)
            for rater, score in zip(raters, scores)
        ]
    )


def test_ranking_weights_locations_equally_and_breaks_ties(user_database):
    with user_database.sessions.begin() as session:
        raters = [add_user(session, f"rater{i}", "fisher") for i in range(3)]
        one_location = add_user(session, "single")
        earlier = add_user(session, "earlier")
        later = add_user(session, "later")
        highest = add_user(session, "highest")
        unrated = add_user(session, "unrated")
        former_author = add_user(session, "former", "fisher")
        add_location(session, one_location, raters, 4)
        add_location(session, earlier, raters, 5)
        add_location(session, earlier, raters, 2, 3, 4)
        add_location(session, earlier, raters)
        add_location(session, later, raters, 5)
        add_location(session, later, raters, 3)
        add_location(session, highest, raters, 4, 5)
        add_location(session, unrated, raters)
        add_location(session, former_author, raters, 5)
        add_location(session, None, raters, 5)

    rows = SqlAlchemyAuthorRankings(user_database.sessions).top(20)
    assert [
        (row["id"], row["average_rating"], row["rated_location_count"]) for row in rows
    ] == [
        (str(highest), 4.5, 1),
        (str(earlier), 4.0, 2),
        (str(later), 4.0, 2),
        (str(one_location), 4.0, 1),
    ]
    profiles = SqlAlchemyAuthorProfiles(user_database.sessions)
    first = profiles.read(earlier, 1, 2)
    second = profiles.read(earlier, 2, 2)
    assert first.average_rating == second.average_rating == rows[1]["average_rating"]
    assert first.total == second.total == 3
    assert len(first.locations) == 2 and len(second.locations) == 1
    assert (
        int(first.locations[0].id)
        > int(first.locations[1].id)
        > int(second.locations[0].id)
    )
    assert profiles.read(unrated, 1, 20).average_rating is None
    assert profiles.read(former_author, 1, 20) is None


def test_top_route_caches_twenty_and_report_reads_the_same_order_fresh(session_app):
    app, client, database, redis = session_app
    assert client.get("/api/v1/authors/top").status_code == 401
    assert login(client).status_code == 200
    keys = redis_key("rank:*")
    assert not list(redis.scan_iter(match=keys)), (
        "Use an empty disposable ranking namespace."
    )

    with database.sessions.begin() as session:
        rater = int(app.config["TEST_USER_ID"])
        author_ids = [add_user(session, f"author{i}") for i in range(22)]
        for author_id in author_ids:
            add_location(session, author_id, [rater], 4)

    cache = RankingCache(
        app.extensions["cache"], RedisRankingGenerations(redis), RANKING_TTL_SECONDS
    )
    ranking = AuthorRanking(SqlAlchemyAuthorRankings(database.sessions).top, cache)
    try:
        response = client.get("/api/v1/authors/top")
        assert (
            response.status_code == 200
            and response.headers["Cache-Control"] == "no-store"
        )
        items = response.json["items"]
        assert response.json == {
            "items": items,
            "page": 1,
            "page_size": 20,
            "total": 20,
        }
        assert [item["id"] for item in items] == [
            str(author_id) for author_id in author_ids[:20]
        ]
        assert set(items[0]) == {
            "id",
            "first_name",
            "last_name",
            "average_rating",
            "rated_location_count",
        }
        assert 0 < redis.ttl(redis_key("rank:authors:0")) <= 300
        assert ranking.report_authors() == items[:5]
        outside = SqlAlchemyAuthorProfiles(database.sessions).read(
            author_ids[-1], 1, 20
        )
        assert outside.average_rating == 4 and outside.total == 1

        with database.sessions.begin() as session:
            session.get(User, author_ids[0]).first_name = "Novo ime"
        assert ranking.report_authors()[0]["first_name"] == "Novo ime"
        assert client.get("/api/v1/authors/top").json["items"] == items
        assert cache.invalidate_after_commit(RankingChange.AUTHOR_PROFILE)
        assert (
            client.get("/api/v1/authors/top").json["items"][0]["first_name"]
            == "Novo ime"
        )
    finally:
        cached_keys = list(redis.scan_iter(match=keys))
        if cached_keys:
            redis.delete(*cached_keys)
