from typing import Optional, Protocol

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, URL
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker


class DatabaseTimeouts(Protocol):
    @property
    def pool_timeout(self) -> float: ...

    @property
    def connect_timeout(self) -> int: ...

    @property
    def read_timeout(self) -> Optional[int]: ...

    @property
    def write_timeout(self) -> Optional[int]: ...


def build_engine(url: URL, *, settings: DatabaseTimeouts) -> Engine:
    return create_engine(
        url,
        isolation_level="READ COMMITTED",
        pool_pre_ping=True,
        pool_timeout=settings.pool_timeout,
        connect_args={
            "connection_timeout": settings.connect_timeout,
            "read_timeout": settings.read_timeout,
            "write_timeout": settings.write_timeout,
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
