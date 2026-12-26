import os
from uuid import uuid4

import pytest
from sqlalchemy import Column, Integer, MetaData, Table, select, text

from backend.bootstrap.config import RedisSettings, Settings, database_url
from backend.infra.persistence.unit_of_work import SqlAlchemyUnitOfWork


@pytest.fixture
def mysql_app(app_factory, test_redis_settings):
    value = os.environ.get("TEST_DATABASE_URL")
    if not value:
        pytest.skip("Set TEST_DATABASE_URL to a disposable MySQL database.")
    redis_url = os.environ.get("TEST_REDIS_URL")
    redis = RedisSettings(redis_url) if redis_url else test_redis_settings
    return app_factory(settings=Settings(database_url(value), redis))


@pytest.fixture
def transaction_table(mysql_app):
    engine = mysql_app.extensions["database"].engine
    table = Table(
        f"uow_test_{uuid4().hex}", MetaData(), Column("id", Integer, primary_key=True)
    )
    table.create(engine)
    try:
        yield table
    finally:
        table.drop(engine)


def test_live_and_ready_with_mysql_and_redis(mysql_app):
    if not os.environ.get("TEST_REDIS_URL"):
        pytest.skip("Set TEST_REDIS_URL to a disposable Redis instance.")
    client = mysql_app.test_client()
    assert client.get("/health/live").status_code == 200
    assert client.get("/health/ready").status_code == 200


def test_unit_of_work_persists_only_committed_changes(mysql_app, transaction_table):
    database = mysql_app.extensions["database"]
    with SqlAlchemyUnitOfWork(database.sessions) as uow:
        assert (
            uow.session.scalar(text("SELECT @@transaction_isolation"))
            == "READ-COMMITTED"
        )
        uow.session.execute(transaction_table.insert().values(id=1))
        uow.commit()

    with SqlAlchemyUnitOfWork(database.sessions) as uow:
        uow.session.execute(transaction_table.insert().values(id=2))

    with pytest.raises(ValueError, match="abort"):
        with SqlAlchemyUnitOfWork(database.sessions) as uow:
            uow.session.execute(transaction_table.insert().values(id=3))
            raise ValueError("abort")

    with SqlAlchemyUnitOfWork(database.sessions) as uow:
        uow.session.execute(transaction_table.insert().values(id=4))
        uow.rollback()
        uow.commit()

    with SqlAlchemyUnitOfWork(database.sessions) as uow:
        assert uow.session.scalars(select(transaction_table.c.id)).all() == [1]
