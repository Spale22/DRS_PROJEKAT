"""Public profiles through the composed HTTP, MySQL and Redis adapters."""

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import delete

from backend.infra.persistence.models import Location, LocationImage, User, UserImage
from test_auth_sessions_mysql import change_user, login, session_app  # noqa: F401
from test_author_ranking_mysql import add_user
from test_catch_queries_mysql import catch_data  # noqa: F401
from test_catches_mysql import TEST_IMAGE

BASE = "/api/v1/authors/"


@pytest.mark.parametrize("role", ["fisher", "author", "admin"])
def test_active_roles_can_read_only_public_fields(session_app, role):
    app, client, database, _ = session_app
    change_user(app, database, role=role)
    with database.sessions.begin() as session:
        identifier = add_user(session, "Ana")
    path = BASE + str(identifier)
    assert client.get(path).status_code == 401
    assert login(client).status_code == 200
    response = client.get(path)
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "private, no-store"
    assert response.json["created_at"].endswith("Z")
    assert response.json == {
        "id": str(identifier),
        "first_name": "Ana",
        "last_name": "Krsmanović",
        "created_at": response.json["created_at"],
        "image_url": None,
        "average_rating": None,
        "largest_catch": None,
        "locations": {"items": [], "total": 0, "page": 1, "page_size": 20},
    }
    change_user(app, database, auth_version=2)
    assert client.get(path).status_code == 401


def test_location_page_images_and_record_survive_fisher_deletion(
    session_app, catch_data
):
    _, client, database, _ = session_app
    assert login(client).status_code == 200
    data = catch_data
    path = BASE + str(data["author"])
    image = dict(
        content=TEST_IMAGE,
        mime_type="image/png",
        size_bytes=len(TEST_IMAGE),
        width=1,
        height=1,
    )
    with database.sessions.begin() as session:
        session.add(UserImage(owner_id=data["author"], **image))
        session.add(LocationImage(owner_id=data["first"], **image))
    result = client.get(path + "?page=2&page_size=2").json
    assert result["image_url"] == f"/api/v1/users/{data['author']}/image"
    assert client.get(result["image_url"]).data == TEST_IMAGE
    assert result["locations"] == {
        "total": 3,
        "page": 2,
        "page_size": 2,
        "items": [
            {
                "id": str(data["first"]),
                "name": "First location",
                "water_type": "river",
                "image_url": f"/api/v1/locations/{data['first']}/image",
            }
        ],
    }
    assert result["average_rating"] == 4.5
    assert result["largest_catch"] == {
        "location_id": str(data["second"]),
        "location_name": "Second location",
        "species_name": "Zander",
        "weight_kg": 9.25,
        "caught_on": "2025-06-01",
    }
    with database.sessions.begin() as session:
        session.execute(delete(User).where(User.id == data["fisher"]))
    updated = client.get(path).json
    assert updated["largest_catch"] == result["largest_catch"]
    assert updated["average_rating"] == 5
    assert [item["id"] for item in updated["locations"]["items"]] == [
        str(data[key]) for key in ("empty", "second", "first")
    ]
    with database.sessions.begin() as session:
        session.execute(delete(User).where(User.id == data["author"]))
    assert client.get(path).status_code == 404
    assert client.get(result["image_url"]).status_code == 404
    with database.sessions() as session:
        assert session.get(Location, data["first"]).author_id is None


def test_invalid_missing_non_author_and_dependency_failure(session_app, monkeypatch):
    app, client, database, redis = session_app
    assert login(client).status_code == 200
    with database.sessions.begin() as session:
        admin = add_user(session, "Admin", "admin")
    for identifier in [app.config["TEST_USER_ID"], str(admin), "18446744073709551615"]:
        assert client.get(BASE + identifier).status_code == 404
    for suffix in [
        "0",
        "01",
        "abc",
        "18446744073709551616",
        "1?page=0",
        "1?page_size=101",
        "1?page=x",
    ]:
        assert client.get(BASE + suffix).status_code == 422

    def fail(*args, **kwargs):
        raise RedisConnectionError("private outage")

    monkeypatch.setattr(redis, "get", fail)
    response = client.get(BASE + "1")
    assert response.status_code == 503
    assert "private outage" not in response.text
