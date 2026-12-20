"""Database checks require an explicitly configured, empty disposable MySQL schema."""

import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text

from backend.bootstrap.config import database_url
from backend.infra.persistence.database import Database, build_engine


@pytest.fixture
def empty_mysql():
    value = os.environ.get("TEST_DATABASE_URL")
    if not value:
        pytest.skip("Set TEST_DATABASE_URL to an empty disposable MySQL database.")
    engine = build_engine(database_url(value), query_timeout=30)
    config = Config(str(Path(__file__).resolve().parents[2] / "db" / "alembic.ini"))
    try:
        if inspect(engine).get_table_names():
            pytest.fail("Refusing to modify a nonempty database; use an empty disposable schema.")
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
def user_database(empty_mysql):
    database, config = empty_mysql
    with database.engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
    return database
