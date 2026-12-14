from types import TracebackType
from typing import Optional, Type, TypeVar

from sqlalchemy.orm import Session, sessionmaker

_Uow = TypeVar("_Uow", bound="SqlAlchemyUnitOfWork")


class SqlAlchemyUnitOfWork:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions
        self._session: Optional[Session] = None

    @property
    def session(self) -> Session:
        if self._session is None:
            raise RuntimeError("Use the unit of work within its context.")
        return self._session

    def __enter__(self: _Uow) -> _Uow:
        if self._session is not None:
            raise RuntimeError("The unit of work already has an active session.")
        self._session = self._sessions()
        return self

    def __exit__(
        self,
        exc_type: Optional[Type[BaseException]],
        exc_value: Optional[BaseException],
        traceback: Optional[TracebackType],
    ) -> None:
        try:
            # Session.close rolls back any open transaction and releases its connection.
            self.session.close()
        finally:
            self._session = None

    def commit(self) -> None:
        self.session.commit()

    def rollback(self) -> None:
        self.session.rollback()
