"""MySQL catch integrity and deletion scenarios using disposable data."""

from base64 import b64decode
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import delete, event, inspect, select, text
from sqlalchemy.dialects import mysql
from sqlalchemy.exc import DatabaseError

from backend.infra.persistence.catches import SqlAlchemyCatches, delete_user_catches
from backend.infra.persistence.models import (
    Catch,
    CatchImage,
    FishSpecies,
    Location,
    User,
)
from test_users import profile

pytestmark = pytest.mark.mysql_only


TEST_IMAGE = b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGNQbVgAAAITAUaabJ5vAAAAAElFTkSuQmCC"
)


@dataclass(frozen=True)
class CatchDeletionData:
    author_id: int
    other_user_id: int
    own_location_id: int
    retained_location_id: int
    species_id: int
    own_on_own: int
    own_on_retained: int
    other_on_own: int
    other_on_retained: int

    @property
    def catch_ids(self):
        return (
            self.own_on_own,
            self.own_on_retained,
            self.other_on_own,
            self.other_on_retained,
        )


@pytest.fixture
def catch_deletion_data(user_database):
    """Create two authors, two locations and four catches with images."""
    with user_database.sessions.begin() as session:
        author = User(**profile(email="catch-author@example.test", role="author"))
        other = User(**profile(email="catch-other@example.test", role="author"))
        species = FishSpecies(name="Test species")
        session.add_all([author, other, species])
        session.flush()

        def location(owner, name):
            row = Location(
                author_id=owner,
                name=name,
                latitude=44,
                longitude=20,
                water_type="river",
                recommended_season="spring",
                recommended_time_of_day="morning",
                duration_minutes=60,
                difficulty="beginner",
                recommended_fisher_count=1,
                equipment_bait="Bait",
                technique_steps="Cast",
            )
            session.add(row)
            session.flush()
            return row.id

        own_location = location(author.id, "Author location")
        retained_location = location(other.id, "Retained location")

        def catch(owner, location_id):
            row = Catch(
                user_id=owner,
                location_id=location_id,
                species_id=species.id,
                weight_kg=Decimal("1.250"),
                length_cm=Decimal("35.50"),
                caught_on=date(2025, 6, 1),
            )
            session.add(row)
            session.flush()
            session.add(
                CatchImage(
                    owner_id=row.id,
                    content=TEST_IMAGE,
                    mime_type="image/png",
                    size_bytes=len(TEST_IMAGE),
                    width=1,
                    height=1,
                )
            )
            return row.id

        return CatchDeletionData(
            author.id,
            other.id,
            own_location,
            retained_location,
            species.id,
            catch(author.id, own_location),
            catch(author.id, retained_location),
            catch(other.id, own_location),
            catch(other.id, retained_location),
        )


def test_account_only_retains_anonymous_catches_and_images(
    user_database, catch_deletion_data
):
    data = catch_deletion_data
    with user_database.sessions.begin() as session:
        session.execute(delete(User).where(User.id == data.author_id))

    with user_database.sessions() as session:
        assert session.get(User, data.author_id) is None
        assert session.get(Location, data.own_location_id).author_id is None
        assert (
            session.get(Location, data.retained_location_id).author_id
            == data.other_user_id
        )
        for catch_id in (data.own_on_own, data.own_on_retained):
            row = session.get(Catch, catch_id)
            assert row.user_id is None
            assert row.weight_kg == Decimal("1.250")
            assert row.length_cm == Decimal("35.50")
        for catch_id in (data.other_on_own, data.other_on_retained):
            assert session.get(Catch, catch_id).user_id == data.other_user_id
        for catch_id in data.catch_ids:
            assert session.get(CatchImage, catch_id).content == TEST_IMAGE


def test_with_resources_removes_catches_and_images(user_database, catch_deletion_data):
    data = catch_deletion_data
    with user_database.sessions.begin() as session:
        delete_user_catches(session, data.author_id)
        session.execute(delete(Location).where(Location.author_id == data.author_id))
        session.execute(delete(User).where(User.id == data.author_id))

    with user_database.sessions() as session:
        assert session.get(User, data.author_id) is None
        assert session.get(Location, data.own_location_id) is None
        assert (
            session.get(Location, data.retained_location_id).author_id
            == data.other_user_id
        )
        assert set(session.scalars(select(Catch.id))) == {data.other_on_retained}
        assert set(session.scalars(select(CatchImage.owner_id))) == {
            data.other_on_retained
        }
        assert session.get(Catch, data.other_on_retained).user_id == data.other_user_id
        assert session.get(CatchImage, data.other_on_retained).content == TEST_IMAGE


def test_catch_deletion_rolls_back_with_the_transaction(
    user_database, catch_deletion_data
):
    data = catch_deletion_data
    with user_database.sessions() as session:
        delete_user_catches(session, data.author_id)
        session.execute(delete(Location).where(Location.author_id == data.author_id))
        session.execute(delete(User).where(User.id == data.author_id))
        session.rollback()

    with user_database.sessions() as session:
        assert session.get(User, data.author_id) is not None
        assert session.get(Location, data.own_location_id).author_id == data.author_id
        assert set(session.scalars(select(Catch.id))) == set(data.catch_ids)
        assert set(session.scalars(select(CatchImage.owner_id))) == set(data.catch_ids)


@pytest.mark.parametrize("field", ["weight_kg", "length_cm"])
def test_catch_rejects_nonpositive_measurement(
    user_database, catch_deletion_data, field
):
    data = catch_deletion_data
    with pytest.raises(DatabaseError) as raised:
        with user_database.sessions.begin() as session:
            row = session.get(Catch, data.own_on_own)
            setattr(row, field, Decimal("0"))
    assert raised.value.orig.errno == 3819


def test_species_in_use_cannot_be_deleted(user_database, catch_deletion_data):
    data = catch_deletion_data
    with pytest.raises(DatabaseError) as raised:
        with user_database.sessions.begin() as session:
            session.execute(
                delete(FishSpecies).where(FishSpecies.id == data.species_id)
            )
    assert raised.value.orig.errno == 1451
    with user_database.sessions() as session:
        assert session.get(FishSpecies, data.species_id) is not None
        assert session.get(Catch, data.own_on_own) is not None


def test_catch_rejects_missing_location(user_database, catch_deletion_data):
    data = catch_deletion_data
    with pytest.raises(DatabaseError) as raised:
        with user_database.sessions.begin() as session:
            session.add(
                Catch(
                    user_id=data.author_id,
                    location_id=0,
                    species_id=data.species_id,
                    weight_kg=Decimal("1"),
                    length_cm=Decimal("20"),
                    caught_on=date(2025, 6, 1),
                )
            )
    assert raised.value.orig.errno == 1452


def test_catch_revision_preserves_parent_data_and_has_expected_fks(empty_mysql):
    database, config = empty_mysql
    parent = (
        ScriptDirectory.from_config(config).get_revision("catch_models").down_revision
    )
    with database.engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, parent)
        connection.execute(
            text(
                "INSERT INTO fish_species (name) VALUES ('Existing catch test species')"
            )
        )
        command.upgrade(config, "catch_models")
        inspector = inspect(connection)
        assert set(inspector.get_table_names()) >= {"catches", "catch_images"}
        rules = {
            tuple(fk["constrained_columns"]): (
                fk["referred_table"],
                fk["options"].get("ondelete"),
            )
            for fk in inspector.get_foreign_keys("catches")
        }
        assert rules[("user_id",)] == ("users", "SET NULL")
        assert rules[("location_id",)] == ("locations", "CASCADE")
        assert rules[("species_id",)][0] == "fish_species"
        assert rules[("species_id",)][1] in (None, "RESTRICT", "NO ACTION")
        (image_fk,) = inspector.get_foreign_keys("catch_images")
        assert image_fk["constrained_columns"] == ["owner_id"]
        assert image_fk["referred_table"] == "catches"
        assert image_fk["options"].get("ondelete") == "CASCADE"
        assert inspector.get_pk_constraint("catch_images")["constrained_columns"] == [
            "owner_id"
        ]
        columns = {
            column["name"]: column for column in inspector.get_columns("catches")
        }
        assert columns["user_id"]["nullable"]
        for name in ("id", "user_id", "location_id", "species_id"):
            assert isinstance(columns[name]["type"], mysql.BIGINT)
            assert columns[name]["type"].unsigned
        image_columns = {
            column["name"]: column for column in inspector.get_columns("catch_images")
        }
        assert isinstance(image_columns["owner_id"]["type"], mysql.BIGINT)
        assert image_columns["owner_id"]["type"].unsigned
        assert isinstance(image_columns["content"]["type"], mysql.MEDIUMBLOB)
        assert image_columns["mime_type"]["type"].length == 64
        for name in ("size_bytes", "width", "height"):
            assert isinstance(image_columns[name]["type"], mysql.INTEGER)
            assert not image_columns[name]["type"].unsigned
        assert all(not column["nullable"] for column in image_columns.values())

        command.downgrade(config, parent)
        assert not inspect(connection).has_table("catches")
        assert not inspect(connection).has_table("catch_images")
        assert (
            connection.scalar(
                text(
                    "SELECT COUNT(*) FROM fish_species WHERE name = 'Existing catch test species'"
                )
            )
            == 1
        )
        command.upgrade(config, "catch_models")
        assert inspect(connection).has_table("catches")
        assert (
            connection.scalar(
                text(
                    "SELECT COUNT(*) FROM fish_species WHERE name = 'Existing catch test species'"
                )
            )
            == 1
        )


def test_helper_preserves_anonymous_and_other_users_catches(
    user_database, catch_deletion_data
):
    data = catch_deletion_data
    with user_database.sessions.begin() as session:
        session.get(Catch, data.other_on_retained).user_id = None
        delete_user_catches(session, data.author_id)

    with user_database.sessions() as session:
        assert set(session.scalars(select(Catch.id))) == {
            data.other_on_own,
            data.other_on_retained,
        }
        assert set(session.scalars(select(CatchImage.owner_id))) == {
            data.other_on_own,
            data.other_on_retained,
        }
        assert session.get(Catch, data.other_on_retained).user_id is None
        assert session.get(Catch, data.other_on_own).user_id == data.other_user_id
        assert session.get(User, data.author_id) is not None
        assert session.get(Location, data.own_location_id) is not None


def test_catch_does_not_require_an_image(user_database, catch_deletion_data):
    data = catch_deletion_data
    with user_database.sessions.begin() as session:
        row = Catch(
            user_id=data.author_id,
            location_id=data.retained_location_id,
            species_id=data.species_id,
            weight_kg=Decimal("1.250"),
            length_cm=Decimal("35.50"),
            caught_on=date(2025, 6, 2),
        )
        session.add(row)
        session.flush()
        catch_id = row.id

    with user_database.sessions() as session:
        assert session.get(Catch, catch_id) is not None
        assert session.get(CatchImage, catch_id) is None


def test_catch_cannot_have_two_images(user_database, catch_deletion_data):
    data = catch_deletion_data
    with pytest.raises(DatabaseError) as raised:
        with user_database.sessions.begin() as session:
            session.add(
                CatchImage(
                    owner_id=data.own_on_own,
                    content=TEST_IMAGE,
                    mime_type="image/png",
                    size_bytes=len(TEST_IMAGE),
                    width=1,
                    height=1,
                )
            )
    assert raised.value.orig.errno == 1062
    with user_database.sessions() as session:
        assert session.get(CatchImage, data.own_on_own).content == TEST_IMAGE


def test_image_requires_existing_catch(user_database):
    with pytest.raises(DatabaseError) as raised:
        with user_database.sessions.begin() as session:
            session.add(
                CatchImage(
                    owner_id=1,
                    content=TEST_IMAGE,
                    mime_type="image/png",
                    size_bytes=len(TEST_IMAGE),
                    width=1,
                    height=1,
                )
            )
    assert raised.value.orig.errno == 1452


@pytest.mark.parametrize(
    "field, value",
    [
        ("size_bytes", 0),
        ("size_bytes", 5 * 1024 * 1024 + 1),
        ("width", 0),
        ("height", 0),
    ],
)
def test_image_metadata_rejects_invalid_size_and_dimensions(
    user_database,
    catch_deletion_data,
    field,
    value,
):
    data = catch_deletion_data
    with pytest.raises(DatabaseError) as raised:
        with user_database.sessions.begin() as session:
            row = session.get(CatchImage, data.own_on_own)
            setattr(row, field, value)
    assert raised.value.orig.errno == 3819
    with user_database.sessions() as session:
        row = session.get(CatchImage, data.own_on_own)
        assert row.size_bytes == len(TEST_IMAGE)
        assert row.width == row.height == 1


@pytest.mark.parametrize("scope", ["diary", "location"])
def test_catch_page_uses_one_snapshot_across_concurrent_insert_and_delete(
    user_database, catch_deletion_data, scope
):
    data = catch_deletion_data
    with user_database.sessions.begin() as writer:
        writer.execute(delete(Catch))

    def insert(caught_on=date(2025, 6, 1)):
        with user_database.sessions.begin() as writer:
            row = Catch(
                user_id=data.author_id,
                location_id=data.own_location_id,
                species_id=data.species_id,
                weight_kg=Decimal("1.250"),
                length_cm=Decimal("35.50"),
                caught_on=caught_on,
            )
            writer.add(row)
            writer.flush()
            return row.id

    with user_database.sessions() as reader:
        connection = reader.connection()
        assert connection.get_isolation_level() == "READ COMMITTED"
        repository = SqlAlchemyCatches(reader)

        def read(page=1, size=1):
            if scope == "diary":
                return repository.list_by_user(data.author_id, page, size)
            return repository.list_by_location(data.own_location_id, page, size)

        def read_with_commit(commit):
            statements = []

            def after_select(conn, cursor, statement, parameters, context, executemany):
                if statement.lstrip().upper().startswith("SELECT"):
                    statements.append(statement)
                    if len(statements) == 1:
                        commit()

            event.listen(connection, "after_cursor_execute", after_select)
            try:
                result = read()
            finally:
                event.remove(connection, "after_cursor_execute", after_select)
            assert len(statements) == 1
            return result

        inserted = []
        first = read_with_commit(lambda: inserted.append(insert()))
        assert first.total == 0 and first.items == ()
        current = read()
        assert current.total == 1 and current.items[0].id == str(inserted[0])

        def remove_last():
            with user_database.sessions.begin() as writer:
                writer.execute(delete(Catch).where(Catch.id == inserted[0]))

        last = read_with_commit(remove_last)
        assert last.total == 1 and last.items[0].id == str(inserted[0])
        assert read().total == 0 and read().items == ()

        older = insert(date(2025, 5, 31))
        first_tie = insert()
        second_tie = insert()
        ordered = read(size=3)
        assert ordered.total == 3
        assert [item.id for item in ordered.items] == [
            str(second_tie),
            str(first_tie),
            str(older),
        ]
        outside = read(page=4)
        assert outside.total == 3 and outside.items == ()
