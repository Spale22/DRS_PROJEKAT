"""Database checks require an explicitly configured, empty disposable MySQL schema."""

from contextlib import contextmanager
import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import MetaData, Table, inspect, literal, select, text

from backend.bootstrap.config import DatabaseSettings, database_url
from backend.infra.persistence.database import Database, build_engine


def _test_database_url():
    value = os.environ.get("TEST_DATABASE_URL")
    if not value:
        pytest.skip("Set TEST_DATABASE_URL to an empty disposable MySQL database.")
    return database_url(value)


@contextmanager
def _empty_schema(url):
    engine = build_engine(
        url, settings=DatabaseSettings(read_timeout=30, write_timeout=30)
    )
    config = Config(str(Path(__file__).resolve().parents[2] / "db" / "alembic.ini"))
    try:
        if inspect(engine).get_table_names():
            pytest.fail(
                "Refusing to modify a nonempty database; use an empty disposable schema."
            )
        try:
            yield Database(engine), config
        finally:
            with engine.begin() as connection:
                config.attributes["connection"] = connection
                command.downgrade(config, "base")
                # Alembic leaves its empty version table after downgrade.
                if inspect(connection).has_table("alembic_version"):
                    connection.execute(text("DROP TABLE alembic_version"))
    finally:
        engine.dispose()


@pytest.fixture
def empty_mysql():
    with _empty_schema(_test_database_url()) as schema:
        yield schema


def _upgrade_to_head(database, config):
    with database.engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")


@pytest.fixture(scope="session")
def _migrated_mysql():
    url = _test_database_url()
    schema = os.environ["TEST_MYSQL_SCHEMA"]
    if schema == url.database:
        pytest.fail(
            "The reusable schema must be separate from the migration test schema."
        )
    if os.environ.get("PYTEST_XDIST_WORKER"):
        pytest.fail("The reusable MySQL schema requires one pytest process.")

    with _empty_schema(url.set(database=schema)) as (database, config):
        _upgrade_to_head(database, config)
        order = inspect(database.engine).get_sorted_table_and_fkc_names()
        if any(name is None and constraints for name, constraints in order):
            pytest.fail(
                "Cannot clean the reusable schema because its foreign keys contain a cycle."
            )
        metadata = MetaData()
        tables = [
            Table(name, metadata)
            for name, _ in reversed(order)
            if name is not None and name != "alembic_version"
        ]
        yield database, tables


@pytest.fixture
def user_database(request):
    if not os.environ.get("TEST_MYSQL_SCHEMA"):
        database, config = request.getfixturevalue("empty_mysql")
        _upgrade_to_head(database, config)
        yield database
        return

    database, tables = request.getfixturevalue("_migrated_mysql")
    with database.engine.connect() as connection:
        for table in tables:
            assert (
                connection.scalar(select(literal(1)).select_from(table).limit(1))
                is None
            ), f"Reusable MySQL schema contains leftover rows in {table.name}."
    try:
        yield database
    finally:
        # Delete committed data in foreign-key order, keeping constraints active.
        with database.engine.begin() as connection:
            for table in tables:
                connection.execute(table.delete())
