from dataclasses import replace

from alembic import context
from sqlalchemy.engine import Connection

from backend.bootstrap.config import DatabaseSettings, database_url
from backend.infra.persistence.database import build_engine
from backend.infra.persistence.models import Base


def run_online(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    context.configure(
        url=database_url(),
        target_metadata=Base.metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()
else:
    connection = context.config.attributes.get("connection")
    if connection is not None:
        run_online(connection)
    else:
        url = database_url()
        settings = replace(
            DatabaseSettings.from_env(), read_timeout=None, write_timeout=None
        )
        engine = build_engine(url, settings=settings)
        try:
            with engine.connect() as connection:
                run_online(connection)
        finally:
            engine.dispose()
