"""A's use cases and HTTP contract with isolated image ports, not a real decoder."""

from io import BytesIO
from unittest.mock import MagicMock

from flask import Flask
import pytest

from backend.api.errors import register_error_handlers
from backend.api.profile_images import profile_image_blueprint
from backend.services.authentication import CurrentUser, Unauthenticated
from backend.services.errors import Forbidden, NotFound, Unavailable, ValidationError
from backend.services.media import MAX_IMAGE_BYTES
from backend.services.profile_images import (
    ProfileImage,
    ProfileImageService,
)
from backend.services.ranking_cache import RankingChange


ACTOR = CurrentUser("42", "author", "session", 1)
IMAGE = ProfileImage(b"validated by B", "image/png", 128, 128)
ORIGIN = "http://localhost:5173"


def wired():
    uow = MagicMock()
    uow.__enter__.return_value = uow
    prepare, invalidate = MagicMock(return_value=IMAGE), MagicMock(return_value=True)
    return (
        ProfileImageService(lambda: uow, prepare, invalidate),
        uow,
        prepare,
        invalidate,
    )


@pytest.mark.parametrize("operation", ["read", "store", "delete"])
def test_unconfigured_dependency_is_explicitly_unavailable(operation):
    service = ProfileImageService()
    with pytest.raises(Unavailable):
        getattr(service, operation)(
            ACTOR, *({"read": ["42"], "store": [b"input"], "delete": []}[operation])
        )


def test_validation_precedes_transaction_and_author_invalidation_follows_commit():
    service, uow, prepare, invalidate = wired()
    order = MagicMock()
    order.attach_mock(prepare, "prepare")
    order.attach_mock(uow, "uow")
    order.attach_mock(invalidate, "invalidate")
    service.store(ACTOR, b"raw upload")
    calls = [call[0] for call in order.mock_calls]
    assert calls.index("prepare") < calls.index("uow.__enter__")
    assert calls.index("uow.commit") < calls.index("invalidate")
    uow.users.read.assert_called_once_with(ACTOR, lock=True)
    uow.images.store.assert_called_once_with("42", IMAGE)
    invalidate.assert_called_once_with(RankingChange.AUTHOR_PROFILE)


@pytest.mark.parametrize(
    "error",
    [ValidationError("bad image"), Unavailable("storage down"), Unauthenticated()],
)
def test_failed_validation_identity_or_commit_never_invalidates(error):
    service, uow, prepare, invalidate = wired()
    if isinstance(error, ValidationError):
        prepare.side_effect = error
    elif isinstance(error, Unauthenticated):
        uow.users.read.side_effect = error
    else:
        uow.commit.side_effect = error
    with pytest.raises(type(error)):
        service.store(ACTOR, b"raw")
    invalidate.assert_not_called()


@pytest.mark.parametrize("content", [b"", b"x" * (MAX_IMAGE_BYTES + 1)])
def test_invalid_upload_size_never_reaches_decoder_or_storage(content):
    service, uow, prepare, _ = wired()
    with pytest.raises(ValidationError):
        service.store(ACTOR, content)
    prepare.assert_not_called()
    uow.__enter__.assert_not_called()


@pytest.mark.parametrize(
    "mime,width,height,content",
    [
        ("image/svg+xml", 10, 10, b"x"),
        ("image/png", 4097, 10, b"x"),
        ("image/png", 10, 0, b"x"),
        ("image/png", True, 10, b"x"),
        ("image/png", 10, 10, b"x" * (MAX_IMAGE_BYTES + 1)),
    ],
)
def test_output_metadata_and_encoded_size_are_bounded(mime, width, height, content):
    with pytest.raises(ValidationError):
        ProfileImage(content, mime, width, height)


@pytest.mark.parametrize(
    "actor,target,role,allowed",
    [
        (ACTOR, "42", "author", True),
        (ACTOR, "43", "author", True),
        (ACTOR, "43", "fisher", False),
        (CurrentUser("42", "admin", "sid", 1), "43", "fisher", True),
        (CurrentUser("42", "fisher", "sid", 1), "43", "author", True),
    ],
)
def test_read_authorizes_owner_admin_or_active_author(actor, target, role, allowed):
    service, uow, _, _ = wired()
    uow.users.role_of.return_value = role
    uow.images.read.return_value = IMAGE
    if allowed:
        assert service.read(actor, target) is IMAGE
        uow.users.read.assert_called_once_with(actor)
    else:
        with pytest.raises(Forbidden):
            service.read(actor, target)
        uow.images.read.assert_not_called()


@pytest.mark.parametrize("user_id", ["0", "-1", "01", "abc", "18446744073709551616"])
def test_invalid_owner_ids_do_not_reach_storage(user_id):
    service, uow, _, _ = wired()
    with pytest.raises(NotFound):
        service.read(ACTOR, user_id)
    uow.images.read.assert_not_called()


def test_missing_image_and_missing_owner_are_not_successful_empty_reads():
    service, uow, _, _ = wired()
    uow.images.read.return_value = None
    with pytest.raises(NotFound):
        service.read(ACTOR, "42")
    uow.users.role_of.side_effect = NotFound("missing user")
    with pytest.raises(NotFound):
        service.read(ACTOR, "43")


@pytest.mark.parametrize("removed", [False, True])
def test_delete_is_idempotent_and_only_invalidates_existing_author_image(removed):
    service, uow, _, invalidate = wired()
    uow.images.delete.return_value = removed
    service.delete(ACTOR)
    uow.users.read.assert_called_once_with(ACTOR, lock=True)
    uow.images.delete.assert_called_once_with("42")
    uow.commit.assert_called_once()
    assert invalidate.called == removed


def test_fisher_upload_does_not_invalidate_author_rankings_and_admin_cannot_write():
    service, uow, _, invalidate = wired()
    service.store(CurrentUser("42", "fisher", "sid", 1), b"raw")
    invalidate.assert_not_called()
    admin = CurrentUser("42", "admin", "sid", 1)
    for action in (lambda: service.store(admin, b"raw"), lambda: service.delete(admin)):
        with pytest.raises(Forbidden):
            action()
    uow.commit.assert_called_once()


@pytest.fixture
def image_http(monkeypatch):
    actor = MagicMock()
    actor.current.return_value.user = ACTOR
    service = MagicMock()
    service.read.return_value = IMAGE
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 6 * 1024 * 1024
    app.extensions["authentication"] = actor
    register_error_handlers(app)
    app.register_blueprint(
        profile_image_blueprint(service, (ORIGIN,)), url_prefix="/api/v1"
    )
    return app.test_client(), service, actor


def upload(data=b"raw", mime="image/png"):
    return {"image": (BytesIO(data), "untrusted-name.png", mime)}


def test_http_reads_private_bytes_and_writes_only_authenticated_owner(image_http):
    client, service, _ = image_http
    read = client.get("/api/v1/users/43/image")
    assert read.status_code == 200 and read.data == IMAGE.content
    assert read.content_type == "image/png"
    assert read.headers["Cache-Control"] == "private, no-store"
    assert read.headers["X-Content-Type-Options"] == "nosniff"
    stored = client.put("/api/v1/me/image", data=upload(), headers={"Origin": ORIGIN})
    assert stored.status_code == 200 and stored.json == {
        "image_url": "/api/v1/users/42/image"
    }
    service.store.assert_called_once_with(ACTOR, b"raw")
    deleted = client.delete("/api/v1/me/image", headers={"Origin": ORIGIN})
    assert deleted.status_code == 200 and deleted.json == {"image_url": None}


@pytest.mark.parametrize(
    "kind,status",
    [
        ("origin", 403),
        ("json", 415),
        ("extra", 422),
        ("mime", 422),
        ("empty", 422),
        ("duplicate", 422),
        ("file_limit", 413),
        ("http_limit", 413),
    ],
)
def test_http_rejects_invalid_upload_transport(image_http, kind, status):
    client, service, _ = image_http
    options = {"headers": {"Origin": ORIGIN}, "data": upload()}
    if kind == "origin":
        options["headers"] = {"Origin": "https://other.example"}
    elif kind == "json":
        options = {"headers": {"Origin": ORIGIN}, "json": {"image": "base64"}}
    elif kind == "extra":
        options["data"]["user_id"] = "43"
    elif kind == "mime":
        options["data"] = upload(mime="image/svg+xml")
    elif kind == "empty":
        options["data"] = {}
        options["content_type"] = "multipart/form-data"
    elif kind == "duplicate":
        options["data"] = {
            "image": [
                (BytesIO(b"one"), "one.png", "image/png"),
                (BytesIO(b"two"), "two.png", "image/png"),
            ]
        }
    elif kind in ("file_limit", "http_limit"):
        options["data"] = upload(
            b"x" * (MAX_IMAGE_BYTES + 1 if kind == "file_limit" else 6 * 1024 * 1024)
        )
    response = client.put("/api/v1/me/image", **options)
    assert response.status_code == status
    assert response.headers["Cache-Control"] == "private, no-store"
    service.store.assert_not_called()


def test_http_requires_auth_and_forbids_admin_writes_and_delete_payload(image_http):
    client, service, authentication = image_http
    authentication.current.side_effect = Unauthenticated()
    assert client.get("/api/v1/users/42/image").status_code == 401
    assert (
        client.put(
            "/api/v1/me/image", data=upload(), headers={"Origin": ORIGIN}
        ).status_code
        == 401
    )
    authentication.current.side_effect = None
    authentication.current.return_value.user = CurrentUser("42", "admin", "sid", 1)
    assert (
        client.delete("/api/v1/me/image", headers={"Origin": ORIGIN}).status_code == 403
    )
    authentication.current.return_value.user = ACTOR
    assert (
        client.delete(
            "/api/v1/me/image", json={"user_id": "43"}, headers={"Origin": ORIGIN}
        ).status_code
        == 422
    )
    service.delete.assert_not_called()
