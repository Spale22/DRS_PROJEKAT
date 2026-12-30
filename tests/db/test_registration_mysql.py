from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import os

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from werkzeug.security import check_password_hash

from backend.bootstrap.app import create_app
from backend.bootstrap.config import AuthSettings, RedisSettings, Settings
from backend.infra.persistence.models import User
from backend.infra.redis.keys import redis_key


ORIGIN = "http://localhost:5173"


def payload(**changes):
    values = dict(
        first_name=" Nikola ",
        last_name="Krsmanović",
        email=" Nikola@Example.test ",
        birth_date="2000-05-20",
        gender="muski",
        country="Srbija",
        street="Primer ulice",
        street_number="12A",
        password=" Original password ",
    )
    values.update(changes)
    return values


@pytest.fixture
def registration_app(user_database):
    redis_url = os.environ.get("TEST_REDIS_URL")
    if not redis_url:
        pytest.skip("Set TEST_REDIS_URL to disposable Redis.")
    settings = Settings(
        user_database.engine.url,
        RedisSettings(redis_url),
        allowed_origins=(ORIGIN,),
        auth=AuthSettings("test-only-jwt-signing-key-at-least-32-bytes"),
    )
    app = create_app(settings)
    app.config["TESTING"] = True
    try:
        yield app
    finally:
        redis = app.extensions["redis"]
        keys = list(redis.scan_iter(match=redis_key("credential:*")))
        if keys:
            redis.delete(*keys)
        app.extensions["redis"].close()
        app.extensions["database"].engine.dispose()


def test_registration_birth_date_boundary(registration_app, user_database):
    client = registration_app.test_client()

    def register(value):
        return client.post(
            "/api/v1/auth/register",
            json=payload(birth_date=value),
            headers={"Origin": ORIGIN},
        )

    rejected = register("0999-12-31")
    assert rejected.status_code == 422
    assert "birth_date" in rejected.json["error"]["fields"]
    saved = register("1000-01-01")
    assert saved.status_code == 201
    with user_database.sessions() as session:
        assert str(session.get(User, int(saved.json["id"])).birth_date) == "1000-01-01"


def test_http_registration_persists_all_fields_and_a_hash(
    registration_app, user_database
):
    response = registration_app.test_client().post(
        "/api/v1/auth/register", json=payload(), headers={"Origin": ORIGIN}
    )
    assert response.status_code == 201
    assert set(response.json) == {"id", "email", "role"}
    assert isinstance(response.json["id"], str)
    assert response.json["role"] == "fisher"
    with user_database.sessions() as session:
        user = session.get(User, int(response.json["id"]))
        assert user.first_name == "Nikola"
        assert user.last_name == "Krsmanović"
        assert user.email == "nikola@example.test"
        assert str(user.birth_date) == "2000-05-20"
        assert (user.gender, user.country, user.street, user.street_number) == (
            "muski",
            "Srbija",
            "Primer ulice",
            "12A",
        )
        assert user.auth_version == 1
        assert user.password_hash.startswith("scrypt:")
        assert check_password_hash(user.password_hash, " Original password ")
        assert not check_password_hash(user.password_hash, "Original password")


def test_http_duplicate_is_a_conflict_and_the_next_request_still_works(
    registration_app, user_database
):
    client = registration_app.test_client()
    assert (
        client.post(
            "/api/v1/auth/register", json=payload(), headers={"Origin": ORIGIN}
        ).status_code
        == 201
    )
    duplicate = client.post(
        "/api/v1/auth/register",
        json=payload(email="NIKOLA@example.test"),
        headers={"Origin": ORIGIN},
    )
    assert duplicate.status_code == 409
    assert duplicate.json["error"]["code"] == "conflict"
    assert "password" not in duplicate.get_data(as_text=True)
    assert (
        client.post(
            "/api/v1/auth/register",
            json=payload(email="second@example.test"),
            headers={"Origin": ORIGIN},
        ).status_code
        == 201
    )
    with user_database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(User)) == 2


def test_concurrent_http_registrations_create_only_one_fisher(
    registration_app, user_database
):
    barrier = Barrier(2)

    def register_once(_):
        with registration_app.test_client() as client:
            barrier.wait(timeout=5)
            return client.post(
                "/api/v1/auth/register", json=payload(), headers={"Origin": ORIGIN}
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as workers:
        assert sorted(workers.map(register_once, range(2))) == [201, 409]
    with user_database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(User)) == 1
        assert session.scalar(select(User.role)) == "fisher"


@pytest.mark.parametrize(
    "changes",
    [
        {"role": "admin"},
        {"role": "author"},
        {"auth_version": 2},
        {"confirm_password": "extra"},
        {"first_name": " "},
        {"email": "invalid"},
        {"email": "invalid@host..test"},
        {"birth_date": "2999-01-01"},
        {"birth_date": "2000-02-30"},
        {"password": "short"},
        {"password": "x" * 129},
    ],
)
def test_rejected_registration_never_writes_a_user(
    registration_app, user_database, changes
):
    response = registration_app.test_client().post(
        "/api/v1/auth/register", json=payload(**changes), headers={"Origin": ORIGIN}
    )
    assert response.status_code == 422
    with user_database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(User)) == 0


def test_database_failure_is_503_without_connection_or_password_details(
    registration_app, user_database, monkeypatch, caplog
):
    def unavailable(_session, *_args, **_kwargs):
        raise OperationalError(None, None, RuntimeError("private-database-details"))

    with monkeypatch.context() as patch:
        patch.setattr(Session, "flush", unavailable)
        response = registration_app.test_client().post(
            "/api/v1/auth/register", json=payload(), headers={"Origin": ORIGIN}
        )
    assert response.status_code == 503
    assert (
        "private-database-details" not in response.get_data(as_text=True) + caplog.text
    )
    assert payload()["password"] not in response.get_data(as_text=True) + caplog.text
    with user_database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(User)) == 0
