"""Real auth/SQL checks while profile-image storage is not yet composed."""

from io import BytesIO
from unittest.mock import MagicMock

import pytest
from sqlalchemy import func, inspect, select

from backend.infra.persistence.profile_images import SqlAlchemyProfileImageUnitOfWork
from backend.infra.persistence.models import UserImage
from backend.services.authentication import CurrentUser, Unauthenticated
from backend.services.errors import NotFound
from test_auth_sessions_mysql import access_headers, change_user, login, session_app  # noqa: F401


def test_unconfigured_profile_storage_fails_honestly_after_real_authentication(session_app):
    app, client, database, _ = session_app
    path = f"/api/v1/users/{app.config['TEST_USER_ID']}/image"
    assert client.get(path).status_code == 401
    login(client)
    for response in (
        client.get(path),
        client.put("/api/v1/me/image", data={"image": (BytesIO(b"not decoded without B"), "photo.png", "image/png")},
                   headers=access_headers(client)),
        client.delete("/api/v1/me/image", headers=access_headers(client)),
    ):
        assert response.status_code == 503
        assert response.json["error"]["code"] == "unavailable"
        assert response.headers["Cache-Control"] == "private, no-store"
    assert "user_images" in inspect(database.engine).get_table_names()
    with database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(UserImage)) == 0
    assert client.get("/api/v1/me").status_code == 200
    assert database.engine.pool.checkedout() == 0


def test_real_csrf_origin_and_role_guards_precede_image_dependency(session_app):
    app, client, database, _ = session_app
    login(client)
    assert client.delete("/api/v1/me/image", headers={"Origin": "http://localhost:5173"}).status_code == 403
    assert client.delete("/api/v1/me/image", headers={**access_headers(client), "Origin": "https://other.example"}).status_code == 403
    change_user(app, database, role="admin")
    login(client)
    assert client.delete("/api/v1/me/image", headers=access_headers(client)).status_code == 403


def test_sql_identity_checks_use_same_session_as_future_b_adapter_and_recheck_version(session_app):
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
