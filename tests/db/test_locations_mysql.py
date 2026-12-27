"""Location API and migration checks against an empty disposable MySQL schema."""

from io import BytesIO
import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from alembic import command
from flask import Flask
from PIL import Image
from sqlalchemy import event, inspect, select, text

from backend.api.errors import register_error_handlers
from backend.api.locations import locations_blueprint
from backend.infra.media.images import process_image
from backend.infra.persistence.locations import SqlAlchemyLocationsUnitOfWork
from backend.infra.persistence.models import (
    CommentImage,
    FishSpecies,
    Location,
    LocationImage,
    LocationTargetSpecies,
    Tag,
    User,
)
from backend.services.authentication import CurrentUser
from backend.services.locations import LocationService
from test_users import profile


def png():
    stream = BytesIO()
    Image.new("RGB", (2, 2), "blue").save(stream, format="PNG")
    return stream.getvalue()


@pytest.mark.mysql_only
def test_location_media_upgrade_and_downgrade_preserves_existing_data(empty_mysql):
    database, config = empty_mysql
    with database.engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "catch_models")
        connection.execute(
            text("INSERT INTO fish_species (name) VALUES ('Existing species')")
        )
        command.upgrade(config, "head")
        inspector = inspect(connection)
        assert {
            index["name"]: index["column_names"]
            for index in inspector.get_indexes("comments")
        }["ix_comments_location_created_id"] == ["location_id", "created_at", "id"]
        for table, parent in (
            ("location_images", "locations"),
            ("comment_images", "comments"),
        ):
            (fk,) = inspector.get_foreign_keys(table)
            assert fk["referred_table"] == parent
            assert fk["options"].get("ondelete") == "CASCADE"
            assert inspector.get_pk_constraint(table)["constrained_columns"] == [
                "owner_id"
            ]
        command.downgrade(config, "catch_models")
        assert not inspect(connection).has_table("location_images")
        assert "ix_comments_location_id" in {
            index["name"] for index in inspect(connection).get_indexes("comments")
        }
        assert (
            connection.scalar(text("SELECT name FROM fish_species"))
            == "Existing species"
        )
        command.upgrade(config, "head")


def test_location_api_persistence_authorization_filters_and_image_cascades(
    user_database,
):
    with user_database.sessions.begin() as session:
        author = User(**profile(email="location-author@example.test", role="author"))
        other_author = User(
            **profile(email="location-other@example.test", role="author")
        )
        fisher = User(**profile(email="location-fisher@example.test", role="fisher"))
        species = FishSpecies(id=9007199254740993, name="Saran")
        tag = Tag(id=9007199254740995, code="free", name="Free")
        session.add_all([author, other_author, fisher, species, tag])
        session.flush()
        author_id, other_author_id, fisher_id, species_id = (
            author.id,
            other_author.id,
            fisher.id,
            species.id,
        )

    identity = SimpleNamespace(user=CurrentUser(str(author_id), "author", "session", 1))
    cache = MagicMock()
    cache.get_or_load.side_effect = lambda _ranking, loader: loader()
    invalidations = []

    def enqueue(comment_id):
        return f"job-{comment_id}"

    service = LocationService(
        lambda: SqlAlchemyLocationsUnitOfWork(user_database.sessions),
        process_image=process_image,
        invalidate=lambda event: invalidations.append(event) or True,
        enqueue_comment_email=enqueue,
        ranking_cache=cache,
    )
    app = Flask(__name__)
    register_error_handlers(app)
    app.extensions["authentication"] = SimpleNamespace(current=lambda: identity)
    app.register_blueprint(locations_blueprint(service), url_prefix="/api/v1")
    client = app.test_client()
    species_items = [{"id": str(species_id), "name": "Saran"}]
    tag_items = [{"id": "9007199254740995", "code": "free", "name": "Free"}]
    statements = []

    def record_sql(connection, cursor, statement, parameters, context, many):
        statements.append(statement.lower())

    event.listen(user_database.engine, "before_cursor_execute", record_sql)
    try:
        for path, items, expected, excluded in (
            ("fish-species", species_items, "fish_species", "tags"),
            ("tags", tag_items, "tags", "fish_species"),
        ):
            statements.clear()
            response = client.get(f"/api/v1/{path}")
            assert response.status_code == 200
            assert response.get_json() == {"items": items}
            assert any(expected in sql for sql in statements)
            assert all(excluded not in sql for sql in statements)
    finally:
        event.remove(user_database.engine, "before_cursor_execute", record_sql)

    values = {
        "name": "Lake",
        "latitude": 44.812345,
        "longitude": -20.456789,
        "water_type": "Jezero",
        "target_species_ids": [str(species_id)],
        "recommended_season": "spring",
        "recommended_time_of_day": "morning",
        "duration_minutes": 60,
        "difficulty": "beginner",
        "recommended_fisher_count": 1,
        "equipment_bait": "bait",
        "technique_steps": "cast",
        "tag_codes": ["free"],
    }
    image = png()
    response = client.post(
        "/api/v1/locations",
        data={
            "data": json.dumps(values),
            "image": (BytesIO(image), "lake.png", "image/png"),
        },
    )
    assert response.status_code == 201, response.get_json()
    location_id = response.get_json()["location"]["id"]
    assert response.get_json()["location"]["latitude"] == 44.812345
    assert response.get_json()["location"]["longitude"] == -20.456789
    saved = client.get(f"/api/v1/locations/{location_id}").get_json()["location"]
    assert saved["target_species"] == species_items
    assert saved["tags"] == tag_items
    assert saved["latitude"] == 44.812345
    assert saved["longitude"] == -20.456789
    assert client.get(f"/api/v1/locations/{location_id}/image").status_code == 200
    assert (
        client.put(
            f"/api/v1/locations/{location_id}/rating", json={"score": 5}
        ).status_code
        == 403
    )

    identity.user = CurrentUser(str(other_author_id), "author", "session", 1)
    assert (
        client.patch(
            f"/api/v1/locations/{location_id}", json={"name": "Other"}
        ).status_code
        == 403
    )
    assert client.delete(f"/api/v1/locations/{location_id}").status_code == 403
    identity.user = CurrentUser(str(fisher_id), "fisher", "session", 1)
    assert (
        client.patch(
            f"/api/v1/locations/{location_id}", json={"name": "Other"}
        ).status_code
        == 403
    )
    assert (
        client.put(
            f"/api/v1/locations/{location_id}/rating", json={"score": 4}
        ).status_code
        == 200
    )
    assert client.put(f"/api/v1/locations/{location_id}/favorite").status_code == 200
    for _ in range(2):
        followed = client.put(f"/api/v1/locations/{location_id}/follow")
        assert followed.status_code == 200
        assert followed.get_json()["location"]["is_following"] is True
    following = client.get(
        "/api/v1/me/following?water_type=Jezero&search=Lake"
    ).get_json()
    assert following["total"] == 1 and following["items"][0]["id"] == location_id
    for _ in range(2):
        unfollowed = client.delete(f"/api/v1/locations/{location_id}/follow")
        assert unfollowed.status_code == 200
        assert unfollowed.get_json()["location"]["is_following"] is False
    assert client.get("/api/v1/me/following").get_json()["total"] == 0
    assert client.get("/api/v1/me/favorites").get_json()["total"] == 1
    response = client.post(
        f"/api/v1/locations/{location_id}/comments",
        data={
            "data": json.dumps({"title": "My catch", "body": "Good fishing"}),
            "image": (BytesIO(image), "catch.png", "image/png"),
        },
    )
    assert response.status_code == 201, response.get_json()
    comment_id = response.get_json()["comment"]["id"]
    assert response.get_json()["email_queued"] is True
    assert client.get(f"/api/v1/comments/{comment_id}/image").status_code == 200
    restored = client.get(f"/api/v1/locations/{location_id}").get_json()["location"]
    assert restored["my_rating"] == 4 and restored["is_favorite"]
    favorites = client.get(
        "/api/v1/me/favorites?water_type=Jezero&search=Lake"
    ).get_json()
    assert favorites["total"] == 1 and favorites["items"][0]["id"] == location_id
    assert client.get("/api/v1/me/favorites?water_type=Reka").get_json()["total"] == 0
    assert (
        client.get(f"/api/v1/locations/{location_id}/comments").get_json()["items"][0][
            "title"
        ]
        == "My catch"
    )

    with user_database.sessions.begin() as session:
        for index in range(21):
            session.add(
                Location(
                    author_id=author_id,
                    name=f"River {index}",
                    latitude=44,
                    longitude=20,
                    water_type="Reka",
                    recommended_season="spring",
                    recommended_time_of_day="morning",
                    duration_minutes=60,
                    difficulty="beginner",
                    recommended_fisher_count=1,
                    equipment_bait="bait",
                    technique_steps="cast",
                )
            )
    page = client.get(
        "/api/v1/locations?water_type=Reka&page=2&page_size=20"
    ).get_json()
    assert page["total"] == 21 and len(page["items"]) == 1
    assert page["items"][0]["water_type"] == "Reka"

    identity.user = CurrentUser(str(author_id), "author", "session", 1)
    original_image = client.get(f"/api/v1/locations/{location_id}/image").data
    assert (
        client.patch(
            f"/api/v1/locations/{location_id}",
            json={"name": "Changed", "target_species_ids": [species_id]},
        ).status_code
        == 200
    )
    result = client.patch(
        f"/api/v1/locations/{location_id}",
        data={
            "data": json.dumps({"technique_steps": "New technique"}),
        },
        content_type="multipart/form-data",
    )
    assert result.status_code == 200
    assert result.get_json()["location"]["name"] == "Changed"
    assert result.get_json()["location"]["target_species"] == species_items
    assert result.get_json()["location"]["tags"] == tag_items
    with user_database.sessions() as session:
        assert (
            session.scalar(
                select(LocationTargetSpecies.species_id).where(
                    LocationTargetSpecies.location_id == int(location_id)
                )
            )
            == species_id
        )
    assert result.get_json()["location"]["technique_steps"] == "New technique"
    assert client.get(f"/api/v1/locations/{location_id}/image").data == original_image
    assert (
        client.get(f"/api/v1/locations/{location_id}").get_json()["location"]["name"]
        == "Changed"
    )
    rejected = client.patch(
        f"/api/v1/locations/{location_id}",
        json={
            "latitude": "90.0000004",
            "longitude": "-180.0000004",
        },
    )
    assert rejected.status_code == 422
    unchanged = client.patch(
        f"/api/v1/locations/{location_id}", json={"latitude": "44.8123454"}
    )
    assert unchanged.status_code == 200
    assert unchanged.get_json()["location"]["latitude"] == 44.812345
    with user_database.sessions() as session:
        assert session.get(Location, int(location_id)).weather_revision == 1
    response = client.patch(
        f"/api/v1/locations/{location_id}", json={"latitude": 44.912345}
    )
    assert response.status_code == 200
    assert response.get_json()["location"]["latitude"] == 44.912345
    assert (
        client.get(f"/api/v1/locations/{location_id}").get_json()["location"][
            "latitude"
        ]
        == 44.912345
    )
    with user_database.sessions() as session:
        assert session.get(Location, int(location_id)).weather_revision == 2
    assert client.delete(f"/api/v1/locations/{location_id}").status_code == 204
    with user_database.sessions() as session:
        assert session.get(LocationImage, int(location_id)) is None
        assert session.get(CommentImage, int(comment_id)) is None
        assert (
            session.scalar(select(Location.id).where(Location.id == int(location_id)))
            is None
        )
