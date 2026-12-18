from datetime import date

import pytest
from alembic import command
from sqlalchemy import func, inspect, select, text
from sqlalchemy.exc import DatabaseError, IntegrityError

from backend.infra.persistence.models import User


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


def test_user_revision_preserves_existing_location_schema_and_can_be_reapplied(empty_mysql):
    database, config = empty_mysql
    with database.engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "b01_location_models")
        connection.execute(text("INSERT INTO fish_species (name) VALUES ('Existing species')"))
        command.upgrade(config, "head")
        assert inspect(connection).has_table("users")
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == "user_identities"
        command.downgrade(config, "b01_location_models")
        assert not inspect(connection).has_table("users")
        assert connection.scalar(text("SELECT name FROM fish_species")) == "Existing species"
        command.upgrade(config, "head")
        assert inspect(connection).has_table("users")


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

    columns = {column["name"]: column for column in inspect(user_database.engine).get_columns("users")}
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


@pytest.mark.parametrize(("changes", "error_number"), [
    ({"role": "superadmin"}, 3819),
    ({"auth_version": 0}, 3819),
    ({"first_name": None}, 1048),
])
def test_database_rejects_invalid_identity_without_partial_write(user_database, changes, error_number):
    with pytest.raises(DatabaseError) as raised:
        with user_database.sessions.begin() as session:
            session.add(User(**profile(**changes)))
    assert raised.value.orig.errno == error_number
    with user_database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(User)) == 0
