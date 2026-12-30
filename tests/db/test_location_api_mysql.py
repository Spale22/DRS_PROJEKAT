"""Location and comment writes through the real authentication and data adapters."""

from io import BytesIO
import json
from unittest.mock import Mock

import pytest
from PIL import Image
from sqlalchemy import func, select

from backend.infra.persistence.locations import SqlAlchemyLocationsUnitOfWork
from backend.infra.persistence.models import (
    Comment,
    CommentImage,
    FishSpecies,
    Location,
    LocationImage,
    Rating,
    User,
)
from backend.infra.redis.jobs import rq_queue
from backend.infra.redis.keys import redis_key
from backend.services.errors import Unavailable
from backend.services.job_queue import QueueName, QueueUnavailable
from test_auth_sessions_mysql import (  # noqa: F401
    AUTH,
    ORIGIN,
    access_headers,
    change_user,
    login,
    session_app,
)
from test_registration_mysql import payload


def image(color):
    content = BytesIO()
    Image.new("RGB", (4, 4), color).save(content, format="PNG")
    return content.getvalue()


def upload(values, color="blue"):
    return {
        "data": json.dumps(values),
        "image": (BytesIO(image(color)), "photo.png", "image/png"),
    }


def corrupt_upload(values):
    return {
        "data": json.dumps(values),
        "image": (BytesIO(b"not an image"), "photo.png", "image/png"),
    }


@pytest.fixture
def location_api(session_app):
    app, owner, database, redis = session_app
    pattern = redis_key("rank:*")
    assert not list(redis.scan_iter(match=pattern)), (
        "Use an empty disposable ranking namespace."
    )
    change_user(app, database, role="author")
    assert login(owner).status_code == 200
    with database.sessions.begin() as session:
        species = FishSpecies(name="Test species")
        session.add(species)
        session.flush()
        species_id = species.id

    def register(email, role):
        client = app.test_client()
        response = client.post(
            AUTH + "register", headers={"Origin": ORIGIN}, json=payload(email=email)
        )
        assert response.status_code == 201
        if role == "author":
            with database.sessions.begin() as session:
                session.get(User, int(response.json["id"])).role = role
        assert login(client, email=email).status_code == 200
        return client

    other = register("other-author@example.test", "author")
    fisher = register("fisher@example.test", "fisher")
    values = {
        "name": "Test lake",
        "latitude": 44.8,
        "longitude": 20.4,
        "water_type": "Jezero",
        "target_species_ids": [species_id],
        "recommended_season": "spring",
        "recommended_time_of_day": "morning",
        "duration_minutes": 60,
        "difficulty": "beginner",
        "recommended_fisher_count": 1,
        "equipment_bait": "bait",
        "technique_steps": "cast",
        "tag_codes": [],
    }
    try:
        yield app, owner, other, fisher, database, redis, values
    finally:
        keys = list(redis.scan_iter(match=pattern))
        if keys:
            redis.delete(*keys)


def create_location(client, values):
    response = client.post(
        "/api/v1/locations", headers=access_headers(client), data=upload(values)
    )
    assert response.status_code == 201, response.json
    return "/api/v1/locations/" + response.json["location"]["id"]


def test_real_sessions_enforce_location_media_and_write_permissions(location_api):
    app, owner, other, fisher, database, _, values = location_api
    anonymous = app.test_client()
    assert anonymous.post("/api/v1/locations", data=upload(values)).status_code == 401
    assert owner.post("/api/v1/locations", data=upload(values)).status_code == 403
    assert (
        owner.post(
            "/api/v1/locations",
            headers=access_headers(owner),
            data=upload({**values, "name": ""}),
        ).status_code
        == 422
    )
    assert (
        owner.post(
            "/api/v1/locations",
            headers=access_headers(owner),
            data=corrupt_upload(values),
        ).status_code
        == 422
    )
    with database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(Location)) == 0
        assert session.scalar(select(func.count()).select_from(LocationImage)) == 0

    path = create_location(owner, values)
    original = owner.get(path + "/image").data
    assert anonymous.get(path + "/image").status_code == 401
    assert (
        other.patch(
            path, headers=access_headers(other), data=upload({}, "red")
        ).status_code
        == 403
    )
    assert (
        owner.patch(
            path,
            headers=access_headers(owner),
            data=corrupt_upload({"name": "Invalid edit"}),
        ).status_code
        == 422
    )
    assert other.delete(path, headers=access_headers(other)).status_code == 403
    assert (
        owner.put(
            path + "/rating", headers=access_headers(owner), json={"score": 5}
        ).status_code
        == 403
    )
    assert (
        fisher.put(
            path + "/rating", headers=access_headers(fisher), json={"score": 6}
        ).status_code
        == 422
    )
    assert (
        fisher.put(
            path + "/rating", headers=access_headers(fisher), json={"score": 4}
        ).status_code
        == 200
    )
    with database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(Rating)) == 1
        assert session.scalar(select(LocationImage.content)) == original

    changed = owner.patch(
        path, headers=access_headers(owner), data=upload({"name": "Updated lake"}, "red")
    )
    assert changed.status_code == 200, changed.json
    assert owner.get(path).json["location"]["name"] == "Updated lake"
    assert owner.get(path + "/image").data != original
    assert owner.delete(path, headers=access_headers(owner)).status_code == 204
    assert owner.get(path + "/image").status_code == 404
    with database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(Location)) == 0
        assert session.scalar(select(func.count()).select_from(LocationImage)) == 0
        assert session.scalar(select(func.count()).select_from(Rating)) == 0


def test_comment_queue_failure_preserves_one_committed_image_and_rollback_is_silent(
    location_api, monkeypatch, caplog
):
    app, owner, _, fisher, database, _, values = location_api
    path = create_location(owner, values)
    comments = path + "/comments"
    assert app.test_client().get("/api/v1/comments/1/image").status_code == 401
    assert (
        fisher.post(
            comments, data=upload({"title": "Title", "body": "Body"})
        ).status_code
        == 403
    )
    assert (
        fisher.post(
            comments,
            headers=access_headers(fisher),
            data=upload({"title": "", "body": "Body"}),
        ).status_code
        == 422
    )
    assert (
        fisher.post(
            comments,
            headers=access_headers(fisher),
            data=corrupt_upload({"title": "Title", "body": "Body"}),
        ).status_code
        == 422
    )
    with database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(Comment)) == 0
        assert session.scalar(select(func.count()).select_from(CommentImage)) == 0

    calls = []

    def fail_after_commit(*args):
        with database.sessions() as session:
            assert session.scalar(select(func.count()).select_from(Comment)) == 1
            assert session.scalar(select(func.count()).select_from(CommentImage)) == 1
        calls.append(args)
        raise QueueUnavailable()

    queue = app.extensions["job_queue"]
    monkeypatch.setattr(queue, "enqueue", fail_after_commit)
    response = fisher.post(
        comments,
        headers=access_headers(fisher),
        data=upload({"title": "Catch", "body": "Good fishing"}),
    )
    assert response.status_code == 201
    assert response.json["email_expected"] is True
    assert response.json["email_queued"] is False
    comment = response.json["comment"]
    assert calls == [(QueueName.EMAILS, "location_comment", int(comment["id"]))]
    assert "Email enqueue failed after commit" in caplog.text
    saved_image = fisher.get(comment["image_url"]).data
    assert saved_image
    assert app.test_client().get(comment["image_url"]).status_code == 401
    assert fisher.get(comments).json["items"][0]["id"] == comment["id"]

    enqueue = Mock()
    monkeypatch.setattr(queue, "enqueue", enqueue)

    def fail_commit(_self):
        raise Unavailable("Controlled failure before commit.")

    monkeypatch.setattr(SqlAlchemyLocationsUnitOfWork, "commit", fail_commit)
    failed = fisher.post(
        comments,
        headers=access_headers(fisher),
        data=upload({"title": "Rolled back", "body": "Body"}, "red"),
    )
    assert failed.status_code == 503
    enqueue.assert_not_called()
    with database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(Comment)) == 1
        assert session.scalar(select(func.count()).select_from(CommentImage)) == 1
        assert session.get(CommentImage, int(comment["id"])).content == saved_image


def test_comment_admission_uses_real_redis_queue(location_api):
    _, owner, _, fisher, _, redis, values = location_api
    path = create_location(owner, values)
    queue = rq_queue(QueueName.EMAILS, redis)
    before = set(queue.job_ids)
    response = fisher.post(
        path + "/comments",
        headers=access_headers(fisher),
        data=upload({"title": "Title", "body": "Body"}),
    )
    assert response.status_code == 201
    assert response.json["email_expected"] is True
    assert response.json["email_queued"] is True
    new_ids = set(queue.job_ids) - before
    assert len(new_ids) == 1
    job = queue.fetch_job(new_ids.pop())
    try:
        assert tuple(job.args) == (
            "location_comment",
            int(response.json["comment"]["id"]),
        )
    finally:
        job.delete(remove_from_queue=True)


def test_cached_popular_locations_keep_each_viewers_interaction_flags(location_api):
    _, owner, _, fisher, _, _, values = location_api
    path = create_location(owner, values)
    for interaction in ("favorite", "follow"):
        assert (
            fisher.put(path + "/" + interaction, headers=access_headers(fisher)).status_code
            == 200
        )
    assert (
        fisher.put(
            path + "/rating", headers=access_headers(fisher), json={"score": 4}
        ).status_code
        == 200
    )

    fisher_item = fisher.get("/api/v1/locations/popular").json["items"][0]
    owner_item = owner.get("/api/v1/locations/popular").json["items"][0]
    assert (
        fisher_item["is_favorite"],
        fisher_item["is_following"],
        fisher_item["my_rating"],
    ) == (True, True, 4)
    assert (
        owner_item["is_favorite"],
        owner_item["is_following"],
        owner_item["my_rating"],
    ) == (False, False, None)
