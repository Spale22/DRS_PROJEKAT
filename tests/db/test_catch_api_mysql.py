"""Real SQL/Redis tests for catch routes, images, authorization and commit ordering."""

import json
from io import BytesIO
from threading import Event
from unittest.mock import Mock

import pytest
from PIL import Image
from sqlalchemy import delete, func, select
from wsproto.events import TextMessage

from backend.bootstrap import fishing
from backend.infra.persistence.catches import SqlAlchemyCatchUnitOfWork
from backend.infra.notifications.connections import Connection
from backend.infra.persistence.models import (
    Catch,
    CatchImage,
    FishSpecies,
    Follow,
    Location,
)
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
    real_websocket,
    session_app,
    token_data,
)
from test_locations_mysql import png
from test_registration_mysql import payload


def _make_catch_location(session, name):
    location = Location(
        name=name,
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
    session.add(location)
    session.flush()
    return str(location.id)


@pytest.fixture
def catch_location(user_database):
    with user_database.sessions.begin() as session:
        location_id = _make_catch_location(session, "Catch test river")
        species = FishSpecies(name="Catch test carp")
        session.add(species)
        session.flush()
        return location_id, str(species.id)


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


@pytest.fixture
def image_processing_app(request, monkeypatch):
    real_processor = fishing.process_image
    processor = Mock(wraps=real_processor)
    monkeypatch.setattr(fishing, "process_image", processor)
    return request.getfixturevalue("session_app"), processor, real_processor


def test_replacement_image_preflight_and_rechecked_grant(
    image_processing_app, catch_location
):
    (app, client, database, _), processor, real_processor = image_processing_app
    location, species = catch_location
    assert login(client).status_code == 200
    headers = access_headers(client)
    created = client.post(
        f"/api/v1/locations/{location}/catches",
        headers=headers,
        data={
            "data": json.dumps(catch_fields(species)),
            "image": (BytesIO(png()), "before.png", "image/png"),
        },
    )
    assert created.status_code == 201
    item = created.json["catch"]
    url = f"/api/v1/catches/{item['id']}"
    previous_bytes = client.get(item["image_url"]).data

    def replacement():
        stream = BytesIO()
        Image.new("RGB", (3, 3), "red").save(stream, format="PNG")
        return {
            "data": json.dumps({"weight_kg": 4}),
            "image": (BytesIO(stream.getvalue()), "after.png", "image/png"),
        }

    other = app.test_client()
    assert (
        other.post(
            AUTH + "register",
            headers={"Origin": ORIGIN},
            json=payload(email="replacement-other@example.test", password=PASSWORD),
        ).status_code
        == 201
    )
    assert login(other, email="replacement-other@example.test").status_code == 200
    processor.reset_mock()
    assert (
        other.patch(url, headers=access_headers(other), data=replacement()).status_code
        == 403
    )
    processor.assert_not_called()

    def change_grant(content):
        # The read transaction has exited; change identity while decoding.
        change_user(app, database, auth_version=2)
        return real_processor(content)

    processor.side_effect = change_grant
    denied = client.patch(url, headers=headers, data=replacement())
    assert denied.status_code == 401
    processor.assert_called_once()
    with database.sessions() as session:
        row = session.get(Catch, int(item["id"]))
        image = session.get(CatchImage, row.id)
        assert float(row.weight_kg) == 2.125
        assert image.content == previous_bytes

    processor.side_effect = None
    processor.reset_mock()
    assert login(client).status_code == 200
    accepted = client.patch(url, headers=access_headers(client), data=replacement())
    assert accepted.status_code == 200, accepted.json
    processor.assert_called_once()
    assert accepted.json["catch"]["weight_kg"] == 4
    assert client.get(item["image_url"]).data != previous_bytes


def test_http_catch_creation_delivers_only_to_current_follower_and_rollback_is_silent(
    session_app, catch_location, monkeypatch
):
    app, observer, database, _ = session_app
    first, species = catch_location
    with database.sessions.begin() as session:
        second = _make_catch_location(session, "Second catch test river")
    assert login(observer).status_code == 200
    _, token = token_data(app, observer)
    creator = app.test_client()
    assert (
        creator.post(
            AUTH + "register",
            headers={"Origin": ORIGIN},
            json=payload(email="ws-catch@example.test", password=PASSWORD),
        ).status_code
        == 201
    )
    assert login(creator, email="ws-catch@example.test").status_code == 200
    authenticated = Event()
    original = Connection.authenticate

    def authenticate(connection, identity):
        original(connection, identity)
        authenticated.set()

    monkeypatch.setattr(Connection, "authenticate", authenticate)

    def follow(location_id, following):
        action = observer.put if following else observer.delete
        assert (
            action(
                f"/api/v1/locations/{location_id}/follow",
                headers=access_headers(observer),
            ).status_code
            == 200
        )

    def create(location_id):
        return creator.post(
            f"/api/v1/locations/{location_id}/catches",
            headers=access_headers(creator),
            data={
                "data": json.dumps(catch_fields(species)),
                "image": (BytesIO(png()), "catch.png", "image/png"),
            },
        )

    def expect_event(events, response, location_id):
        assert response.status_code == 201, response.json
        catch_id = response.json["catch"]["id"]
        message = next(events)
        assert isinstance(message, TextMessage)
        assert json.loads(message.data) == {
            "type": CATCH_CREATED,
            "data": {"location_id": location_id, "catch_id": catch_id},
        }
        with database.sessions() as session:
            assert session.get(Catch, int(catch_id)).location_id == int(location_id)
            assert session.get(CatchImage, int(catch_id)) is not None

    def fail_commit(_self):
        raise Unavailable("Controlled failure before catch commit.")

    try:
        follow(second, True)
        with real_websocket(app, token, monkeypatch) as events:
            assert authenticated.wait(timeout=3)
            assert create(first).status_code == 201
            expect_event(events, create(second), second)
            follow(second, False)
            follow(first, True)
            assert create(second).status_code == 201
            with monkeypatch.context() as patch:
                patch.setattr(SqlAlchemyCatchUnitOfWork, "commit", fail_commit)
                assert create(first).status_code == 503
            expect_event(events, create(first), first)
        with database.sessions() as session:
            assert session.scalar(select(func.count()).select_from(Catch)) == 4
            assert session.scalar(select(func.count()).select_from(CatchImage)) == 4
    finally:
        with database.sessions.begin() as session:
            session.execute(
                delete(Follow).where(Follow.user_id == int(app.config["TEST_USER_ID"]))
            )


def test_catch_pagination_preserves_query_syntax_and_both_field_errors(
    session_app, catch_location
):
    _, client, _, _ = session_app
    assert login(client).status_code == 200
    location_id, _ = catch_location
    for path in ("/api/v1/me/catches", f"/api/v1/locations/{location_id}/catches"):
        response = client.get(path + "?page=0001&page_size=0020")
        assert response.status_code == 200
        assert response.json["page"] == 1
        assert response.json["page_size"] == 20
        assert client.get(path + "?page=1&page=2").status_code == 422
        response = client.get(path + "?page=0&page_size=0")
        assert response.status_code == 422
        assert set(response.json["error"]["fields"]) == {"page", "page_size"}
