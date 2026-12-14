from types import TracebackType
from typing import Optional, Protocol, Type, TypeVar

_Uow = TypeVar("_Uow", bound="UnitOfWork")


class UnitOfWork(Protocol):
    def __enter__(self: _Uow) -> _Uow: ...

    def __exit__(
        self,
        exc_type: Optional[Type[BaseException]],
        exc_value: Optional[BaseException],
        traceback: Optional[TracebackType],
    ) -> None: ...

    def commit(self) -> None: ...

    def rollback(self) -> None: ...
