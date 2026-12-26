"""Composed profile-image HTTP, Pillow, MySQL, Redis and transaction checks."""

from io import BytesIO
import os
from unittest.mock import MagicMock

from PIL import Image
from PIL.PngImagePlugin import PngInfo
import pytest
from sqlalchemy import event, func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from backend.bootstrap.app import create_app
from backend.bootstrap.config import AuthSettings, RedisSettings, Settings
from backend.infra.media.images import process_image_as
from backend.infra.persistence.profile_images import SqlAlchemyProfileImageUnitOfWork
from backend.infra.persistence.models import UserImage
from backend.infra.redis.ranking_generations import generation_key
from backend.services.authentication import CurrentUser, Unauthenticated
from backend.services.errors import NotFound
from backend.services.profile_images import MAX_IMAGE_BYTES
from backend.services.ranking_cache import Ranking
from test_auth_sessions_mysql import (  # noqa: F401
    ORIGIN,
    SECRET,
    access_headers,
    change_user,
    login,
    session_app,
)
from test_registration_mysql import payload


@pytest.fixture
def image_app(session_app):
    try:
        yield session_app
    finally:
        session_app[3].delete(*(generation_key(ranking) for ranking in Ranking))


def picture(format="PNG", color="blue", size=(16, 12)):
    stream = BytesIO()
    options = {}
    if format == "PNG":
        metadata = PngInfo()
        metadata.add_text("private-note", "must not be stored or returned")
        options["pnginfo"] = metadata
    Image.new("RGB", size, color).save(stream, format=format, **options)
    return stream.getvalue()


def upload(client, content=None, **extra):
    return client.put(
        "/api/v1/me/image",
        headers=access_headers(client),
        data={
            "image": (
                BytesIO(picture() if content is None else content),
                "untrusted.png",
                "image/png",
            ),
            **extra,
        },
    )


def image_path(app):
    return f"/api/v1/users/{app.config['TEST_USER_ID']}/image"


@pytest.mark.parametrize(
    "format,mime",
    [("PNG", "image/png"), ("JPEG", "image/jpeg"), ("WEBP", "image/webp")],
)
def test_composed_upload_decodes_real_format_and_persists_binary_metadata(
    image_app, format, mime
):
    app, client, database, redis = image_app
    path = image_path(app)
    assert client.get(path).status_code == 401
    assert login(client).status_code == 200
    missing = client.get(path)
    assert missing.status_code == 404
    assert missing.headers["Cache-Control"] == "private, no-store"
    response = upload(client, picture(format))
    assert response.status_code == 200 and response.json == {"image_url": path}
    read = client.get(path)
    assert read.status_code == 200 and read.content_type == mime
    assert read.headers["Cache-Control"] == "private, no-store"
    assert read.headers["X-Content-Type-Options"] == "nosniff"
    with Image.open(BytesIO(read.data)) as decoded:
        assert decoded.size == (16, 12)
        assert "private-note" not in decoded.info
    with database.sessions() as session:
        row = session.get(UserImage, int(app.config["TEST_USER_ID"]))
        assert row.content == read.data and row.mime_type == mime
        assert (row.width, row.height, row.size_bytes) == (16, 12, len(read.data))
        assert session.scalar(select(func.count()).select_from(UserImage)) == 1
    assert not any(redis.exists(generation_key(ranking)) for ranking in Ranking)
    assert (
        database.engine.pool.checkedout()
        == app.extensions["database"].engine.pool.checkedout()
        == 0
    )


def test_replacement_survives_new_application_and_delete_is_idempotent(image_app):
    app, client, database, _ = image_app
    login(client)
    assert upload(client).status_code == 200
    original = client.get(image_path(app)).data
    assert upload(client, picture(color="red")).status_code == 200
    replacement = client.get(image_path(app)).data
    assert replacement != original
    with database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(UserImage)) == 1
    fresh = create_app(
        Settings(
            database.engine.url,
            RedisSettings(os.environ["TEST_REDIS_URL"]),
            allowed_origins=(ORIGIN,),
            auth=AuthSettings(SECRET),
        )
    )
    try:
        fresh_client = fresh.test_client()
        assert login(fresh_client).status_code == 200
        assert fresh_client.get(image_path(app)).data == replacement
        for _ in range(2):
            removed = fresh_client.delete(
                "/api/v1/me/image", headers=access_headers(fresh_client)
            )
            assert removed.status_code == 200 and removed.json == {"image_url": None}
        assert client.get(image_path(app)).status_code == 404
    finally:
        fresh.extensions["ws_listener"].stop()
        fresh.extensions["redis"].close()
        fresh.extensions["database"].engine.dispose()
    with database.sessions() as session:
        assert session.get(UserImage, int(app.config["TEST_USER_ID"])) is None


@pytest.mark.parametrize(
    "invalid,status",
    [
        ("corrupt", 422),
        ("gif", 422),
        ("dimensions", 422),
        ("empty", 422),
        ("size", 413),
    ],
)
def test_invalid_replacement_preserves_existing_blob(image_app, invalid, status):
    app, client, _, _ = image_app
    login(client)
    assert upload(client).status_code == 200
    before = client.get(image_path(app)).data
    content = {
        "corrupt": lambda: b"not an image",
        "gif": lambda: picture("GIF"),
        "dimensions": lambda: picture(size=(4097, 1)),
        "empty": lambda: b"",
        "size": lambda: b"x" * (MAX_IMAGE_BYTES + 1),
    }[invalid]()
    rejected = upload(client, content)
    assert rejected.status_code == status
    assert rejected.headers["Cache-Control"] == "private, no-store"
    assert client.get(image_path(app)).data == before


def test_image_owner_privacy_and_current_author_role_are_enforced(image_app):
    app, owner, database, _ = image_app
    login(owner)
    assert upload(owner).status_code == 200
    original = owner.get(image_path(app)).data
    other = app.test_client()
    registered = other.post(
        "/api/v1/auth/register",
        headers={"Origin": ORIGIN},
        json=payload(email="other@example.test"),
    )
    assert registered.status_code == 201
    assert login(other, email="other@example.test").status_code == 200
    assert other.get(image_path(app)).status_code == 403
    assert upload(other, user_id=app.config["TEST_USER_ID"]).status_code == 422
    assert other.put(image_path(app), headers=access_headers(other)).status_code == 405
    assert owner.get(image_path(app)).data == original
    assert upload(other, picture(color="green")).status_code == 200
    other_path = f"/api/v1/users/{registered.json['id']}/image"
    assert other.get(other_path).data != original
    assert owner.get(other_path).status_code == 403
    change_user(app, database, role="author")
    assert other.get(image_path(app)).data == original
    change_user(app, database, role="fisher")
    assert other.get(image_path(app)).status_code == 403
    change_user(app, database, role="admin")
    assert login(owner).status_code == 200
    assert owner.get(other_path).status_code == 200
    assert upload(owner).status_code == 403
    assert (
        owner.delete("/api/v1/me/image", headers=access_headers(owner)).status_code
        == 403
    )


@pytest.mark.parametrize("method", ["replace", "delete"])
def test_failed_commit_rolls_back_blob_changes_and_does_not_invalidate(
    image_app, method
):
    app, client, database, redis = image_app
    change_user(app, database, role="author")
    login(client)
    assert upload(client).status_code == 200
    before = client.get(image_path(app)).data
    keys = [generation_key(ranking) for ranking in Ranking]
    generations = redis.mget(keys)
    flushed = []

    def fail(session):
        session.flush()
        flushed.append(True)
        raise OperationalError("commit", {}, Exception("private storage failure"))

    event.listen(Session, "before_commit", fail)
    try:
        response = (
            upload(client, picture(color="red"))
            if method == "replace"
            else client.delete(
                "/api/v1/me/image",
                headers=access_headers(client),
            )
        )
    finally:
        event.remove(Session, "before_commit", fail)
    assert (
        response.status_code == 503 and "private storage failure" not in response.text
    )
    assert flushed == [True]
    assert client.get(image_path(app)).data == before
    assert redis.mget(keys) == generations
    assert (
        database.engine.pool.checkedout()
        == app.extensions["database"].engine.pool.checkedout()
        == 0
    )


def test_author_changes_invalidate_rankings_only_after_commit(image_app):
    app, client, database, redis = image_app
    change_user(app, database, role="author")
    login(client)
    keys = [generation_key(ranking) for ranking in Ranking]
    before = [int(value or 0) for value in redis.mget(keys)]

    def not_yet_invalidated(_session):
        assert [int(value or 0) for value in redis.mget(keys)] == before

    event.listen(Session, "before_commit", not_yet_invalidated)
    try:
        assert upload(client).status_code == 200
    finally:
        event.remove(Session, "before_commit", not_yet_invalidated)
    assert [int(value) for value in redis.mget(keys)] == [value + 1 for value in before]
    assert (
        client.delete("/api/v1/me/image", headers=access_headers(client)).status_code
        == 200
    )
    assert [int(value) for value in redis.mget(keys)] == [value + 2 for value in before]
    assert (
        client.delete("/api/v1/me/image", headers=access_headers(client)).status_code
        == 200
    )
    assert [int(value) for value in redis.mget(keys)] == [value + 2 for value in before]


def test_deleted_owner_cascades_blob_and_old_session_cannot_read_it(image_app):
    app, client, database, _ = image_app
    login(client)
    assert upload(client).status_code == 200
    change_user(app, database, delete=True)
    with database.sessions() as session:
        assert session.get(UserImage, int(app.config["TEST_USER_ID"])) is None
    assert client.get(image_path(app)).status_code == 401
    assert upload(client).status_code == 401


@pytest.mark.parametrize(
    "changes", [{"auth_version": 2}, {"role": "author"}, {"delete": True}]
)
def test_identity_changed_during_decoding_cannot_write_an_image(
    image_app, monkeypatch, changes
):
    app, client, database, _ = image_app
    login(client)

    def prepare_then_revoke(content, image_factory):
        image = process_image_as(content, image_factory)
        change_user(app, database, **changes)
        return image

    monkeypatch.setattr(
        "backend.bootstrap.identity.process_image_as", prepare_then_revoke
    )
    assert upload(client).status_code == 401
    with database.sessions() as session:
        assert session.get(UserImage, int(app.config["TEST_USER_ID"])) is None


def test_real_csrf_origin_and_role_guards_prevent_image_changes(session_app):
    app, client, database, _ = session_app
    login(client)
    assert (
        client.delete(
            "/api/v1/me/image", headers={"Origin": "http://localhost:5173"}
        ).status_code
        == 403
    )
    assert (
        client.delete(
            "/api/v1/me/image",
            headers={**access_headers(client), "Origin": "https://other.example"},
        ).status_code
        == 403
    )
    change_user(app, database, role="admin")
    login(client)
    assert (
        client.delete("/api/v1/me/image", headers=access_headers(client)).status_code
        == 403
    )


def test_sql_identity_checks_share_image_session_and_recheck_version(session_app):
    app, _, database, _ = session_app
    factory = MagicMock()
    actor = CurrentUser(app.config["TEST_USER_ID"], "fisher", "sid", 1)
    with SqlAlchemyProfileImageUnitOfWork(database.sessions, factory) as uow:
        assert uow.users.read(actor, lock=True).id == actor.id
        assert uow.users.role_of(actor.id) == "fisher"
        assert uow.images is factory.return_value
        factory.assert_called_once_with(uow.session)
        with pytest.raises(NotFound):
            uow.users.role_of("18446744073709551615")
    change_user(app, database, auth_version=2)
    with SqlAlchemyProfileImageUnitOfWork(database.sessions, factory) as uow:
        with pytest.raises(Unauthenticated):
            uow.users.read(actor, lock=True)
