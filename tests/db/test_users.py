from datetime import date

import pytest
from alembic import command
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import func, inspect, select, text
from sqlalchemy.exc import DatabaseError, IntegrityError

from backend.infra.persistence.models import User

pytestmark = pytest.mark.mysql_only


def profile(**changes):
    values = dict(
        first_name="Nikola",
        last_name="Krsmanović",
        email="Nikola@example.test",
        password_hash="test-only-placeholder-hash",
        birth_date=date(2000, 5, 20),
        gender="unspecified",
        country="Srbija",
        street="Primer ulice",
        street_number="12A",
    )
    values.update(changes)
    return values


def test_alembic_upgrades_using_an_injected_connection(empty_mysql):
    database, config = empty_mysql
    with database.engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
        actual_heads = MigrationContext.configure(connection).get_current_heads()
    assert set(actual_heads) == set(ScriptDirectory.from_config(config).get_heads())


def test_user_revision_preserves_existing_location_schema_and_can_be_reapplied(
    empty_mysql,
):
    database, config = empty_mysql
    with database.engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "b01_location_models")
        connection.execute(
            text("INSERT INTO fish_species (name) VALUES ('Existing species')")
        )
        command.upgrade(config, "location_ids_and_follows")
        assert inspect(connection).has_table("users")
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == (
            "location_ids_and_follows"
        )
        assert inspect(connection).has_table("user_images")

        def fk_signatures(table_name):
            return {
                (
                    fk["constrained_columns"][0],
                    fk["referred_table"],
                    fk["options"].get("ondelete"),
                )
                for fk in inspect(connection).get_foreign_keys(table_name)
            }

        location_fks = fk_signatures("locations")
        assert ("author_id", "users", "SET NULL") in location_fks
        assert fk_signatures("ratings") == {
            ("location_id", "locations", "CASCADE"),
            ("user_id", "users", "CASCADE"),
        }
        assert fk_signatures("favorites") == {
            ("location_id", "locations", "CASCADE"),
            ("user_id", "users", "CASCADE"),
        }
        assert fk_signatures("comments") == {
            ("location_id", "locations", "CASCADE"),
            ("user_id", "users", "SET NULL"),
        }

        follows = inspect(connection)
        assert {column["name"] for column in follows.get_columns("follows")} == {
            "user_id",
            "location_id",
            "created_at",
        }
        assert fk_signatures("follows") == {
            ("user_id", "users", "CASCADE"),
            ("location_id", "locations", "CASCADE"),
        }

        command.downgrade(config, "b01_location_models")
        assert not inspect(connection).has_table("users")
        assert (
            connection.scalar(text("SELECT name FROM fish_species"))
            == "Existing species"
        )
        command.upgrade(config, "location_ids_and_follows")
        assert inspect(connection).has_table("users")


def test_location_migration_refuses_to_discard_legacy_follows(empty_mysql):
    database, config = empty_mysql
    with database.engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "b01_location_models")
        connection.execute(
            text("INSERT INTO follows (follower_id, followed_id) VALUES (101, 202)")
        )

        with pytest.raises(RuntimeError, match="Cannot change the follows relation"):
            command.upgrade(config, "head")

        assert connection.scalar(text("SELECT follower_id FROM follows")) == 101
        assert (
            connection.scalar(text("SELECT version_num FROM alembic_version"))
            == "user_images"
        )


def test_user_defaults_profile_and_unsigned_id_are_persisted(user_database):
    with user_database.sessions.begin() as session:
        user = User(**profile())
        session.add(user)
        session.flush()
        user_id = user.id

    with user_database.sessions() as session:
        stored = session.get(User, user_id)
        assert stored.email == "nikola@example.test"
        assert stored.role == "fisher"
        assert stored.auth_version == 1
        assert stored.birth_date == date(2000, 5, 20)
        assert stored.street_number == "12A"
        assert stored.created_at is not None
        assert stored.updated_at is not None

    columns = {
        column["name"]: column
        for column in inspect(user_database.engine).get_columns("users")
    }
    assert columns["id"]["type"].unsigned
    assert columns["auth_version"]["type"].unsigned


def test_duplicate_normalized_email_rolls_back_without_second_user(user_database):
    with user_database.sessions.begin() as session:
        session.add(User(**profile()))

    with pytest.raises(IntegrityError):
        with user_database.sessions.begin() as session:
            session.add(User(**profile(email=" NIKOLA@EXAMPLE.TEST ")))

    with user_database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(User)) == 1


@pytest.mark.parametrize(
    ("changes", "error_number"),
    [
        ({"role": "superadmin"}, 3819),
        ({"auth_version": 0}, 3819),
        ({"first_name": None}, 1048),
    ],
)
def test_database_rejects_invalid_identity_without_partial_write(
    user_database, changes, error_number
):
    with pytest.raises(DatabaseError) as raised:
        with user_database.sessions.begin() as session:
            session.add(User(**profile(**changes)))
    assert raised.value.orig.errno == error_number
    with user_database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(User)) == 0
