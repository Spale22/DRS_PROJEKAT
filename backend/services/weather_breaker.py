"""Circuit breaker for the single serial weather worker."""

from dataclasses import dataclass
from enum import Enum
from time import time
from typing import Callable, Protocol, TypeVar

from backend.services.errors import Unavailable

FAILURE_THRESHOLD = 3
OPEN_SECONDS = 60
T = TypeVar("T")


class BreakerState(str, Enum):
    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"


@dataclass(frozen=True)
class BreakerSnapshot:
    state: BreakerState = BreakerState.CLOSED
    failures: int = 0
    open_until: float = 0.0


class BreakerStore(Protocol):
    def read(self) -> BreakerSnapshot: ...

    def write(self, snapshot: BreakerSnapshot) -> None: ...


class WeatherProviderError(Unavailable):
    """Provider timeout, network error or unusable provider response."""


class CircuitOpen(Unavailable):
    def __init__(self) -> None:
        super().__init__("Weather provider temporarily unavailable.")


class WeatherCircuitBreaker:
    def __init__(
        self,
        store: BreakerStore,
        clock: Callable[[], float] = time,
        *,
        failure_threshold: int = FAILURE_THRESHOLD,
        open_seconds: int = OPEN_SECONDS,
    ) -> None:
        self._store = store
        self._clock = clock
        self._failure_threshold = failure_threshold
        self._open_seconds = open_seconds

    def call(self, operation: Callable[[], T]) -> T:
        """Run one validated provider call; only WeatherProviderError counts as failure."""
        snapshot = self._store.read()
        if snapshot.state == BreakerState.OPEN:
            if self._clock() < snapshot.open_until:
                raise CircuitOpen()
            snapshot = BreakerSnapshot(
                BreakerState.HALF_OPEN, snapshot.failures, snapshot.open_until
            )
            self._store.write(snapshot)

        # A persisted HALF_OPEN after a crashed child permits another serial probe.
        try:
            result = operation()
        except WeatherProviderError:
            failures = snapshot.failures + 1
            if (
                snapshot.state == BreakerState.HALF_OPEN
                or failures >= self._failure_threshold
            ):
                self._store.write(
                    BreakerSnapshot(
                        BreakerState.OPEN,
                        failures,
                        self._clock() + self._open_seconds,
                    )
                )
            else:
                self._store.write(BreakerSnapshot(BreakerState.CLOSED, failures))
            raise
        self._store.write(BreakerSnapshot())
        return result
