"""Concurrent pagination checks against the configured MySQL isolation level."""

import json
from datetime import datetime

import pytest
from sqlalchemy import event, select

from backend.infra.persistence.locations import SqlAlchemyLocations
from backend.infra.persistence.models import (
    Comment,
    CommentImage,
    Favorite,
    FishSpecies,
    Follow,
    Location,
    LocationImage,
    Rating,
    Tag,
    User,
)
from test_locations_mysql import png
from test_users import profile


@pytest.mark.parametrize("scope", ["locations", "favorites", "following", "comments"])
def test_location_pages_are_coherent_across_concurrent_inserts_and_deletes(
    user_database, scope
):
    with user_database.sessions.begin() as writer:
        user = User(**profile(email="page-test@example.test", role="author"))
        writer.add(user)
        writer.flush()
        base = Location(
            author_id=user.id,
            name="Base lake",
            latitude=44,
            longitude=20,
            water_type="Jezero",
            recommended_season="spring",
            recommended_time_of_day="morning",
            duration_minutes=60,
            difficulty="beginner",
            recommended_fisher_count=1,
            equipment_bait="bait",
            technique_steps="cast",
        )
        species = FishSpecies(name="Page species")
        tag = Tag(code="free", name="Free")
        base.target_species = [species]
        base.tags = [tag]
        writer.add(base)
        writer.flush()
        user_id, base_id, species_id, tag_id = user.id, base.id, species.id, tag.id

    def insert():
        with user_database.sessions.begin() as writer:
            if scope == "locations":
                row = Location(
                    author_id=user_id,
                    name="Race lake",
                    latitude=44,
                    longitude=20,
                    water_type="Jezero",
                    recommended_season="spring",
                    recommended_time_of_day="morning",
                    duration_minutes=60,
                    difficulty="beginner",
                    recommended_fisher_count=1,
                    equipment_bait="bait",
                    technique_steps="cast",
                )
                writer.add(row)
                row.target_species = [writer.get(FishSpecies, species_id)]
                row.tags = [writer.get(Tag, tag_id)]
            elif scope == "comments":
                row = Comment(
                    location_id=base_id, user_id=user_id, title="Race", body="Body"
                )
            else:
                model = Favorite if scope == "favorites" else Follow
                row = model(user_id=user_id, location_id=base_id)
            writer.add(row)
            writer.flush()
            return row.id if scope in ("locations", "comments") else base_id

    def remove(row_id):
        with user_database.sessions.begin() as writer:
            if scope == "locations":
                row = writer.get(Location, row_id)
            elif scope == "comments":
                row = writer.get(Comment, row_id)
            else:
                model = Favorite if scope == "favorites" else Follow
                row = writer.get(model, (user_id, row_id))
            writer.delete(row)

    with user_database.sessions() as reader:
        connection = reader.connection()
        assert connection.get_isolation_level() == "READ COMMITTED"
        repository = SqlAlchemyLocations(reader)

        def read(page=1):
            if scope == "comments":
                return repository.list_comments(base_id, page=page, page_size=1)
            method = {
                "locations": repository.list_locations,
                "favorites": repository.favorites,
                "following": repository.followed_locations,
            }[scope]
            return method(
                user_id,
                page=page,
                page_size=1,
                search="Race" if scope == "locations" else "Base",
                water_type="Jezero",
            )

        def during_read(write):
            statements = []

            def after_select(_conn, _cursor, statement, _params, _context, _many):
                if statement.lstrip().upper().startswith("SELECT"):
                    statements.append(statement)
                    if len(statements) == 1:
                        write()

            event.listen(connection, "after_cursor_execute", after_select)
            try:
                result = read()
            finally:
                event.remove(connection, "after_cursor_execute", after_select)
            return result, len(statements)

        inserted = []
        before_insert, count = during_read(lambda: inserted.append(insert()))
        assert count == 1
        assert before_insert.total == 0 and before_insert.items == ()
        current = read()
        assert current.total == 1 and len(current.items) == 1
        assert current.items[0].id == str(inserted[0])
        if scope != "comments":
            assert [item.name for item in current.items[0].target_species] == [
                "Page species"
            ]
            assert [item.code for item in current.items[0].tags] == ["free"]
        beyond_last = read(page=2)
        assert beyond_last.total == 1 and beyond_last.items == ()

        before_delete, count = during_read(lambda: remove(inserted[0]))
        assert count == 1
        assert before_delete.total == 1 and len(before_delete.items) == 1
        assert before_delete.items[0].id == str(inserted[0])
        if scope != "comments":
            assert [item.name for item in before_delete.items[0].target_species] == [
                "Page species"
            ]
            assert [item.code for item in before_delete.items[0].tags] == ["free"]
        current = read()
        assert current.total == 0 and current.items == ()


def test_location_page_query_counts_and_mysql_plans(user_database):
    with user_database.sessions.begin() as writer:
        users = [
            User(**profile(email=f"plan-{index}@example.test", role="author"))
            for index in range(6)
        ]
        species = [FishSpecies(name=f"Plan species {index}") for index in range(2)]
        tags = [Tag(code="free", name="Free"), Tag(code="night_fishing", name="Night")]
        writer.add_all([*users, *species, *tags])
        writer.flush()
        locations = [
            Location(
                author_id=users[0].id,
                name=f"Plan lake {index:02}",
                latitude=44,
                longitude=20,
                water_type="Jezero",
                recommended_season="spring",
                recommended_time_of_day="morning",
                duration_minutes=60,
                difficulty="beginner",
                recommended_fisher_count=1,
                equipment_bait="bait",
                technique_steps="cast",
            )
            for index in range(24)
        ]
        for location in locations:
            location.target_species = species
            location.tags = tags
        writer.add_all(locations)
        writer.flush()
        content = png()
        for location in locations:
            writer.add(
                LocationImage(
                    owner_id=location.id,
                    content=content,
                    mime_type="image/png",
                    size_bytes=len(content),
                    width=2,
                    height=2,
                )
            )
            writer.add_all(
                Rating(location_id=location.id, user_id=user.id, value=4)
                for user in users[1:]
            )
            writer.add(Favorite(location_id=location.id, user_id=users[1].id))
            writer.add(Follow(location_id=location.id, user_id=users[1].id))
            writer.add(
                Comment(
                    location_id=location.id,
                    user_id=users[1].id,
                    title="Plan comment",
                    body="Body",
                    created_at=datetime(2025, 1, 1),
                )
            )
        writer.add_all(
            Comment(
                location_id=locations[0].id,
                user_id=users[1].id,
                title=f"Tie {index}",
                body="Body",
                created_at=datetime(2025, 1, 1),
            )
            for index in range(2)
        )
        writer.flush()
        comment = writer.scalar(
            select(Comment)
            .where(Comment.location_id == locations[0].id)
            .order_by(Comment.id.desc())
            .limit(1)
        )
        writer.add(
            CommentImage(
                owner_id=comment.id,
                content=content,
                mime_type="image/png",
                size_bytes=len(content),
                width=2,
                height=2,
            )
        )
        user_id, location_id = users[1].id, locations[0].id

    def tables(value):
        if isinstance(value, dict):
            if "table_name" in value:
                yield {
                    key: value[key]
                    for key in (
                        "table_name",
                        "access_type",
                        "key",
                        "rows_examined_per_scan",
                    )
                    if key in value
                }
            for nested in value.values():
                yield from tables(nested)
        elif isinstance(value, list):
            for nested in value:
                yield from tables(nested)

    with user_database.sessions() as reader:
        connection = reader.connection()
        repository = SqlAlchemyLocations(reader)
        for scope in ("locations", "favorites", "following", "comments"):
            queries = []

            def capture(_conn, _cursor, statement, params, _context, _many):
                if statement.lstrip().upper().startswith("SELECT"):
                    queries.append((statement, params))

            event.listen(connection, "before_cursor_execute", capture)
            try:
                if scope == "comments":
                    result = repository.list_comments(location_id, page=1, page_size=10)
                else:
                    method = {
                        "locations": repository.list_locations,
                        "favorites": repository.favorites,
                        "following": repository.followed_locations,
                    }[scope]
                    result = method(
                        user_id,
                        page=1,
                        page_size=10,
                        search="Plan",
                        water_type="Jezero",
                    )
            finally:
                event.remove(connection, "before_cursor_execute", capture)

            assert len(queries) == 1
            if scope == "comments":
                assert result.total == 3 and result.items[0].has_image
                ids = [int(item.id) for item in result.items]
                assert ids == sorted(ids, reverse=True)
                last_page = repository.list_comments(location_id, page=2, page_size=2)
                assert last_page.total == 3
                assert [int(item.id) for item in last_page.items] == ids[2:]
                assert "comment_images" in queries[0][0]
            else:
                assert result.total == 24 and len(result.items) == 10
                assert all(
                    item.has_image and item.rating_count == 5 for item in result.items
                )
                assert all(
                    len(item.target_species) == len(item.tags) == 2
                    for item in result.items
                )
                ids = [int(item.id) for item in result.items]
                assert ids == sorted(ids, reverse=True)
                for table in ("location_images", "ratings", "favorites", "comments"):
                    assert table in queries[0][0]
            statement, params = queries[0]
            plan = json.loads(
                connection.exec_driver_sql(
                    "EXPLAIN FORMAT=JSON " + statement, params
                ).scalar_one()
            )
            print(
                f"{scope}: {len(queries)} SELECTs, "
                f"plan={json.dumps(list(tables(plan)))}"
            )
