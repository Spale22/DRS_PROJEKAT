"""Real SQL/Redis tests for catch routes, images, authorization and commit ordering."""

import json
from io import BytesIO
from unittest.mock import Mock

import pytest
from sqlalchemy import func, select

from backend.infra.persistence.catches import SqlAlchemyCatchUnitOfWork
from backend.infra.persistence.models import Catch, CatchImage, FishSpecies, Location
from backend.infra.redis.realtime import EVENT_CHANNEL
from backend.services.errors import Unavailable
from backend.services.realtime import CATCH_CREATED
from test_auth_sessions_mysql import (
    AUTH,
    ORIGIN,
    PASSWORD,
    access_headers,
    change_user,
    login,
    session_app,
)
from test_locations_mysql import png
from test_registration_mysql import payload


@pytest.fixture
def catch_location(user_database):
    with user_database.sessions.begin() as session:
        location = Location(
            name="Catch test river",
            latitude=44.8,
            longitude=20.4,
            water_type="river",
            recommended_season="spring",
            recommended_time_of_day="morning",
            duration_minutes=60,
            difficulty="beginner",
            recommended_fisher_count=1,
            equipment_bait="Bait",
            technique_steps="Cast",
        )
        species = FishSpecies(name="Catch test carp")
        session.add_all([location, species])
        session.flush()
        return str(location.id), str(species.id)


def catch_fields(species):
    return {
        "species_id": species,
        "weight_kg": 2.125,
        "length_cm": 35.5,
        "caught_on": "2026-12-20",
    }


def test_catch_crud_record_personal_diary_images_and_commit_event(
    session_app, catch_location, monkeypatch
):
    app, client, database, redis = session_app
    location, species = catch_location
    path = f"/api/v1/locations/{location}/catches"
    assert login(client).status_code == 200
    headers = access_headers(client)
    assert client.get(path + "/record").json == {"record": None}
    publisher = app.extensions["event_publisher"]
    real_publish = publisher.publish_event
    published = []

    def check_commit(event, data):
        with database.sessions() as session:
            row = session.get(Catch, int(data["catch_id"]))
            assert row is not None and row.location_id == int(location)
            if not published:
                assert session.get(CatchImage, row.id) is not None
        published.append((event, data))
        return real_publish(event, data)

    monkeypatch.setattr(publisher, "publish_event", check_commit)
    with redis.pubsub() as subscription:
        subscription.subscribe(EVENT_CHANNEL)
        subscribed = subscription.get_message(timeout=2)
        assert subscribed is not None and subscribed["type"] == "subscribe"
        response = client.post(
            path,
            headers=headers,
            data={
                "data": json.dumps(catch_fields(species)),
                "image": (BytesIO(png()), "catch.png", "image/png"),
            },
        )
        assert response.status_code == 201, response.json
        first = response.json["catch"]
        first_id = first["id"]
        assert published == [
            (CATCH_CREATED, {"location_id": location, "catch_id": first_id})
        ]
        message = subscription.get_message(timeout=2)
        assert message is not None and message["type"] == "message"
        assert json.loads(message["data"]) == {
            "type": CATCH_CREATED,
            "data": {"location_id": location, "catch_id": first_id},
        }

    assert first["user_id"] == app.config["TEST_USER_ID"]
    assert first["weight_kg"] == 2.125 and first["length_cm"] == 35.5
    assert first["can_edit"] and first["can_delete"]
    assert "email" not in first and "content" not in first
    image_url = first["image_url"]
    image = client.get(image_url)
    assert image.status_code == 200
    assert image.content_type == "image/png"
    assert image.headers["Cache-Control"] == "private, no-store"
    assert image.headers["X-Content-Type-Options"] == "nosniff"
    assert app.test_client().get(image_url).status_code == 401

    second = client.post(path, headers=headers, json=catch_fields(species))
    assert second.status_code == 201, second.json
    second_id = second.json["catch"]["id"]
    assert second.json["catch"]["image_url"] is None
    assert client.get(path + "/record").json["record"]["id"] == first_id
    assert client.get(path + "?page_size=1").json["total"] == 2
    assert client.get(path + "?page_size=1").json["items"][0]["id"] == second_id
    assert client.get(path + "?page_size=1&page=2").json["items"][0]["id"] == first_id
    assert client.get("/api/v1/me/catches").json["total"] == 2

    second_url = f"/api/v1/catches/{second_id}"
    first_url = f"/api/v1/catches/{first_id}"
    edited = client.patch(second_url, headers=headers, json={"weight_kg": 4.0})
    assert edited.status_code == 200
    assert edited.json["catch"]["species_id"] == species
    assert edited.json["catch"]["length_cm"] == 35.5
    assert client.get(path + "/record").json["record"]["id"] == second_id
    assert (
        client.patch(first_url, headers=headers, json={"length_cm": 36}).json["catch"][
            "image_url"
        ]
        == image_url
    )
    assert (
        client.patch(first_url, headers=headers, json={"remove_image": True}).json[
            "catch"
        ]["image_url"]
        is None
    )
    assert client.get(image_url).status_code == 404
    replaced = client.patch(
        first_url,
        headers=headers,
        data={
            "data": "{}",
            "image": (BytesIO(png()), "replacement.png", "image/png"),
        },
    )
    assert replaced.status_code == 200
    assert replaced.json["catch"]["image_url"] == image_url
    assert client.delete(second_url, headers=headers).status_code == 204
    assert client.get(path + "/record").json["record"]["id"] == first_id
    assert client.delete(first_url, headers=headers).status_code == 204
    assert client.get(path + "/record").json == {"record": None}
    assert client.get("/api/v1/me/catches").json["total"] == 0
    with database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(CatchImage)) == 0
    assert len(published) == 2


def test_catch_rejects_invalid_data_and_other_owners_without_mutation(
    session_app, catch_location, monkeypatch
):
    app, client, database, _ = session_app
    location, species = catch_location
    path = f"/api/v1/locations/{location}/catches"
    fields = catch_fields(species)
    assert app.test_client().get(path).status_code == 401
    assert login(client).status_code == 200
    headers = access_headers(client)
    publisher = Mock()
    monkeypatch.setattr(app.extensions["event_publisher"], "publish_event", publisher)
    assert client.post(path, json=fields).status_code == 403
    assert (
        client.post(
            path,
            headers={**headers, "Origin": "http://other.example.test"},
            json=fields,
        ).status_code
        == 403
    )
    assert (
        client.post(path, headers=headers, json={**fields, "user_id": "42"}).status_code
        == 422
    )
    assert (
        client.post(path, headers=headers, json={**fields, "weight_kg": 0}).status_code
        == 422
    )
    assert (
        client.post(
            path, headers=headers, json={**fields, "species_id": "18446744073709551615"}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/locations/0/catches", headers=headers, json=fields
        ).status_code
        == 404
    )
    assert (
        client.post(
            path,
            headers=headers,
            data={
                "data": json.dumps(fields),
                "image": (BytesIO(b"not an image"), "bad.png", "image/png"),
            },
        ).status_code
        == 422
    )
    publisher.assert_not_called()

    created = client.post(path, headers=headers, json=fields)
    assert created.status_code == 201
    catch_id = created.json["catch"]["id"]
    catch_url = f"/api/v1/catches/{catch_id}"
    assert publisher.call_count == 1
    other = app.test_client()
    assert (
        other.post(
            AUTH + "register",
            headers={"Origin": ORIGIN},
            json=payload(
                email="other-catch@example.test",
                password=PASSWORD,
            ),
        ).status_code
        == 201
    )
    assert login(other, email="other-catch@example.test").status_code == 200
    assert other.get(path).json["items"][0]["can_edit"] is False
    assert other.get("/api/v1/me/catches").json["total"] == 0
    assert (
        other.patch(
            catch_url, headers=access_headers(other), json={"weight_kg": 5}
        ).status_code
        == 403
    )
    assert other.delete(catch_url, headers=access_headers(other)).status_code == 403

    change_user(app, database, role="admin")
    admin = app.test_client()
    assert login(admin).status_code == 200
    assert admin.get(path).status_code == 200
    assert admin.get("/api/v1/me/catches").status_code == 403
    assert (
        admin.post(path, headers=access_headers(admin), json=fields).status_code == 403
    )
    assert admin.delete(catch_url, headers=access_headers(admin)).status_code == 403
    with database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(Catch)) == 1
        assert float(session.get(Catch, int(catch_id)).weight_kg) == fields["weight_kg"]
    assert publisher.call_count == 1


def test_failed_catch_commit_rolls_back_image_and_does_not_publish(
    session_app, catch_location, monkeypatch
):
    app, client, database, _ = session_app
    location, species = catch_location
    assert login(client).status_code == 200
    publisher = Mock()
    monkeypatch.setattr(app.extensions["event_publisher"], "publish_event", publisher)

    def fail_commit(_self):
        raise Unavailable("Controlled failure before commit.")

    monkeypatch.setattr(SqlAlchemyCatchUnitOfWork, "commit", fail_commit)
    response = client.post(
        f"/api/v1/locations/{location}/catches",
        headers=access_headers(client),
        data={
            "data": json.dumps(catch_fields(species)),
            "image": (BytesIO(png()), "catch.png", "image/png"),
        },
    )
    assert response.status_code == 503
    with database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(Catch)) == 0
        assert session.scalar(select(func.count()).select_from(CatchImage)) == 0
    publisher.assert_not_called()
