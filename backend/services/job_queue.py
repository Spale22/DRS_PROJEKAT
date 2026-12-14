from enum import Enum
from typing import Optional, Protocol, Union

from backend.services.errors import Unavailable


class QueueName(str, Enum):
    EMAILS = "emails"
    WEATHER = "weather"
    REPORTS = "reports"


class JobState(str, Enum):
    QUEUED = "queued"
    STARTED = "started"
    FINISHED = "finished"
    FAILED = "failed"
    CANCELED = "canceled"
    STOPPED = "stopped"


JobArgument = Union[str, int, bool, None]


class QueueUnavailable(Unavailable):
    def __init__(self) -> None:
        super().__init__("Background jobs temporarily unavailable.")


class QueueFull(QueueUnavailable):
    """The queue has reached its waiting-job limit."""


class JobQueue(Protocol):
    def enqueue(
        self, queue: QueueName, *args: JobArgument, job_id: Optional[str] = None
    ) -> str:
        """Enqueue after commit. A supplied job_id must be fresh."""
        ...

    def status(self, job_id: str) -> Optional[JobState]:
        """Read current status, or return None for an absent or expired job."""
        ...
