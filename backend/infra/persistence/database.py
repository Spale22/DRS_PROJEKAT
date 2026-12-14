from typing import Optional

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, URL
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker


def build_engine(url: URL, *, query_timeout: Optional[int] = 5) -> Engine:
    return create_engine(
        url,
        isolation_level="READ COMMITTED",
        pool_pre_ping=True,
        pool_timeout=1,
        connect_args={
            "connection_timeout": 1,
            "read_timeout": query_timeout,
            "write_timeout": query_timeout,
        },
        hide_parameters=True,
    )


class Database:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.sessions = sessionmaker(
            bind=engine, class_=Session, expire_on_commit=False, close_resets_only=False
        )

    def is_ready(self) -> bool:
        try:
            with self.engine.connect() as connection:
                return connection.scalar(text("SELECT 1")) == 1
        except SQLAlchemyError:
            return False
