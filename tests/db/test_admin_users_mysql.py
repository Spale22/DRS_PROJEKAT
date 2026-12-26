"""Admin account deletion over real migrated MySQL, Redis, HTTP and FK rules."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from threading import Barrier, Event

from PIL import Image
import pytest
from sqlalchemy import event, func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from wsproto.events import CloseConnection

from backend.infra.persistence.admin_users import SqlAlchemyAdminUserUnitOfWork
from backend.infra.persistence.image_storage import ImageStorage
from backend.infra.media.images import process_image
from backend.infra.persistence.models import (
    Catch,
    CatchImage,
    Comment,
    CommentImage,
    Favorite,
    FishSpecies,
    Follow,
    Location,
    LocationImage,
    LocationTag,
    LocationTargetSpecies,
    Rating,
    RoleRequest,
    Tag,
    User,
    UserImage,
)
from backend.infra.redis.keys import redis_key
from backend.infra.redis.ranking_generations import generation_key
from backend.infra.redis.ranking_generations import RedisRankingGenerations
from backend.services.admin_users import AdminUserService
from backend.services.authentication import CurrentUser, Unauthenticated
from backend.services.errors import NotFound
from backend.services.ranking_cache import Ranking
from backend.services.cache import CacheUnavailable
from test_admin_author_requests_mysql import admin_client
from test_auth_sessions_mysql import (  # noqa: F401
    ORIGIN,
    PASSWORD,
    access_headers,
    login,
    real_websocket,
    refresh_headers,
    session_app,
    token_data,
)
from test_registration_mysql import payload
from test_users import profile


PATH = "/api/v1/admin/users"


@pytest.fixture
def admin_app(session_app):
    app, client, database, redis = session_app
    assert login(client).status_code == 200
    admin, admin_id = admin_client(app, database)
    try:
        yield app, client, admin, admin_id, database, redis
    finally:
        redis.delete(*(generation_key(ranking) for ranking in Ranking))


def remove(admin, user_id, mode="account_only", **options):
    return admin.delete(
        f"{PATH}/{user_id}?mode={mode}", headers=access_headers(admin), **options
    )


@dataclass(frozen=True)
class Resources:
    owner: int
    other: int
    own_location: int
    retained_location: int
    catches: tuple[int, ...]
    comments: tuple[int, ...]
    species: int
    tag: int
    observer: int


@pytest.fixture
def resources(admin_app):
    app, _, _, admin_id, database, _ = admin_app
    owner = int(app.config["TEST_USER_ID"])
    encoded = BytesIO()
    Image.new("RGB", (2, 2), "blue").save(encoded, format="PNG")
    image = process_image(encoded.getvalue())
    with database.sessions.begin() as session:
        session.get(User, owner).role = "author"
        other = User(**profile(email="other@example.test", role="author"))
        observer = User(**profile(email="observer@example.test", role="fisher"))
        species, tag = (
            FishSpecies(name="Delete test fish"),
            Tag(code="delete-test", name="Delete test tag"),
        )
        session.add_all([other, observer, species, tag])
        session.flush()

        def location(author_id, name):
            row = Location(
                author_id=author_id,
                name=name,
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
            session.add(row)
            session.flush()
            ImageStorage(session).store(LocationImage, row.id, image)
            session.add_all(
                [
                    LocationTargetSpecies(location_id=row.id, species_id=species.id),
                    LocationTag(location_id=row.id, tag_id=tag.id),
                ]
            )
            return row.id

        own_location = location(owner, "Deleted author's location")
        retained_location = location(other.id, "Retained author's location")
        catches, comments = [], []
        for user_id, location_id in (
            (owner, own_location),
            (owner, retained_location),
            (other.id, own_location),
            (other.id, retained_location),
        ):
            catch = Catch(
                user_id=user_id,
                location_id=location_id,
                species_id=species.id,
                weight_kg=Decimal("1.25"),
                length_cm=Decimal("35.5"),
                caught_on=date(2026, 1, 1),
            )
            comment = Comment(
                user_id=user_id, location_id=location_id, title="Title", body="Body"
            )
            session.add_all([catch, comment])
            session.flush()
            catches.append(catch.id)
            comments.append(comment.id)
            ImageStorage(session).store(CatchImage, catch.id, image)
            ImageStorage(session).store(CommentImage, comment.id, image)
        for model in (Favorite, Follow):
            session.add_all(
                [
                    model(user_id=owner, location_id=retained_location),
                    model(user_id=other.id, location_id=own_location),
                    model(user_id=other.id, location_id=retained_location),
                ]
            )
        session.add_all(
            [
                Rating(user_id=owner, location_id=retained_location, value=4),
                Rating(user_id=other.id, location_id=own_location, value=5),
                Rating(user_id=observer.id, location_id=retained_location, value=3),
            ]
        )
        ImageStorage(session).store(UserImage, owner, image)
        session.add(
            RoleRequest(
                user_id=owner,
                status="approved",
                decided_by=int(admin_id),
                decided_at=datetime(2026, 1, 1),
            )
        )
        session.add(
            RoleRequest(
                user_id=other.id,
                status="rejected",
                rejection_reason="History",
                decided_by=int(admin_id),
                decided_at=datetime(2026, 1, 1),
            )
        )
        return Resources(
            owner,
            other.id,
            own_location,
            retained_location,
            tuple(catches),
            tuple(comments),
            species.id,
            tag.id,
            observer.id,
        )


@pytest.mark.parametrize("mode", ["account_only", "with_resources"])
def test_both_modes_apply_real_fk_image_and_personal_resource_rules(
    admin_app, resources, mode
):
    app, client, admin, admin_id, database, redis = admin_app
    r = resources
    profile_path = f"/api/v1/authors/{r.owner}"
    assert admin.get(profile_path).status_code == 200
    before = [
        int(value or 0)
        for value in redis.mget([generation_key(item) for item in Ranking])
    ]
    response = remove(admin, r.owner, mode)
    assert response.status_code == 200 and response.json == {
        "id": str(r.owner),
        "mode": mode,
    }
    assert admin.get(profile_path).status_code == 404
    assert response.headers["Cache-Control"] == "no-store"
    with database.sessions() as session:
        assert (
            session.get(User, r.owner) is None
            and session.get(UserImage, r.owner) is None
        )
        assert session.get(User, r.other) is not None
        assert (
            session.get(FishSpecies, r.species) is not None
            and session.get(Tag, r.tag) is not None
        )
        assert session.get(Location, r.retained_location).author_id == r.other
        assert (
            session.scalars(
                select(RoleRequest).where(RoleRequest.user_id == r.owner)
            ).all()
            == []
        )
        history = session.scalar(
            select(RoleRequest).where(RoleRequest.user_id == r.other)
        )
        assert history.rejection_reason == "History" and history.decided_by == int(
            admin_id
        )
        for model in (Rating, Favorite, Follow):
            assert (
                session.scalar(
                    select(func.count())
                    .select_from(model)
                    .where(model.user_id == r.owner)
                )
                == 0
            )
        if mode == "account_only":
            assert session.get(Location, r.own_location).author_id is None
            assert session.get(LocationImage, r.own_location).content
            for model, image_model, ids in (
                (Catch, CatchImage, r.catches),
                (Comment, CommentImage, r.comments),
            ):
                for index, item_id in enumerate(ids):
                    row = session.get(model, item_id)
                    assert row.user_id == (None if index < 2 else r.other)
                    assert session.get(image_model, item_id).content
        else:
            assert session.get(Location, r.own_location) is None
            assert session.get(LocationImage, r.own_location) is None
            for model, image_model, ids in (
                (Catch, CatchImage, r.catches),
                (Comment, CommentImage, r.comments),
            ):
                for item_id in ids[:3]:
                    assert (
                        session.get(model, item_id) is None
                        and session.get(image_model, item_id) is None
                    )
                assert session.get(model, ids[3]).user_id == r.other
                assert session.get(image_model, ids[3]).content
            for model in (LocationTargetSpecies, LocationTag, Rating, Favorite, Follow):
                assert (
                    session.scalar(
                        select(func.count())
                        .select_from(model)
                        .where(model.location_id == r.own_location)
                    )
                    == 0
                )
        assert session.get(Favorite, (r.other, r.retained_location)) is not None
        assert session.get(Follow, (r.other, r.retained_location)) is not None
        assert session.get(Rating, (r.retained_location, r.observer)).value == 3
    assert client.get("/api/v1/me").status_code == 401
    assert [
        int(value) for value in redis.mget([generation_key(item) for item in Ranking])
    ] == [value + 1 for value in before]
    assert (
        database.engine.pool.checkedout()
        == app.extensions["database"].engine.pool.checkedout()
        == 0
    )
    assert remove(admin, r.owner, mode).status_code == 404


def test_fisher_with_resources_does_not_delete_someone_elses_location(
    admin_app, resources
):
    app, _, admin, _, database, _ = admin_app
    r = resources
    with database.sessions.begin() as session:
        session.get(User, r.owner).role = "fisher"
        session.get(Location, r.own_location).author_id = r.other
    assert remove(admin, r.owner, "with_resources").status_code == 200
    with database.sessions() as session:
        assert session.get(Location, r.own_location).author_id == r.other
        assert session.get(Location, r.retained_location).author_id == r.other
        for ids, model, image_model in (
            (r.catches, Catch, CatchImage),
            (r.comments, Comment, CommentImage),
        ):
            for item_id in ids[:2]:
                assert (
                    session.get(model, item_id) is None
                    and session.get(image_model, item_id) is None
                )
            for item_id in ids[2:]:
                assert session.get(model, item_id).user_id == r.other
                assert session.get(image_model, item_id).content


def test_list_filters_paginates_and_exposes_only_administrative_fields(admin_app):
    app, _, admin, _, database, _ = admin_app
    with database.sessions.begin() as session:
        session.add(User(**profile(email="third@example.test", role="author")))
    result = admin.get(PATH + "?page_size=1")
    assert result.status_code == 200 and result.headers["Cache-Control"] == "no-store"
    assert result.json["total"] == 3 and result.json["page_size"] == 1
    first = result.json["items"][0]
    assert set(first) == {
        "id",
        "first_name",
        "last_name",
        "email",
        "role",
        "created_at",
    }
    assert isinstance(first["id"], str) and first["created_at"].endswith("Z")
    second = admin.get(PATH + "?page_size=1&page=2").json["items"][0]
    assert second["id"] != first["id"]
    assert admin.get(PATH + "?role=author").json["items"] == [first]
    assert (
        admin.get(PATH + "?role=fisher").json["items"][0]["id"]
        == app.config["TEST_USER_ID"]
    )
    assert admin.get(PATH + "?page=10").json["items"] == []


@pytest.mark.parametrize("mode", ["account_only", "with_resources"])
def test_commit_failure_restores_every_resource_and_ranking(admin_app, resources, mode):
    _, _, admin, _, database, redis = admin_app
    keys = [generation_key(item) for item in Ranking]
    before = redis.mget(keys)
    flushed = []

    def fail(session):
        session.flush()
        flushed.append(True)
        raise OperationalError("commit", {}, Exception("private database detail"))

    event.listen(Session, "before_commit", fail)
    try:
        response = remove(admin, resources.owner, mode)
    finally:
        event.remove(Session, "before_commit", fail)
    assert (
        response.status_code == 503 and "private database detail" not in response.text
    )
    assert flushed == [True] and redis.mget(keys) == before
    with database.sessions() as session:
        assert session.get(User, resources.owner).role == "author"
        assert session.get(UserImage, resources.owner).content
        assert (
            session.get(Location, resources.own_location).author_id == resources.owner
        )
        for model, image_model, ids in (
            (Catch, CatchImage, resources.catches),
            (Comment, CommentImage, resources.comments),
        ):
            for index, item_id in enumerate(ids):
                assert session.get(model, item_id).user_id == (
                    resources.owner if index < 2 else resources.other
                )
                assert session.get(image_model, item_id).content
        assert (
            session.scalar(
                select(RoleRequest).where(RoleRequest.user_id == resources.owner)
            )
            is not None
        )


def test_all_sessions_refresh_and_login_are_rejected_after_delete_even_if_sid_records_remain(
    admin_app,
):
    app, client, admin, _, _, redis = admin_app
    second = app.test_client()
    login(second)
    claims = [token_data(app, item)[0] for item in (client, second)]
    user_id = app.config["TEST_USER_ID"]
    assert remove(admin, user_id).status_code == 200
    for item, claim in zip((client, second), claims):
        assert redis.exists(redis_key("auth:session:" + claim["sid"]))
        assert item.get("/api/v1/me").status_code == 401
        assert (
            item.post("/api/v1/auth/refresh", headers=refresh_headers(item)).status_code
            == 401
        )
        assert (
            item.post("/api/v1/auth/logout", headers=refresh_headers(item)).status_code
            == 401
        )
        assert login(item).status_code == 401


def test_auth_role_csrf_origin_and_self_delete_guards(admin_app):
    app, client, admin, admin_id, database, _ = admin_app
    target = app.config["TEST_USER_ID"]
    path = f"{PATH}/{target}?mode=account_only"
    guest = app.test_client()
    assert guest.get(PATH).status_code == 401
    assert guest.delete(path, headers={"Origin": ORIGIN}).status_code == 401
    for role in ("fisher", "author"):
        with database.sessions.begin() as session:
            session.get(User, int(target)).role = role
        assert client.get(PATH).status_code == 403
        assert remove(client, admin_id).status_code == 403
    for headers in (
        {"Origin": ORIGIN},
        {**access_headers(admin), "Origin": "https://other.test"},
        {"X-CSRF-TOKEN": admin.get_cookie("csrf_access_token").value},
    ):
        assert admin.delete(path, headers=headers).status_code == 403
    assert remove(admin, admin_id).status_code == 403
    with database.sessions() as session:
        assert session.get(User, int(admin_id)).role == "admin"
        assert (
            session.scalar(
                select(func.count()).select_from(User).where(User.role == "admin")
            )
            == 1
        )


def test_missing_mode_malformed_query_body_and_missing_ids_never_delete(admin_app):
    app, _, admin, _, database, _ = admin_app
    target = app.config["TEST_USER_ID"]
    for query in (
        "",
        "mode=",
        "mode=all",
        "mode=account_only&mode=with_resources",
        "mode=account_only&user_id=2",
    ):
        assert (
            admin.delete(
                f"{PATH}/{target}?{query}", headers=access_headers(admin)
            ).status_code
            == 422
        )
    assert remove(admin, target, json={"mode": "with_resources"}).status_code == 422
    for query in (
        "page=0",
        "page=01",
        "page=true",
        "page_size=51",
        "page=1&page=2",
        "role=x",
        "role=admin&role=fisher",
        "email=x",
    ):
        assert admin.get(PATH + "?" + query).status_code == 422
    for missing in (
        "0",
        "01",
        "-1",
        "x",
        "18446744073709551615",
        "18446744073709551616",
    ):
        assert remove(admin, missing).status_code == 404
    with database.sessions() as session:
        assert session.get(User, int(target)) is not None


@pytest.mark.parametrize(
    "change", [{"auth_version": 2}, {"role": "fisher"}, {"delete": True}]
)
def test_write_transaction_rechecks_admin_identity_and_existing_orm_rows(
    admin_app, change
):
    app, _, _, admin_id, database, _ = admin_app
    actor = CurrentUser(admin_id, "admin", "sid", 1)
    with SqlAlchemyAdminUserUnitOfWork(database.sessions) as earlier:
        cached = earlier.session.get(User, int(admin_id))
        assert cached.role == "admin" and cached.auth_version == 1
        assert earlier.users.read(actor).role == "admin"
        with database.sessions.begin() as session:
            user = session.get(User, int(admin_id))
            if change.get("delete"):
                session.delete(user)
            else:
                for field, value in change.items():
                    setattr(user, field, value)
        with pytest.raises(Unauthenticated):
            earlier.accounts.lock_target(actor, app.config["TEST_USER_ID"])


def test_two_admins_cannot_concurrently_delete_each_other_and_remove_last_admin(
    admin_app,
):
    app, _, _, first_id, database, _ = admin_app
    _, second_id = admin_client(app, database, "second-admin@example.test")
    barrier = Barrier(2)
    service = AdminUserService(
        lambda: SqlAlchemyAdminUserUnitOfWork(database.sessions), lambda _change: True
    )

    def delete_other(actor_id, target_id):
        barrier.wait(timeout=10)
        try:
            service.delete(
                CurrentUser(actor_id, "admin", "sid", 1), target_id, "account_only"
            )
            return "deleted"
        except Unauthenticated:
            return "revoked"

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [
            pool.submit(delete_other, first_id, second_id),
            pool.submit(delete_other, second_id, first_id),
        ]
        assert sorted(future.result(timeout=20) for future in futures) == [
            "deleted",
            "revoked",
        ]
    with database.sessions() as session:
        assert (
            session.scalar(
                select(func.count()).select_from(User).where(User.role == "admin")
            )
            == 1
        )


def test_deleting_another_admin_preserves_request_history_with_null_decider(admin_app):
    app, _, first, first_id, database, _ = admin_app
    _, second_id = admin_client(app, database, "second-admin@example.test")
    with database.sessions.begin() as session:
        request = RoleRequest(
            user_id=int(app.config["TEST_USER_ID"]),
            status="rejected",
            rejection_reason="Preserved history",
            decided_by=int(second_id),
            decided_at=datetime(2026, 1, 1),
        )
        session.add(request)
        session.flush()
        request_id = request.id
    assert remove(first, second_id).status_code == 200
    with database.sessions() as session:
        assert session.get(User, int(first_id)).role == "admin"
        assert session.get(User, int(second_id)) is None
        request = session.get(RoleRequest, request_id)
        assert (
            request.rejection_reason == "Preserved history"
            and request.decided_by is None
        )


def test_waiting_delete_rechecks_admin_after_sql_row_lock_is_released(admin_app):
    app, _, _, admin_id, database, _ = admin_app
    actor = CurrentUser(admin_id, "admin", "sid", 1)
    attempted = Event()
    service = AdminUserService(
        lambda: SqlAlchemyAdminUserUnitOfWork(database.sessions), lambda _change: True
    )

    def notice(_connection, _cursor, statement, parameters, *_args):
        bound = parameters.values() if isinstance(parameters, dict) else parameters
        if (
            "FOR UPDATE" in statement
            and "users" in statement
            and int(admin_id) in bound
        ):
            attempted.set()

    held = database.sessions()
    pool = ThreadPoolExecutor(max_workers=1)
    try:
        account = held.scalar(
            select(User).where(User.id == int(admin_id)).with_for_update()
        )
        event.listen(database.engine, "before_cursor_execute", notice)
        future = pool.submit(
            service.delete, actor, app.config["TEST_USER_ID"], "with_resources"
        )
        assert attempted.wait(10), (
            "Deletion did not reach the locked administrator row."
        )
        assert not future.done()
        account.auth_version += 1
        held.commit()
        with pytest.raises(Unauthenticated):
            future.result(timeout=15)
    finally:
        held.rollback()
        held.close()
        event.remove(database.engine, "before_cursor_execute", notice)
        pool.shutdown(wait=True)
    with database.sessions() as session:
        assert session.get(User, int(app.config["TEST_USER_ID"])) is not None


def test_two_admins_deleting_same_user_have_one_committed_outcome(admin_app):
    app, _, _, first_id, database, _ = admin_app
    _, second_id = admin_client(app, database, "second-admin@example.test")
    barrier, invalidations = Barrier(2), []
    service = AdminUserService(
        lambda: SqlAlchemyAdminUserUnitOfWork(database.sessions),
        lambda change: invalidations.append(change) or True,
    )

    def attempt(actor_id):
        barrier.wait(timeout=10)
        try:
            service.delete(
                CurrentUser(actor_id, "admin", "sid", 1),
                app.config["TEST_USER_ID"],
                "with_resources",
            )
            return "deleted"
        except NotFound:
            return "missing"

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(attempt, first_id), pool.submit(attempt, second_id)]
        assert sorted(future.result(timeout=20) for future in futures) == [
            "deleted",
            "missing",
        ]
    assert len(invalidations) == 1


def test_post_commit_redis_failure_keeps_deletion_and_sql_session_revocation(
    admin_app, monkeypatch
):
    app, client, admin, _, database, _ = admin_app

    def fail(*_args):
        raise CacheUnavailable()

    monkeypatch.setattr(RedisRankingGenerations, "advance", fail)
    assert remove(admin, app.config["TEST_USER_ID"]).status_code == 200
    with database.sessions() as session:
        assert session.get(User, int(app.config["TEST_USER_ID"])) is None
    assert client.get("/api/v1/me").status_code == 401


def test_admin_delete_closes_the_deleted_users_real_websocket(admin_app, monkeypatch):
    app, client, admin, _, _, _ = admin_app
    _, token = token_data(app, client)
    with real_websocket(app, token, monkeypatch) as events:
        assert remove(admin, app.config["TEST_USER_ID"]).status_code == 200
        close = next(events)
        assert isinstance(close, CloseConnection) and close.code == 4401


def test_account_only_orphan_is_visible_not_editable_and_only_admin_can_delete_it(
    admin_app, resources
):
    app, _, admin, _, database, _ = admin_app
    reader = app.test_client()
    registered = reader.post(
        "/api/v1/auth/register",
        headers={"Origin": ORIGIN},
        json=payload(email="reader@example.test"),
    )
    assert registered.status_code == 201
    with database.sessions.begin() as session:
        session.get(User, int(registered.json["id"])).role = "author"
    assert login(reader, email="reader@example.test").status_code == 200
    assert remove(admin, resources.owner, "account_only").status_code == 200
    path = f"/api/v1/locations/{resources.own_location}"
    shown = reader.get(path)
    assert shown.status_code == 200
    assert shown.json["location"]["author_id"] is None
    assert shown.json["location"]["author_name"] == "Obrisani korisnik"
    assert shown.json["location"]["can_edit"] is False
    assert shown.json["location"]["can_delete"] is False
    assert admin.get(path).json["location"]["can_delete"] is True
    for actor in (reader, admin):
        assert (
            actor.patch(
                path, json={"name": "Forbidden"}, headers=access_headers(actor)
            ).status_code
            == 403
        )
    assert reader.delete(path, headers=access_headers(reader)).status_code == 403
    assert (
        admin.delete(
            f"/api/v1/locations/{resources.retained_location}",
            headers=access_headers(admin),
        ).status_code
        == 403
    )
    assert admin.delete(path, headers=access_headers(admin)).status_code == 204
    assert reader.get(path).status_code == 404
    with database.sessions() as session:
        assert session.get(Location, resources.retained_location) is not None
        assert session.get(Catch, resources.catches[1]).user_id is None
        assert session.get(Comment, resources.comments[1]).user_id is None
